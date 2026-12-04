"""Điểm vào CLI cho lượt Spec Kit và yêu cầu duyệt có chữ ký."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sqlite3
import sys
from uuid import uuid4

from wsx.config import ConfigError
from wsx.reviews import ReviewError, ReviewInbox, export_request, parse_request
from wsx.run_lock import RunBusy
from wsx.runner import status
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
    request = commands.add_parser("request")
    request.add_argument("--run", required=True)
    request.add_argument("--action", choices=("approve", "reject", "revise", "resume-evidence"), required=True)
    request.add_argument("--out", type=Path, required=True)
    request.add_argument("--reason")
    request.add_argument("--evidence", type=Path)
    submit = commands.add_parser("submit")
    submit.add_argument("--request", type=Path, required=True)
    submit.add_argument("--signature", type=Path, required=True)
    submit.add_argument("--evidence", type=Path)
    return parser


def _print(result: dict) -> None:
    print(json.dumps(result, ensure_ascii=True, allow_nan=False), flush=True)


def _fixture_runner(store: StateStore, task_path: Path | None, run_id: str):
    if not (store.path.parent / "demo-profile.json").is_file():
        raise ConfigError("Chưa có hồ sơ thực thi được đăng ký cho thư mục trạng thái")
    fixture = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "wsx_demo.py"
    if not fixture.is_file():
        raise ConfigError("Không tìm thấy fixture đã đăng ký trong bản checkout của wsx")
    return runpy.run_path(str(fixture))["load_runner"](store, task_path, run_id)


def _configured_runner(store: StateStore, task_path: Path | None, run_id: str):
    directory = store.path.parent
    profile_path = directory / "linux-profile.json"
    if not profile_path.exists():
        return _fixture_runner(store, task_path, run_id)
    if sys.platform != "linux":
        raise ConfigError("Hồ sơ Codex chạy thật yêu cầu Linux")

    from wsx.adapters.speckit import SpeckitAdapter
    from wsx.codex_supervisor import CodexSupervisor, provider_command
    from wsx.config import TaskConfig, load_linux_profile, load_task, required_text
    from wsx.gates.documents import plan, specification
    from wsx.gates.implementation import implementation
    from wsx.gates.tasks import tasks
    from wsx.linux_profile import LinuxProfile
    from wsx.reviews import verify_signature
    from wsx.runner import Runner
    from wsx.supervisor import Supervisor

    raw_profile = profile_path.read_bytes()
    document = json.loads(raw_profile)
    if not isinstance(document, dict):
        raise ConfigError("Hồ sơ Linux phải là đối tượng JSON")
    profile_sha256 = sha256(raw_profile).hexdigest()
    profile = load_linux_profile(document, profile_sha256)
    task = (load_task(task_path, {profile.profile_id: profile}) if task_path is not None
            else TaskConfig.from_dict(store.read_run(run_id)["task"]))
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
    workflow = SpeckitAdapter(workflow_path, contracts=tuple(contracts)).resolve(task)
    approval_path = directory / "pilot-approval.json"
    if not approval_path.is_file():
        raise ConfigError("Thiếu quyết định thử nghiệm có chữ ký của người phụ trách")
    approval = approval_path.read_bytes()
    expected = {"schema_version": 1, "decision": "approve-pilot", "owner": task.owner,
                "task_sha256": task.digest, "profile_sha256": profile_sha256,
                "workflow_sha256": workflow.workflow_sha256}
    if json.loads(approval) != expected:
        raise ConfigError("Quyết định thử nghiệm khác tác vụ, hồ sơ hoặc workflow hiện tại")
    verify_signature(task.to_dict(), approval, approval_path.with_suffix(".json.sig").read_bytes(),
                     directory=directory, namespace="wsx-pilot")
    linux = LinuxProfile(store, task, bwrap=trusted_path("bwrap"), codex=trusted_path("codex"))
    provider = provider_command(trusted_path("provider")) if "provider" in document else None
    transport = CodexSupervisor(store, task, run_id, linux, provider)
    gates = {("speckit-specify", "1"): specification, ("speckit-plan", "1"): plan,
             ("speckit-tasks", "1"): tasks, ("speckit-implement", "1"): implementation(linux.worker)}
    return Runner(store, task, workflow, Supervisor.from_profile(task, {"codex": transport}), gates)


def main(argv: list[str] | None = None, *, runner_factory=None) -> int:
    try:
        options = _parser().parse_args(argv)
        store = StateStore(options.state_dir)
        if options.command in ("start", "resume"):
            factory = runner_factory or _configured_runner
            if options.command == "start":
                run_id = options.run_id or uuid4().hex
                runner = factory(store, options.task, run_id)
                result = runner.start(run_id, lambda created_id: _print({"run_id": created_id}))
            else:
                result = factory(store, None, options.run).resume(options.run)
            _print(result)
            return {"completed": 0, "rejected": 3, "handed_off": 4}[result["state"]]
        if options.command == "status":
            _print(status(store, options.run))
            return 0
        evidence = options.evidence.read_bytes() if options.evidence else None
        if options.command == "request":
            target = (ReviewInbox(store).resume_target(options.run) if options.action == "resume-evidence"
                      else store.current_review(options.run))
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
        try:
            _print(status(store, str(exc)))
        except KeyError:
            _print({"run_id": str(exc), "state": "busy"})
        return 5
    except (ConfigError, StateConflict, ReviewError, ValueError, KeyError, OSError, sqlite3.Error) as exc:
        _print({"error": str(exc)})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
