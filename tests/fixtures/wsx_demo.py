"""Fixture Spec Kit có thể chạy qua CLI trên Windows và Linux."""

import argparse
from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
from time import monotonic_ns, sleep, time_ns
from uuid import uuid4

from wsx.adapters.speckit import SpeckitAdapter
from wsx.config import (
    ConfigError, TaskConfig, TrustedProfile, _git_scope, canonical_json, git_common_dir, integer, load_task, path_covers,
)
from wsx.gates.documents import plan, specification
from wsx.gates.execution import GateResult
from wsx.gates.implementation import implementation
from wsx.gates.tasks import tasks
from wsx.recovery import RecoverableGateExecutor
from wsx.run_lock import run_control_lock
from wsx.runner import Runner
from wsx.snapshots import load
from wsx.state import StateStore
from wsx.supervisor import Supervisor


FEATURE = "specs/demo"
ALTERNATE_FEATURE = "specs/demo-alternate"
SOURCE_SPEC = "specs/source/spec.md"
LOOP_SCENARIOS = {"existing-spec", "destination-conflict", "retry-once", "stop-boundaries"}
CONTRACT = "contracts/service.md"
WORKFLOW = Path(__file__).resolve().parents[2] / ".specify" / "workflows" / "speckit" / "workflow.yml"
SPEC = ("# Đặc tả\n\n## Kịch bản người dùng và nghiệm thu\n\n## Yêu cầu\n\n"
        "- FR-001 Mẫu\n\n## Tiêu chí thành công\n")
ENGLISH_SPEC = ("# Specification\n\n## User Scenarios & Testing *(mandatory)*\n\n"
                "## Requirements *(mandatory)*\n\n- FR-001 Sample\n\n## Success Criteria *(mandatory)*\n")
TASKS = """# Công việc

- [ ] T001 Xây mẫu trong `src/example.txt`. FR-001.
- [ ] T002 Cập nhật `src/example.txt`. FR-001.

## Tiền đề

```json
{"T001": [], "T002": ["T001"]}
```
"""


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{uuid4().hex}.tmp")
    with temporary.open("wb") as stream:
        stream.write(canonical_json(data).encode("utf-8"))
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True,
                          text=True).stdout.strip()


def _profile(root: Path) -> TrustedProfile:
    return TrustedProfile("fixture", "1", "speckit", "fixture", "fixture-minimal",
                          {"demo-owner": root / "owner_key.pub"}, (("fixture-check",),))


def create_demo(root: Path, scenario: str = "happy-path", *, session_seconds: int = 0) -> Path:
    integer(session_seconds, "session_seconds")
    root = root.resolve()
    worktree = root / "repo"
    worktree.mkdir(parents=True)
    _git(worktree, "init")
    (worktree / "src").mkdir()
    (worktree / "src/example.txt").write_bytes(b"base\n")
    if scenario in ("existing-spec", "destination-conflict"):
        source = worktree / SOURCE_SPEC
        source.parent.mkdir(parents=True)
        source.write_bytes(SPEC.encode("utf-8"))
    if scenario == "destination-conflict":
        conflict = worktree / FEATURE / "plan.md"
        conflict.parent.mkdir(parents=True)
        conflict.write_bytes("# Kế hoạch có sẵn\n".encode("utf-8"))
    _git(worktree, "add", ".")
    _git(worktree, "-c", "user.name=WSX Fixture", "-c", "user.email=wsx@example.test",
         "-c", "commit.gpgsign=false", "commit", "-m", "Baseline")
    base_commit = _git(worktree, "rev-parse", "HEAD")
    owner_key = root / "owner_key"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(owner_key)],
                   check=True, capture_output=True)
    state = root / "state"
    state.mkdir()
    (root / "worktrees").mkdir(mode=0o700)
    shutil.copyfile(WORKFLOW, state / "workflow.yml")
    variants = {"task.json": FEATURE}
    if scenario == "destination-conflict":
        variants["task-alternate.json"] = ALTERNATE_FEATURE
    approved = {}
    profile = _profile(root)
    for filename, feature in variants.items():
        path = root / filename
        _write_json(path, {
            "schema_version": 1, "task_id": "sample", "description": "Triển khai ví dụ",
            "repo": "repo", "worktree": "repo", "base_commit": base_commit,
            "owner": "demo-owner", "execution_profile": "fixture", "feature_dir": feature,
            "allowed_paths": {"specify": [f"{feature}/spec.md"],
                              "plan": [f"{feature}/{name}" for name in
                                       ("plan.md", "research.md", "data-model.md", "quickstart.md", CONTRACT)],
                              "tasks": [f"{feature}/tasks.md"], "implement": ["src"]},
            "limits": {"max_retries": int(scenario == "retry-once"), "max_active_seconds": 300,
                       "max_cost_microunits": 1000, "currency": "USD"},
        })
        if scenario in LOOP_SCENARIOS:
            approved[feature] = load_task(path, {profile.profile_id: profile}).digest
    profile_data = {"schema_version": 1, "scenario": scenario,
                    "session_seconds": session_seconds, "base_commit": base_commit}
    if approved:
        profile_data["approved_tasks"] = approved
    _write_json(state / "demo-profile.json", profile_data)
    return root / "task.json"


class Demo:
    def __init__(self, store: StateStore, run_id: str, task, scenario: str, session_seconds: int = 0):
        self.store = store
        self.run_id = run_id
        self.task = task
        self.scenario = scenario
        self.session_seconds = session_seconds
        self.directory = store.path.parent / "fixture"
        self.worktree = Path(task.worktree)

    def control(self) -> dict:
        path = self.store.path.parent / "fixture-control.json"
        return json.loads(path.read_bytes()) if path.is_file() else {}

    def evidence(self, data: dict) -> str:
        return self.store.register_evidence(self.run_id, canonical_json(data).encode("utf-8"))

    def clock(self) -> int:
        return monotonic_ns() + self.control().get("clock_offset_ns", 0)

    def wait_at(self, point: str, identity: dict, timeout: float) -> None:
        if self.scenario != "stop-boundaries" or self.control().get("pause_at") != {
            "point": point, "step": identity["step_id"],
        }:
            return
        directory = self.directory / "sync" / identity["operation_id"]
        release = directory / f"{point}.release"
        deadline = monotonic_ns() + int(min(timeout, 30) * 1_000_000_000)
        _write_json(directory / f"{point}.reached.json",
                    {"identity": identity, "release_file": str(release)})
        while monotonic_ns() < deadline:
            if release.is_file():
                return
            sleep(0.02)
        raise TimeoutError(f"Hết thời hạn chờ fixture tại {point}: {release}")

    def interrupt(self, point: str, identity: dict) -> None:
        wanted = self.control().get("interrupt")
        if wanted != {"point": point, "step": identity["step_id"],
                      "input_kind": identity.get("input_kind")}:
            return
        marker = self.directory / f"{self.run_id}-interruption.json"
        if marker.is_file() and json.loads(marker.read_bytes())["point"] == point:
            return
        segment = self.store.history(self.run_id, kind="active_usage")[-1]["details"]
        boundary = {key: segment[key] for key in ("segment_id", "clock_source", "start_ns")}
        boundary.update(kind="active_usage", run_id=self.run_id, final=True, end_ns=self.clock(),
                        receipt_id=f"boundary-{segment['segment_id']}")
        reference = self.evidence(boundary)
        _write_json(marker, {"point": point, "identity": identity,
                             "boundary": {**boundary, "evidence_ids": [reference]}})
        os._exit(73)

    def reconcile(self) -> dict:
        marker_path = self.directory / f"{self.run_id}-interruption.json"
        marker = json.loads(marker_path.read_bytes()) if marker_path.is_file() else {}
        control = self.control()
        if delay := control.get("reconcile_delay_seconds"):
            sleep(delay)
        receipts = []
        if marker and not control.get("hide_boundary"):
            receipts.append(marker["boundary"])
        view = self.store.read_run(self.run_id)
        attempt_id = view["checkpoint"]["attempt_id"]
        intents = [event["details"] for event in self.store.history(self.run_id, kind="session_intent")
                   if event["details"]["attempt_id"] == attempt_id]
        if intents:
            identity = {key: value for key, value in intents[-1].items() if key != "retry_reserved"}
            directory = self.directory / identity["operation_id"]
            for name, method in (("stop.json", "stop"), ("finish.json", "observe"),
                                 ("running.json", "observe"), ("start.json", "start")):
                path = directory / name
                if not path.is_file():
                    continue
                receipt = json.loads(path.read_bytes())
                if method == "start" and control.get("interruption_cost") is not None:
                    delta = control["interruption_cost"]
                    sequence = control.get("interruption_cost_sequence", 2)
                    proof = self.evidence({**identity, "receipt": "running-during-interruption",
                                           "sequence": sequence, "cost": delta})
                    receipt.update(sequence=sequence, receipt_id=f"{identity['operation_id']}-paused-{sequence}",
                                   evidence_ids=[proof])
                    receipt["cost_receipt"].update(sequence=sequence, receipt_id=receipt["receipt_id"],
                                                   total_microunits=delta, evidence_ids=[proof])
                    method = "observe"
                receipts.append({**identity, **receipt, "method": method, "schema_version": 1,
                                 "profile_id": self.task.execution_profile, "profile_version": self.task.profile_version,
                                 "config_sha256": self.task.digest})
                break
        gate_intents = [event["details"] for event in self.store.history(self.run_id, kind="gate_intent")
                        if event["details"]["attempt_id"] == attempt_id]
        if gate_intents:
            identity = gate_intents[-1]
            never_called = marker.get("point") == "gate.before" and marker.get("identity") == identity
            if never_called or control.get("gate_rerun_safe"):
                intent = self.store.read_operation(identity["operation_id"])["request"]
                proof = {**identity, "kind": "gate", "state": "not_started" if never_called else "stopped_safe",
                         "rerun_safe": True, "receipt_id": f"safe-{identity['operation_id']}",
                         **{key: intent[key] for key in ("gate_id", "gate_version", "snapshot_sha256",
                                                        "output_evidence_id")}}
                receipts.append({**proof, "evidence_ids": [self.evidence(proof)]})
        proof = self.evidence({"run_id": self.run_id, "fixture": "reconcile"})
        return {"state": "verified", "evidence_ids": [proof], "receipts": receipts}

    def __call__(self, raw: bytes, timeout: float) -> bytes:
        request = json.loads(raw)
        method = request["method"]
        response = {key: request[key] for key in (
            "schema_version", "method", "profile_id", "profile_version", "config_sha256",
            "run_id", "step_id", "attempt_id", "operation_id",
        ) if key in request}
        if method == "capabilities":
            evidence = self.evidence({"fixture": "isolation and cost capability"})
            response.update(clock_source="fixture-clock", evidence_ids=[evidence], tracks_operations=True,
                            isolated_permissions=True, permission_policy_id=self.task.permission_policy_id,
                            cost={"mode": "metered", "source": "fixture-cost", "currency": "USD",
                                  "controls_in_flight": True, "evidence_ids": [evidence]})
        elif method == "prepare":
            response.update(self.prepare(request))
        elif method in ("start", "observe", "stop"):
            if method == "start":
                if not (self.directory / request["operation_id"] / "start.json").is_file():
                    self.wait_at("session.before", {key: request[key] for key in (
                        "run_id", "step_id", "attempt_id", "operation_id",
                    )}, timeout)
                self.interrupt("session.before", request)
            response.update(self.session(request))
            if method == "start":
                self.interrupt("session.after", request)
        elif method == "reconcile":
            response.update(self.reconcile())
        else:
            raise ValueError(f"Thao tác fixture chưa được hỗ trợ: {method}")
        return canonical_json(response).encode("utf-8")

    def prepare(self, request: dict) -> dict:
        operation_id = request["operation_id"]
        saved = self.directory / operation_id / "prepared.json"
        if saved.is_file():
            return json.loads(saved.read_bytes())
        stored = self.store.read_operation(operation_id)["request"]
        if stored["approved"] != request["inputs"]:
            raise ValueError("Manifest đầu vào không khớp checkpoint")
        if self.control().get("mutate_after_approval") == request["step_id"]:
            for entry in request["inputs"]["manifest"]:
                (self.worktree / entry["path"]).write_bytes(b"changed after approval\n")
            if request["step_id"] == "tasks":
                (self.worktree / self.task.feature_dir / "contracts/extra.md").write_bytes(b"not approved\n")
        view = self.directory / operation_id / "readonly"
        manifest = {}
        for snapshot_id in stored["approved_snapshot_refs"].values():
            snapshot = load(self.store, self.run_id, snapshot_id)
            for entry in snapshot.manifest:
                target = view / entry.path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(snapshot.read(entry.path))
                target.chmod(stat.S_IREAD)
                manifest[entry.path] = entry.sha256
        if manifest != {entry["path"]: entry["sha256"] for entry in request["inputs"]["manifest"]}:
            raise ValueError("Manifest chuẩn bị không khớp")
        proof = self.evidence({"operation_id": operation_id, "manifest": manifest, "read_only": True})
        prepared = {"state": "prepared", "receipt_id": f"prepare-{operation_id}",
                    "workspace_id": operation_id, "inputs_sha256": request["inputs_sha256"],
                    "manifest": request["inputs"]["manifest"], "read_only": True,
                    "other_versions_hidden": True, "separate_write_area": True, "evidence_ids": [proof]}
        _write_json(self.directory / operation_id / "prepared.json", prepared)
        return prepared

    def session(self, request: dict) -> dict:
        operation_id = request["operation_id"]
        directory = self.directory / operation_id
        method = request["method"]
        started = directory / "start.json"
        if method == "start" and started.is_file():
            return json.loads(started.read_bytes())
        identity = {key: request[key] for key in ("run_id", "step_id", "attempt_id", "operation_id")}
        if method == "observe" and not started.is_file():
            absent = {**identity, "state": "not_started", "sequence": 0, "receipt_id": f"absent-{operation_id}"}
            return {**absent, "evidence_ids": [self.evidence(absent)]}
        if method == "observe":
            self.wait_at("session.observe", identity, 15)
        running_sequence = 1
        running = directory / "running.json"
        if running.is_file():
            progress = json.loads(running.read_bytes())
            running_sequence = progress["sequence"]
        if method == "observe":
            for name in ("stop.json", "finish.json"):
                terminal = directory / name
                if terminal.is_file():
                    return json.loads(terminal.read_bytes())
            elapsed = max(0, time_ns() - started.stat().st_mtime_ns)
            if elapsed < self.session_seconds * 1_000_000_000:
                ordinal = 2 + elapsed // 5_000_000_000
                if running_sequence >= ordinal:
                    return progress
                receipt = json.loads(started.read_bytes())
                receipt.update(receipt_id=f"{operation_id}-running-{ordinal}",
                               sequence=ordinal, progress_sequence=ordinal)
                _write_json(running, receipt)
                return receipt
        if self.control().get("unverified_stop") and method == "stop":
            return {"state": "unverified", "job_id": f"job-{operation_id}",
                    "receipt_id": f"{operation_id}-unverified", "sequence": running_sequence + 1}
        metering_sequence = self.control().get("interruption_cost_sequence", 2)
        metering_sequence = max(metering_sequence, running_sequence)
        sequence = {"start": 1, "observe": metering_sequence + 1, "stop": metering_sequence + 2}[method]
        job_id, session_id = f"job-{operation_id}", f"session-{operation_id}"
        state = {"start": "running", "observe": "finished", "stop": "stopped_safe"}[method]
        receipt_id = f"{operation_id}-{sequence}"
        proof = self.evidence({**identity, "receipt_id": receipt_id, "job_id": job_id, "state": state})
        result = {"state": state, "receipt_id": receipt_id, "sequence": sequence,
                  "job_id": job_id, "session_id": session_id, "progress_sequence": sequence,
                  "evidence_ids": [proof], "cost_receipt": {
                      "receipt_id": receipt_id, "operation_id": operation_id, "attempt_id": request["attempt_id"],
                      "source": "fixture-cost", "currency": "USD", "sequence": sequence,
                      "total_microunits": max(self.control().get("session_cost", 2),
                                             self.control().get("interruption_cost", 0)) if sequence > 1 else 0,
                      "final": sequence > 1, "evidence_ids": [proof],
                  }}
        if method == "start":
            payload = request["request"]
            if any(payload["permission"][f"allow_{action}"] for action in ("merge", "deploy", "delete", "elevation")):
                raise ValueError("Phiên fixture yêu cầu quyền không được phép")
            prepared = request["prepared"]
            if payload["approved_inputs"] is not None:
                expected = json.loads((directory / "prepared.json").read_bytes())
                if any(prepared[field] != expected[field] for field in
                       ("receipt_id", "workspace_id", "manifest", "inputs_sha256", "evidence_ids")):
                    raise ValueError("Phiên fixture có biên nhận prepare sai")
                reads = {}
                for entry in prepared["manifest"]:
                    file = directory / "readonly" / entry["path"]
                    content = file.read_bytes()
                    if file.stat().st_mode & stat.S_IWRITE or sha256(content).hexdigest() != entry["sha256"]:
                        raise ValueError("Phiên fixture không đọc được bản duyệt chỉ đọc")
                    reads[entry["path"]] = content.decode("utf-8")
                _write_json(directory / "reads.json", reads)
                result.update(workspace_id=expected["workspace_id"], prepare_receipt_id=expected["receipt_id"],
                              inputs_sha256=expected["inputs_sha256"])
            with run_control_lock(self.store.path.parent, self.run_id, timeout=5):
                self.store.require_running(self.run_id)
                _write_json(directory / "request.json", payload)
                _write_json(started, result)
        elif method == "observe":
            self.wait_at("session.finish", identity, 15)
            finished = directory / "finish.json"
            manifest = self.outputs(identity)
            result["output_evidence_id"] = self.evidence(
                {**identity, "job_id": job_id, "session_id": session_id,
                 "status": "collected", "manifest": manifest},
            )
            _write_json(finished, result)
        else:
            result.update(process_evidence_id=proof, pending_effects_evidence_id=proof, pending_effects=False)
            _write_json(directory / "stop.json", result)
        return result

    def outputs(self, operation: dict) -> list[dict]:
        step = operation["step_id"]
        feature = self.task.feature_dir
        if step == "specify":
            spec = {"bad-spec": "# Thiếu mục\n", "english-spec": ENGLISH_SPEC}.get(self.scenario, SPEC)
            files = {f"{feature}/spec.md": spec}
        elif step == "plan":
            if (self.scenario == "destination-conflict" and feature == FEATURE
                    and (self.worktree / feature / "plan.md").exists()):
                raise FileExistsError(f"Đích kế hoạch fixture đã có tệp: {feature}/plan.md")
            files = {f"{feature}/{name}": "# Kế hoạch mẫu\n" for name in
                     ("plan.md", "research.md", "data-model.md", "quickstart.md", CONTRACT)}
            if self.scenario == "bad-plan":
                del files[f"{feature}/{CONTRACT}"]
        elif step == "tasks":
            content = {
                "bad-tasks": TASKS.replace("src/example.txt", "outside/example.txt"),
                "bad-dependency": TASKS.replace('"T001": []', '"T001": ["T002"]'),
                "unknown-dependency": TASKS.replace('"T002": ["T001"]', '"T002": ["T999"]'),
            }.get(self.scenario, TASKS)
            files = {f"{feature}/tasks.md": content}
        else:
            files = {"src/example.txt": "implemented\n"}
        manifest = []
        for name, text in files.items():
            if not any(path_covers(path, name) for path in self.task.write_paths(step)):
                raise ValueError("Fixture không được ghi ngoài phạm vi")
            path = self.worktree / name
            if path.resolve() != path:
                raise ValueError("Fixture không được ghi qua liên kết")
            path.parent.mkdir(parents=True, exist_ok=True)
            content = text.encode("utf-8")
            path.write_bytes(content)
            manifest.append({"path": name, "sha256": sha256(content).hexdigest()})
        return manifest

    def worker(self, request: dict, timeout: float) -> dict:
        directory = Path(request["snapshot_directory"])
        if directory.is_relative_to(self.worktree):
            raise ValueError("Worker nhận snapshot trong worktree")
        code = 0
        for entry in request["manifest"]:
            content = (directory / entry["path"]).read_bytes()
            if not content.strip() or sha256(content).hexdigest() != entry["sha256"]:
                code = 1
        result = {**request, "stopped": True, "exit_codes": [code for _ in request["checks"]],
                  "log": "Kiểm tra fixture đã chạy\n"}
        if self.scenario == "bad-implementation":
            result["snapshot_sha256"] = "0" * 64
        return result

    def gate(self, function):
        def evaluate(inputs, timeout):
            identity = self.store.history(self.run_id, kind="gate_intent")[-1]["details"]
            self.wait_at("gate.worker", identity, timeout)
            result = function(inputs, timeout)
            self.interrupt("gate.worker", identity)
            if (self.scenario == "retry-once" and inputs.operation.step_id == "specify"
                    and inputs.input_kind == "attempt_output"
                    and self.store.read_run(self.run_id)["checkpoint"]["retries"] == 0):
                return GateResult("fail", ("Gate đặc tả fixture trượt ở lần đầu",))
            if inputs.input_kind == "review_revision":
                forced = self.control().get("revision_result")
                if forced in ("unverified", "fail"):
                    return GateResult(forced, ("Kết quả gate ứng viên do fixture điều khiển",))
            return result
        return evaluate


class DemoGateExecutor(RecoverableGateExecutor):
    def __init__(self, store, gates, demo):
        super().__init__(store, gates)
        self.demo = demo

    def execute(self, inputs, timeout):
        identity = self.store.history(inputs.operation.run_id, kind="gate_intent")[-1]["details"]
        self.demo.interrupt("gate.before", identity)
        _write_json(self.demo.directory / "gate-calls" / f"{inputs.operation.operation_id}.json", identity)
        receipt = super().execute(inputs, timeout)
        self.demo.interrupt("gate.after", identity)
        return receipt


def _verify_demo_worktree(root: Path, profile_data: dict, task: TaskConfig, allocation: dict | None) -> None:
    repo = (root / "repo").resolve(strict=True)
    if Path(task.repo) != repo or task.base_commit != profile_data["base_commit"]:
        raise ConfigError("Hồ sơ fixture chỉ dùng repo và commit mẫu đã tạo")
    approved = profile_data.get("approved_tasks")
    if approved is None:
        if task.feature_dir != FEATURE:
            raise ConfigError("Thư mục đặc tả nằm ngoài cấu hình fixture")
    elif approved.get(task.feature_dir) != replace(task, worktree=str(repo)).digest:
        raise ConfigError("Tác vụ khác cấu hình chính xác được hồ sơ fixture cấp")
    worktree = Path(task.worktree)
    if allocation is None:
        if worktree != repo:
            raise ConfigError("Fixture thiếu cấp worktree đã lưu")
    elif (allocation["state"] != "ready" or worktree == repo
          or worktree != Path(allocation["expected_path"])
          or task.digest != allocation["effective_sha256"]
          or task.base_commit != allocation["base_commit"] or task.repo != allocation["repo"]
          or git_common_dir(repo) != Path(allocation["common_dir"])
          or (approved is not None and worktree != root / "worktrees" / allocation["run_id"])):
        raise ConfigError("Cấu hình hiệu lực không khớp cấp worktree của fixture")
    if worktree.resolve(strict=True) != worktree:
        raise ConfigError("Đường dẫn worktree của fixture đã thay đổi")
    _git_scope(repo, worktree, task.base_commit)


def load_runner(store: StateStore, task_path: Path | None, run_id: str, *,
                effective_task: TaskConfig | None = None) -> Runner:
    root = store.path.parent.parent
    profile_data = json.loads((store.path.parent / "demo-profile.json").read_bytes())
    profile = _profile(root)
    allocation = None
    if effective_task is not None:
        if task_path is not None:
            raise ConfigError("Fixture nhận một nguồn cấu hình cho mỗi lượt")
        task = effective_task
        allocation = store.read_worktree_allocation(run_id)
        if allocation is None:
            raise ConfigError("Fixture thiếu cấp worktree đã lưu")
    elif task_path is not None:
        task = load_task(task_path, {profile.profile_id: profile})
    else:
        saved = store.read_run(run_id)["task"]
        task = TaskConfig.from_dict(saved)
        allocation = store.read_worktree_allocation(run_id)
    if (task.execution_profile, task.profile_version, task.adapter_id, task.supervisor_id,
            task.permission_policy_id, task.checks, task.owner_key) != (
            profile.profile_id, profile.version, profile.adapter_id, profile.supervisor_id,
            profile.permission_policy_id, profile.checks, str(profile.owner_keys.get(task.owner))):
        raise ConfigError("Hồ sơ fixture đã lưu không khớp hồ sơ tin cậy")
    _verify_demo_worktree(root, profile_data, task, allocation)
    demo = Demo(store, run_id, task, profile_data["scenario"],
                integer(profile_data.get("session_seconds", 0), "session_seconds"))
    workflow = SpeckitAdapter(store.path.parent / "workflow.yml", contracts=(CONTRACT,)).resolve(task)
    gates = {("speckit-specify", "1"): demo.gate(specification), ("speckit-plan", "1"): demo.gate(plan),
             ("speckit-tasks", "1"): tasks, ("speckit-implement", "1"): implementation(demo.worker)}
    if demo.scenario == "stop-boundaries":
        for key in (("speckit-tasks", "1"), ("speckit-implement", "1")):
            gates[key] = demo.gate(gates[key])
    runner = Runner(store, task, workflow, Supervisor(task, demo), gates,
                    clock=demo.clock, wait=sleep, poll_seconds=0.05)
    runner.gates = DemoGateExecutor(store, gates, demo)
    return runner


def recovery_evidence(root: Path, view: dict, references: list[str]) -> Path:
    path = root / f"resume-evidence-{uuid4().hex}.json"
    _write_json(path, {"schema_version": 1, "run_id": view["run_id"], "evidence_ids": references,
                       "handoff_id": view["handoff"]["handoff_id"]})
    return path


def revision(root: Path, view: dict, *, label: str = "Sửa đổi") -> Path:
    target = view["target"]
    store = StateStore(root / "state", read_only=True)
    task = TaskConfig.from_dict(store.read_run(view["run_id"])["task"])
    allocation = store.read_worktree_allocation(view["run_id"])
    profile_data = json.loads((root / "state/demo-profile.json").read_bytes())
    _verify_demo_worktree(root, profile_data, task, allocation)
    worktree = Path(task.worktree)
    manifest = []
    for name in target["paths"]:
        path = worktree / name
        if path.resolve() != path or not path.is_relative_to(worktree):
            raise ConfigError("Đường dẫn bản sửa nằm ngoài worktree fixture")
        content = path.read_bytes() + f"\n{label}\n".encode("utf-8")
        path.write_bytes(content)
        manifest.append({"path": name, "sha256": sha256(content).hexdigest()})
    path = root / f"revision-{target['target_id']}.json"
    _write_json(path, {"schema_version": 1, "run_id": view["run_id"], "target_id": target["target_id"],
                       "step_id": target["step_id"], "manifest": manifest})
    return path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--scenario", default="happy-path")
    parser.add_argument("--session-seconds", type=int, default=0)
    args = parser.parse_args()
    if args.session_seconds < 0:
        parser.error("--session-seconds phải không âm")
    task = create_demo(args.root, args.scenario, session_seconds=args.session_seconds)
    if args.scenario not in LOOP_SCENARIOS:
        print(task)
        return
    root = task.parent
    result = {"task": str(task), "repo": str(root / "repo"), "state_dir": str(root / "state")}
    if args.scenario in ("existing-spec", "destination-conflict"):
        result["source_path"] = SOURCE_SPEC
    if args.scenario == "destination-conflict":
        result["alternate_task"] = str(root / "task-alternate.json")
        result["feature_dirs"] = [FEATURE, ALTERNATE_FEATURE]
    if args.scenario == "stop-boundaries":
        result["synchronization"] = {
            "control_file": str(root / "state/fixture-control.json"),
            "markers": str(root / "state/fixture/sync"),
            "example_control": {"pause_at": {"point": "session.before", "step": "specify"}},
            "points": ["session.before", "gate.worker"],
            "release": "Đọc release_file trong marker *.reached.json và tạo tệp rỗng tại đường dẫn đó ngay khi marker xuất hiện.",
        }
    print(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()
