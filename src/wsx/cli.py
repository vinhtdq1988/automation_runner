"""Điểm vào CLI cho lượt Spec Kit và yêu cầu duyệt có chữ ký."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sqlite3
import sys
from uuid import uuid4

from wsx.config import ConfigError, TaskConfig, _git_scope, _invalid_constant, _unique_object, validate_worktree_root
from wsx import scheduler
from wsx.progress import read_progress
from wsx.reviews import ReviewError, ReviewInbox, export_request, parse_request, verify_signature
from wsx.run_lock import RunBusy
from wsx.runner import status
from wsx.snapshots import load as load_snapshot
from wsx.snapshots import load_review_history
from wsx.state import StateConflict, StateStore


class JsonArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise ConfigError(message)


def _parser() -> argparse.ArgumentParser:
    parser = JsonArgumentParser(prog="wsx")
    parser.add_argument("--state-dir", type=Path, required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("start")
    start.add_argument("--task", type=Path, required=True)
    start.add_argument("--run-id")
    commands.add_parser("status").add_argument("--run", required=True)
    commands.add_parser("resume").add_argument("--run", required=True)
    commands.add_parser("progress").add_argument("--run", required=True)
    configure = commands.add_parser("configure-scheduler")
    configure.add_argument("--max-sessions", type=int, required=True)
    configure.add_argument("--worktree-root", type=Path, required=True)
    configure.add_argument("--legacy-writers-stopped", action="store_true")
    commands.add_parser("scheduler-status")
    commands.add_parser("dispatch")
    commands.add_parser("_worker").add_argument("--run", required=True)
    enqueue = commands.add_parser("enqueue")
    enqueue.add_argument("--task", type=Path, required=True)
    enqueue.add_argument("--request-id", required=True)
    snapshot = commands.add_parser("review-snapshot")
    snapshot.add_argument("--run", required=True)
    snapshot.add_argument("--target", required=True)
    snapshot.add_argument("--version", required=True)
    snapshot.add_argument("--path")
    snapshot.add_argument("--historical", action="store_true")
    request = commands.add_parser("request")
    request.add_argument("--run", required=True)
    request.add_argument("--action", choices=("approve", "reject", "revise", "resume-evidence"), required=True)
    request.add_argument("--out", type=Path, required=True)
    request.add_argument("--reason")
    request.add_argument("--evidence", type=Path)
    request.add_argument("--target")
    request.add_argument("--version")
    submit = commands.add_parser("submit")
    submit.add_argument("--request", type=Path, required=True)
    submit.add_argument("--signature", type=Path, required=True)
    submit.add_argument("--evidence", type=Path)
    return parser


def _print(result: dict) -> None:
    print(json.dumps(result, ensure_ascii=True, allow_nan=False), flush=True)


def _review_snapshot(store: StateStore, run_id: str, target_id: str,
                     version: str, path: str | None, *, historical: bool = False) -> dict:
    target = None
    if historical:
        snapshot = load_review_history(store, run_id, target_id, version)
    else:
        target = store.current_review(run_id)
        if target is None or (target["target_id"], target["version_digest"]) != (target_id, version):
            raise ReviewError("Đích duyệt đã đổi hoặc lượt không còn chờ duyệt")
        snapshot = load_snapshot(store, run_id, target["snapshot_evidence_id"], verify=False)
    if snapshot.sha256 != version:
        raise ReviewError("Snapshot không khớp phiên bản duyệt")
    result = {"schema_version": 1, "run_id": run_id, "target_id": target_id, "version_digest": version}
    if path is None:
        result["files"] = [{"path": entry.path, "sha256": entry.sha256, "size_bytes": snapshot.file_size(entry)}
                           for entry in snapshot.manifest]
    else:
        data = snapshot.read(path, max_bytes=1024 * 1024)
        try:
            content = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ReviewError(f"Tệp snapshot không phải UTF-8: {path}") from exc
        result["file"] = {"path": path, "sha256": sha256(data).hexdigest(),
                          "size_bytes": len(data), "text": content}
    if not historical and store.current_review(run_id) != target:
        raise ReviewError("Đích duyệt đã đổi trong khi đọc snapshot")
    return result


def _fixture_runner(store: StateStore, task_path: Path | None, run_id: str, *,
                    effective_task: TaskConfig | None = None):
    if not (store.path.parent / "demo-profile.json").is_file():
        raise ConfigError("Chưa có hồ sơ thực thi được đăng ký cho thư mục trạng thái")
    fixture = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "wsx_demo.py"
    if not fixture.is_file():
        raise ConfigError("Không tìm thấy fixture đã đăng ký trong bản checkout của wsx")
    return runpy.run_path(str(fixture))["load_runner"](store, task_path, run_id, effective_task=effective_task)


def _fixture_approval(store: StateStore) -> dict:
    directory = store.path.parent
    return {"profile_sha256": sha256((directory / "demo-profile.json").read_bytes()).hexdigest(),
            "workflow_file_sha256": sha256((directory / "workflow.yml").read_bytes()).hexdigest()}


def _verify_pilot(directory: Path, task: TaskConfig, profile_sha256: str, workflow_sha256: str,
                  *, worktree_root: Path | None = None) -> dict:
    expected = {"schema_version": 1, "decision": "approve-pilot", "owner": task.owner,
                "task_sha256": task.digest, "profile_sha256": profile_sha256,
                "workflow_sha256": workflow_sha256}
    if worktree_root is None:
        path = directory / "pilot-approval.json"
    else:
        root = validate_worktree_root(worktree_root, directory, protected=(Path(task.repo), Path(task.worktree)))
        path = directory / "pilot-approvals" / f"{task.digest}.json"
        expected.update(schema_version=2, base_commit=task.base_commit, worktree_policy={
            "kind": "detached-per-run", "root": str(root), "allow_repeated_runs": True,
        })
    signature_path = path.with_suffix(".json.sig")
    if not path.is_file():
        raise ConfigError("Thiếu quyết định thử nghiệm có chữ ký của người phụ trách")
    if worktree_root is not None and (path.resolve() != path or signature_path.resolve() != signature_path
                                     or not signature_path.is_file()):
        raise ConfigError("Quyết định pilot v2 và chữ ký phải là tệp trong kho trạng thái")
    approval = path.read_bytes()
    document = json.loads(approval, object_pairs_hook=_unique_object, parse_constant=_invalid_constant)
    if (document != expected or type(document["schema_version"]) is not int
            or (worktree_root is not None and document["worktree_policy"]["allow_repeated_runs"] is not True)):
        raise ConfigError("Quyết định thử nghiệm khác tác vụ, hồ sơ hoặc workflow hiện tại")
    signature = signature_path.read_bytes()
    verify_signature(task.to_dict(), approval, signature, directory=directory, namespace="wsx-pilot")
    return {**expected, "approval_sha256": sha256(approval).hexdigest(),
            "signature_sha256": sha256(signature).hexdigest()}


def _configured_runner(store: StateStore, task_path: Path | None, run_id: str, *,
                       request: dict | None = None, provision: bool = False,
                       approval_out: dict | None = None):
    directory = store.path.parent
    profile_path = directory / "linux-profile.json"
    if not profile_path.exists():
        if request is None:
            runner = _fixture_runner(store, task_path, run_id)
            if approval_out is not None:
                approval_out.update(_fixture_approval(store))
            return runner

        def verify_fixture():
            if _fixture_approval(store) != request["approval"]:
                raise ConfigError("Hồ sơ hoặc workflow của fixture đã thay đổi")

        verify_fixture()
        task = scheduler.effective_task(store, request, provision=provision)
        runner = _fixture_runner(store, None, run_id, effective_task=task)

        def authorize_fixture():
            verify_fixture()
            if scheduler.effective_task(store, request) != task:
                raise ConfigError("Worktree hiệu lực của fixture đã thay đổi")

        runner.authorize = authorize_fixture
        return runner
    if sys.platform != "linux":
        raise ConfigError("Hồ sơ Codex chạy thật yêu cầu Linux")

    from wsx.adapters.speckit import SpeckitAdapter
    from wsx.codex_supervisor import CodexSupervisor, provider_command
    from wsx.config import load_linux_profile, load_task, required_text
    from wsx.gates.documents import plan, specification
    from wsx.gates.implementation import implementation
    from wsx.gates.tasks import tasks
    from wsx.linux_profile import LinuxProfile
    from wsx.runner import Runner
    from wsx.supervisor import Supervisor

    raw_profile = profile_path.read_bytes()
    document = json.loads(raw_profile)
    if not isinstance(document, dict):
        raise ConfigError("Hồ sơ Linux phải là đối tượng JSON")
    profile_sha256 = sha256(raw_profile).hexdigest()
    profile = load_linux_profile(document, profile_sha256)
    if request is not None:
        task = TaskConfig.from_dict(request["source_task"])
    elif task_path is not None:
        task = load_task(task_path, {profile.profile_id: profile})
    else:
        task = TaskConfig.from_dict(store.read_run(run_id)["task"])
    if (task.execution_profile, task.profile_version, task.adapter_id, task.supervisor_id,
            task.permission_policy_id, task.checks) != (profile.profile_id, profile.version, profile.adapter_id,
                                                       profile.supervisor_id, profile.permission_policy_id,
                                                       profile.checks):
        raise ConfigError("Hồ sơ Linux hiện tại khác cấu hình đã lưu của lượt")

    def trusted_path(key: str) -> Path:
        path = Path(required_text(document.get(key), key))
        if not path.is_absolute():
            raise ConfigError(f"{key} phải là đường dẫn tuyệt đối")
        path = path.resolve(strict=True)
        if any(path.is_relative_to(Path(root)) for root in (task.repo, task.worktree)):
            raise ConfigError(f"{key} phải nằm ngoài repo và worktree")
        return path

    if any(directory.is_relative_to(Path(root)) for root in (task.repo, task.worktree)):
        raise ConfigError("Trạng thái Linux phải nằm ngoài repo và worktree")
    workflow_path = trusted_path("workflow")
    contracts = document.get("contracts", [])
    if not isinstance(contracts, list):
        raise ConfigError("contracts phải là danh sách đường dẫn hợp đồng")
    adapter = SpeckitAdapter(workflow_path, contracts=tuple(contracts))
    source = task
    workflow = adapter.resolve(source)
    source_workflow_sha = workflow.workflow_sha256
    managed = request is not None or approval_out is not None

    def verify_authority() -> dict:
        if sha256(profile_path.read_bytes()).hexdigest() != profile_sha256:
            raise ConfigError("Hồ sơ Linux đã thay đổi")
        current = adapter.resolve(source)
        if current.workflow_sha256 != source_workflow_sha:
            raise ConfigError("Workflow đã thay đổi")
        root = Path(scheduler.settings(store)["worktree_root"]) if managed else None
        approval = _verify_pilot(directory, source, profile_sha256, source_workflow_sha, worktree_root=root)
        if request is not None and approval != request["approval"]:
            raise ConfigError("Phê duyệt của lượt đã thay đổi")
        return approval

    approval = verify_authority()
    if approval_out is not None:
        approval_out.update(approval)
    if request is not None:
        task = scheduler.effective_task(store, request, provision=provision)
        workflow = adapter.resolve(task)

    def authorize():
        verify_authority()
        if request is not None and scheduler.effective_task(store, request) != task:
            raise ConfigError("Worktree hiệu lực của lượt đã thay đổi")
        if request is None:
            _git_scope(Path(task.repo), Path(task.worktree), task.base_commit)
    linux = LinuxProfile(store, task, bwrap=trusted_path("bwrap"), codex=trusted_path("codex"))
    provider = provider_command(trusted_path("provider")) if "provider" in document else None
    transport = CodexSupervisor(store, task, run_id, linux, provider)
    gates = {("speckit-specify", "1"): specification, ("speckit-plan", "1"): plan,
             ("speckit-tasks", "1"): tasks, ("speckit-implement", "1"): implementation(linux.worker)}
    return Runner(store, task, workflow, Supervisor.from_profile(task, {"codex": transport}), gates,
                  authorize=authorize)


def _managed_runner(store: StateStore, request: dict, *, provision: bool = False):
    return _configured_runner(store, None, request["run_id"], request=request, provision=provision)


def main(argv: list[str] | None = None, *, runner_factory=None) -> int:
    try:
        options = _parser().parse_args(argv)
        store = StateStore(options.state_dir, read_only=options.command in (
            "review-snapshot", "progress", "scheduler-status",
        ))
        if options.command == "configure-scheduler":
            _print(store.configure_scheduler(options.max_sessions, options.worktree_root,
                                             legacy_writers_stopped=options.legacy_writers_stopped))
            return 0
        if options.command == "scheduler-status":
            _print(scheduler.scheduler_status(store))
            return 0
        if options.command in ("dispatch", "_worker"):
            def build(request, *, provision=False):
                return _managed_runner(store, request, provision=provision)

            if options.command == "dispatch":
                scheduler.dispatch(store, build, _configured_runner)
            else:
                request = next((row for row in store.read_run_requests() if row["run_id"] == options.run), None)
                if request is None:
                    raise ConfigError("Không tìm thấy yêu cầu đã tiếp nhận")
                scheduler.run_worker(store, request, build)
            return 0
        if options.command == "enqueue":
            approval: dict = {}
            runner = (runner_factory(store, options.task, options.request_id) if runner_factory else
                      _configured_runner(store, options.task, options.request_id, approval_out=approval))
            _print(scheduler.accept(store, runner, options.task, options.request_id, approval))
            return 0
        if options.command in ("start", "resume"):
            factory = runner_factory or _configured_runner
            if options.command == "start":
                run_id = options.run_id or uuid4().hex
                runner = factory(store, options.task, run_id)
                result = runner.start(run_id, lambda created_id: _print({"run_id": created_id}))
            else:
                allocation = store.read_worktree_allocation(options.run)
                if allocation is None:
                    runner = factory(store, None, options.run)
                else:
                    request = next(row for row in store.read_run_requests() if row["run_id"] == options.run)
                    runner = _managed_runner(store, request)
                result = runner.resume(options.run)
            _print(result)
            return {"completed": 0, "rejected": 3, "handed_off": 4}[result["state"]]
        if options.command == "status":
            _print(status(store, options.run))
            return 0
        if options.command == "progress":
            _print(read_progress(store, options.run))
            return 0
        if options.command == "review-snapshot":
            _print(_review_snapshot(store, options.run, options.target, options.version, options.path,
                                    historical=options.historical))
            return 0
        evidence = options.evidence.read_bytes() if options.evidence else None
        if options.command == "request":
            bound = options.target is not None or options.version is not None
            if bound and (not options.target or not options.version):
                raise ReviewError("Cần truyền cả --target và --version")
            with store._transaction(write=bound) as conn:
                target = (ReviewInbox(store)._resume_target(conn, options.run) if options.action == "resume-evidence"
                          else store._current_review(conn, options.run))
                if bound and (target is None or (target["target_id"], target["version_digest"]) !=
                              (options.target, options.version)):
                    raise ReviewError("Đích đã đổi. Tải lại bản hiện hành trước khi xuất yêu cầu")
                if target is None:
                    raise ReviewError("Lượt không có đích hiện tại cho thao tác này")
                request = export_request(options.run, target["owner_id"], target, options.action,
                                         reason=options.reason, evidence=evidence)
                with options.out.open("xb") as stream:
                    stream.write(request)
            _print({"run_id": options.run, "request_id": parse_request(request)["request_id"],
                    "path": str(options.out)})
            return 0
        result = ReviewInbox(store).submit(options.request.read_bytes(), options.signature.read_bytes(), evidence)
        _print(result)
        return 2 if result["status"] == "invalid" else 0
    except RunBusy as exc:
        if options.command not in ("start", "resume", "_worker"):
            _print({"error": "Kho đã có tiến trình điều phối"})
            return 5
        run_id = getattr(options, "run", None) or getattr(options, "run_id", None) or str(exc)
        try:
            _print(status(store, run_id))
        except KeyError:
            _print({"run_id": run_id, "state": "busy"})
        return 5
    except (ConfigError, StateConflict, ReviewError, ValueError, KeyError, OSError, sqlite3.Error) as exc:
        _print({"error": str(exc)})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
