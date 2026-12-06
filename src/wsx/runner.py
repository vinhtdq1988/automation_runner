"""Điều phối tuần tự với checkpoint và biên nhận theo mã thao tác."""

from collections.abc import Callable, Mapping
from dataclasses import asdict, replace
from hashlib import sha256
import json
from pathlib import Path
from time import monotonic_ns, sleep
from uuid import uuid4

from wsx.adapters.base import ResolvedWorkflow, Step
from wsx.config import TaskConfig, _unique_object, canonical_json, path_covers
from wsx.diagnostics import compare_failure
from wsx.gates.execution import Gate, GateInput
from wsx.handoff import HandoffReason, VerifiedResult, read_handoff, record_stop_evidence, write_handoff
from wsx.limits import BudgetStop, CostCapability, CostReceipt, UsageLedger
from wsx.linux_profile import (
    DestinationConflict, IsolationUnavailable, check_document_destinations, publication_clock_source, publish_documents,
    verify_pending_publications,
)
from wsx.liveness import Progress, verify_stop
from wsx.recovery import RecoverableGateExecutor, Recovery
from wsx.reviews import ReviewError, ReviewInbox, match_target, parse_request, verify
from wsx.run_lock import run_control_lock, run_lock, worktree_lock
from wsx.snapshots import Snapshot, SnapshotError, collect, load, read_scoped
from wsx.state import Checkpoint, RetryLimit, SessionCapacity, StateConflict, StateStore, StopRequested
from wsx.supervisor import ApprovedFile, ApprovedInputs, ApprovedVersion, Operation, StartRequest, Supervisor, SupervisorUnverified


class AuthorityChanged(StateConflict):
    """Hồ sơ, quyền hoặc worktree đã thay đổi trước khi mở hay phục hồi phiên."""


class Runner:
    def __init__(self, store: StateStore, task: TaskConfig, workflow: ResolvedWorkflow,
                 supervisor: Supervisor, gates: Mapping[tuple[str, str], Gate], *,
                 clock: Callable[[], int] = monotonic_ns,
                 wait: Callable[[float], None] = sleep, poll_seconds: float = 0.1,
                 authorize: Callable[[], None] | None = None):
        self.store = store
        self.task = task
        self.workflow = workflow
        self.supervisor = supervisor
        self.gates = RecoverableGateExecutor(store, gates)
        self.clock = clock
        self.wait = wait
        self.poll_seconds = poll_seconds
        self.authorize = authorize

    @property
    def allowed_invocations(self):
        return {step.invocation for step in self.workflow.steps if step.role == "agent"}

    @property
    def gate_versions(self) -> dict[str, list[str]]:
        versions: dict[str, list[str]] = {}
        for gate_id, version in self.gates.gates:
            versions.setdefault(gate_id, []).append(version)
        return versions

    def start(self, run_id: str, created: Callable[[str], None]) -> dict:
        with run_lock(self.store.path.parent, run_id), worktree_lock(Path(self.task.worktree)):
            self.store.create_run(self.task, self.workflow, allowed_invocations=self.allowed_invocations,
                                  gate_versions=self.gate_versions, run_id=run_id)
            created(run_id)
            return self._run(run_id)

    def resume(self, run_id: str) -> dict:
        with run_lock(self.store.path.parent, run_id):
            self.store.require_running(run_id)
            return self.run_admitted(run_id)

    def run_admitted(self, run_id: str) -> dict:
        """Kích hoạt lượt đã lưu khi bên gọi đang giữ khóa lượt."""
        with worktree_lock(Path(self.task.worktree)):
            view, checkpoint = self._state(run_id)
            if (view["config_sha256"] != self.task.digest or canonical_json(self.store.read_workflow(run_id))
                    != canonical_json(self.workflow.to_dict())):
                raise StateConflict("Hồ sơ thực thi không khớp cấu hình đã lưu của lượt")
            if checkpoint.state in ("completed", "rejected"):
                return status(self.store, run_id)
            control = self.store.read_run_control(run_id)
            if control and control["stop_state"] == "paused":
                return status(self.store, run_id)
            return self._run(run_id, recovering=view["sequence"] != 0 or checkpoint.state != "ready")

    def _run(self, run_id: str, *, recovering: bool = False) -> dict:
        clock_source = None
        if self.task.execution_profile != "fixture" and self.store.read_run_plan(run_id):
            clock_source = publication_clock_source()
        self.ledger = UsageLedger(self.store, run_id, clock=self.clock, clock_source=clock_source)
        self.segment = self.ledger.begin_active()
        self.job = None
        self.review_inbox = ReviewInbox(self.store)
        active = False
        try:
            self.store.require_running(run_id)
            if recovering:
                self._verify_authority()
                _, checkpoint = self._state(run_id)
                if any(event["kind"] == "run_paused" for event in self.store.history(run_id)):
                    verify_pending_publications(self.store, Path(self.task.worktree), run_id)
                target = self.review_inbox.resume_target(run_id)
                pending = self.review_inbox.pending(run_id, target["target_id"]) if target else []
                if checkpoint.state == "handed_off" and not pending:
                    return status(self.store, run_id)
                recovery = Recovery(self.ledger, self.supervisor)
                timeout = self.ledger.deadline_seconds(5)
                recovery.reconcile(timeout)
                if self.ledger.pending_active() is not None:
                    state = read_handoff(self.store, run_id)["last_state"] if target else checkpoint.state
                    remaining = timeout - (self.clock() - self.segment.start_ns) / 1e9
                    if remaining <= 0:
                        raise BudgetStop("Hết thời gian đối chiếu khoảng hoạt động trước")
                    action = recovery.choose(replace(checkpoint, state=state), remaining)
                    if not target and action.name in ("follow", "collect"):
                        self._session_receipt(action.operation, action.receipt)
                    raise BudgetStop("Thiếu mốc kết thúc đã xác minh của khoảng hoạt động trước")
                self.ledger.record_active(self.segment)
                active = True
                self._resume_action(run_id, recovery, checkpoint, target, pending)
            self.ledger.record_active(self.segment)
            active = True
            while True:
                view, checkpoint = self._state(run_id)
                if checkpoint.state in ("completed", "rejected", "handed_off"):
                    break
                self.store.require_running(run_id)
                self._deadline()
                step = next(step for step in self.workflow.steps if step.step_id == checkpoint.step_id)
                if checkpoint.state == "ready" and step.role == "agent":
                    self._agent(run_id, step)
                elif checkpoint.state == "awaiting_review" and step.role == "reviewer":
                    self._review(run_id, step)
                else:
                    raise StateConflict("Checkpoint chưa có hành động điều phối được xác minh")
        except StopRequested:
            active = self._pause_at_boundary(run_id, active)
        except SessionCapacity:
            # Dispatcher xét lại lượt theo vị trí chờ đã lưu.
            pass
        except DestinationConflict as exc:
            self._destination_handoff(run_id, exc, record_active=active)
        except AuthorityChanged as exc:
            self._handoff(run_id, HandoffReason.UNSAFE_TO_RETRY, str(exc), record_active=active)
            if self.store.read_held_slots(run_id):
                try:
                    Recovery(self.ledger, self.supervisor).reconcile(5, abandon_unopened=True)
                except (BudgetStop, SupervisorUnverified, StateConflict, OSError, ValueError, KeyError) as error:
                    self._record(run_id, "recovery_deferred", details={"explanation": str(error)})
        except BudgetStop as exc:
            self._budget_handoff(run_id, exc, active)
        except RetryLimit as exc:
            self._handoff(run_id, HandoffReason.RETRY_LIMIT, str(exc))
        except (SupervisorUnverified, SnapshotError, StateConflict, OSError, ValueError, KeyError, TypeError) as exc:
            self._unverified_handoff(run_id, exc, active)
        finally:
            if active:
                self.ledger.record_active(self.segment, final=True)
        return status(self.store, run_id)

    def _unverified_handoff(self, run_id: str, error: Exception, active: bool) -> None:
        publications = self.store.read_publication(run_id)
        conflict = next((item for item in reversed(publications) if item.get("reason") == "destination_conflict"), None)
        if conflict:
            self._destination_handoff(run_id, DestinationConflict(conflict["path"]), record_active=active)
            return
        control = self.store.read_run_control(run_id)
        if control and control["stop_state"] == "stop_requested":
            try:
                self._deadline() if active else self.ledger.deadline_seconds(1)
            except BudgetStop as budget_error:
                self._budget_handoff(run_id, budget_error, active)
                return
        self._stop_known_job(run_id)
        references = (self._save_json(run_id, {"kind": "document_publication", "records": publications}),) \
            if publications else ()
        self._handoff(run_id, HandoffReason.MISSING_EVIDENCE, str(error), record_active=active,
                      evidence_ids=references)

    def _budget_handoff(self, run_id: str, error: BudgetStop, active: bool) -> None:
        _, checkpoint = self._state(run_id)
        limits = self.task.limits
        if checkpoint.cost_microunits >= limits.max_cost_microunits or "ngân sách chi phí" in str(error):
            reason = HandoffReason.COST_LIMIT
        elif checkpoint.active_ns >= limits.max_active_seconds * 1_000_000_000 or "thời gian" in str(error):
            reason = HandoffReason.TIME_LIMIT
        else:
            reason = HandoffReason.MISSING_EVIDENCE
        self._stop_known_job(run_id, late=True)
        control = self.store.read_run_control(run_id)
        missing_stop = bool(control and control["stop_state"] == "stop_requested" and self.store.read_held_slots(run_id))
        explanation = str(error)
        if missing_stop:
            explanation += ". Cần biên nhận xác minh phiên đã kết thúc hoặc chưa từng mở"
        self._handoff(run_id, reason, explanation, record_active=active, missing_stop=missing_stop)

    def _pause_at_boundary(self, run_id: str, active: bool) -> bool:
        try:
            self._verify_authority()
            view, checkpoint = self._state(run_id)
            action = None
            if checkpoint.state in ("launch_pending", "running", "gate_pending") or self.ledger.pending_active():
                budget = self._deadline if active else self.ledger.deadline_seconds
                while True:
                    action = Recovery(self.ledger, self.supervisor).verify_pause(budget(5))
                    if action.name != "follow":
                        break
                    self.job = action.operation, action.receipt["job_id"]
                    if not active:
                        self.ledger.record_active(self.segment)
                        active = True
                        budget = self._deadline
                    self.wait(budget(self.poll_seconds))
                    self._session_receipt(action.operation, self.supervisor.observe(action.operation, budget(5)))
            pending = verify_pending_publications(self.store, Path(self.task.worktree), run_id)
            if action and action.name == "collect":
                self.job = None
                publication_ids = {item["operation_id"] for item in pending}
                if action.operation.operation_id not in publication_ids:
                    step = next(step for step in self.workflow.steps if step.step_id == action.operation.step_id)
                    if self._collect_output(action.operation, step, action.receipt)[0] == "unverified":
                        raise SnapshotError("Đầu ra phiên chưa đủ bằng chứng để tiếp tục từ mốc dừng")
            usage, boundary = self.ledger.close_for_pause(self.segment if active else None)
            active = False
            view, checkpoint = self._state(run_id)
            target = self.store.current_review(run_id)
            operations = [item["operation_id"] for item in pending]
            references = list(action.references) if action else []
            if pending:
                references.append(self._save_json(run_id, {"kind": "paused_publications", "records": pending}))
            if action and action.operation:
                operations.append(action.operation.operation_id)
            if target:
                load(self.store, run_id, target["snapshot_evidence_id"])
                references.append(target["snapshot_evidence_id"])
            self.store.pause_run(run_id, view["sequence"], {
                "run_id": run_id, "checkpoint_version": 1, "step_id": checkpoint.step_id,
                "source_step_id": action.operation.step_id if action and action.operation
                and action.operation.step_id != checkpoint.step_id else None,
                "operation_refs": list(dict.fromkeys(operations)), "review_refs": [target["target_id"]] if target else [],
                "evidence_ids": list(dict.fromkeys(references)), "usage": usage, "active_time_boundary": boundary,
            })
        except DestinationConflict as exc:
            self._destination_handoff(run_id, exc, record_active=active)
        except BudgetStop as exc:
            self._budget_handoff(run_id, exc, active)
        except (SupervisorUnverified, SnapshotError, StateConflict, OSError, ValueError, KeyError) as exc:
            self._unverified_handoff(run_id, exc, active)
        return active

    def _resume_action(self, run_id: str, recovery: Recovery, checkpoint: Checkpoint,
                       target: dict | None, pending: list[dict]) -> None:
        state = checkpoint.state
        if target:
            state = read_handoff(self.store, run_id, target["target_id"])["last_state"]
        action = recovery.choose(replace(checkpoint, state=state), self._deadline())
        operation = action.operation
        step_id = operation.step_id if operation else checkpoint.step_id
        step = next(step for step in self.workflow.steps if step.step_id == step_id)
        if not target and action.name == "follow":
            self.job = operation, action.receipt["job_id"]
        if not target and action.name in ("follow", "collect"):
            self._session_receipt(operation, action.receipt)
        self._deadline()
        output = None
        if target:
            if action.name == "start" or (state == "ready" and checkpoint.attempt_id):
                if (checkpoint.retries >= self.task.limits.max_retries
                        and (state == "ready" or self.store.read_operation(operation.operation_id)["ordinal"] > 1)):
                    raise RetryLimit("Đã hết số phiên thử lại")
            if state in ("ready", "launch_pending"):
                self._approved(run_id, step)
            if action.name == "start":
                self.ledger.check_resume_admission(operation, self._cost_capability())
            elif action.name == "collect":
                output = self._collect_output(operation, step, action.receipt)
                if output[0] == "unverified":
                    raise SnapshotError("Đầu ra của phiên vẫn chưa được xác minh")
            if state == "awaiting_review":
                with self.store._transaction(write=False) as conn:
                    if conn.execute("SELECT 1 FROM review_targets WHERE run_id=?", (run_id,)).fetchone() is None:
                        raise StateConflict("Thiếu đích duyệt để tiếp tục")
            for row in pending:
                try:
                    request = verify(self.task.to_dict(), row["data"], row["signature"], row["evidence"],
                                     directory=self.store.path.parent, timeout=self._deadline())
                    match_target(request, target)
                    refs = tuple(self.store.register_evidence(run_id, row[field])
                                 for field in ("data", "signature", "evidence"))
                    self._deadline()
                    recovery.reopen(request, row["evidence"], refs, state, action)
                except (ValueError, KeyError, TypeError, BudgetStop):
                    continue
                break
            else:
                raise ReviewError("Bàn giao chưa có yêu cầu với bằng chứng bổ sung đã xác minh")
        self._record(run_id, "recovery_decision", details={"action": action.name,
                     "operation_id": operation.operation_id if operation else None}, evidence=action.references)
        if action.name == "continue":
            return
        stored = self.store.read_operation(operation.operation_id)
        if action.name == "start":
            self._launch(operation, step)
        elif action.name in ("follow", "collect"):
            self._follow(operation, step, action.receipt, stored["request"]["context_files"], output=output)
        else:
            if action.name == "rerun_gate":
                operation = recovery.replace_gate(action)
            self._execute_gate(operation, step, action.snapshot, receipt=action.receipt)

    def _state(self, run_id: str) -> tuple[dict, Checkpoint]:
        view = self.store.read_run(run_id)
        checkpoint = view["checkpoint"]
        return view, Checkpoint(**{**checkpoint, "decision_ids": tuple(checkpoint["decision_ids"])})

    def _verify_authority(self) -> None:
        if self.authorize is not None:
            try:
                self.authorize()
            except (StateConflict, OSError, ValueError, KeyError) as exc:
                raise AuthorityChanged(str(exc)) from exc

    def _deadline(self, seconds: float = 5) -> float:
        self.ledger.record_active(self.segment)
        return self.ledger.deadline_seconds(seconds, segment=self.segment)

    def _record(self, run_id: str, kind: str, *, details: dict, evidence: tuple[str, ...] = (),
                **changes) -> None:
        view, checkpoint = self._state(run_id)
        self.store.record(run_id, view["sequence"], replace(checkpoint, **changes), kind,
                          details=details, evidence_ids=evidence)

    def _save_json(self, run_id: str, document: dict) -> str:
        return self.store.register_evidence(run_id, canonical_json(document).encode("utf-8"))

    def _evidence(self, run_id: str, evidence_id: str) -> bytes:
        item = self.store.read_evidence(run_id, evidence_id)
        content = item["content"] if item["path"] is None else Path(item["path"]).read_bytes()
        if sha256(content).hexdigest() != item["sha256"]:
            raise SnapshotError("Hash bằng chứng không khớp")
        return content

    def _approved(self, run_id: str, step: Step) -> tuple[ApprovedInputs | None, dict]:
        if not step.approved_inputs:
            return None, {}
        _, checkpoint = self._state(run_id)
        expected = set(step.approved_inputs)
        manifest = {}
        versions = []
        refs = {}
        for event in self.store.history(run_id, kind="review_decision"):
            decision = event["details"]
            if decision["action"] != "approve" or decision["request_id"] not in checkpoint.decision_ids:
                continue
            if not expected.intersection(decision["paths"]):
                continue
            snapshot = load(self.store, run_id, decision["snapshot_evidence_id"])
            gate_receipt = json.loads(self._evidence(run_id, decision["gate_evidence_id"]))
            if (snapshot.sha256 != decision["version_digest"]
                    or gate_receipt["snapshot_sha256"] != snapshot.sha256
                    or gate_receipt["conclusion"] != "pass"
                    or gate_receipt["attempt_id"] != snapshot.attempt_id):
                raise SnapshotError("Quyết định đã lưu không khớp snapshot và gate đã đạt")
            paths = {entry.path for entry in snapshot.manifest}
            if not paths <= expected or paths.intersection(manifest):
                raise SnapshotError("Manifest đã duyệt vượt phạm vi hoặc có tệp trùng")
            manifest.update((entry.path, entry) for entry in snapshot.manifest)
            versions.append(ApprovedVersion(decision["request_id"], snapshot.sha256))
            refs[decision["request_id"]] = snapshot.evidence_id
        if manifest.keys() != expected:
            raise SnapshotError("Thiếu snapshot đã duyệt cho bộ đầu vào")
        return ApprovedInputs(tuple(versions), tuple(manifest[path] for path in sorted(manifest))), refs

    def _agent(self, run_id: str, step: Step) -> None:
        plan = self.store.read_run_plan(run_id)
        if plan and any(item["step_id"] == step.step_id and item.get("input_mode") == "import" for item in plan["steps"]):
            self._import_spec(run_id, step, plan["source"])
            return
        self._check_destinations(run_id, step)
        approved, snapshot_refs = self._approved(run_id, step)
        context_files = {}
        if not step.approved_inputs and step.order > 1:
            root = Path(self.task.worktree)
            prior_outputs = {path for prior in self.workflow.steps[:step.order - 1] for path in prior.outputs}
            for name in prior_outputs:
                path = root / name
                if path.is_file() or path.is_symlink():
                    context_files[name] = sha256(read_scoped(root, name)).hexdigest()
                if "/contracts/" in name:
                    for contract in path.parent.rglob("*"):
                        if contract.is_file() or contract.is_symlink():
                            relative = contract.relative_to(root).as_posix()
                            context_files[relative] = sha256(read_scoped(root, relative)).hexdigest()
        _, checkpoint = self._state(run_id)
        diagnostics = ()
        diagnostic_refs = ()
        if checkpoint.attempt_id is not None:
            retries = self.store.history(run_id, kind="retry_ready")
            if not retries or retries[-1]["checkpoint"]["attempt_id"] != checkpoint.attempt_id:
                raise StateConflict("Chẩn đoán thử lại không khớp lần thử trước")
            retry = retries[-1]
            diagnostics = (retry["details"]["diagnostic"],)
            diagnostic_refs = tuple(retry["evidence_ids"])
        intent = {"description": self.task.description, "write_paths": step.write_paths,
                  "expected_outputs": step.outputs, "approved": asdict(approved) if approved else None,
                  "approved_snapshot_refs": snapshot_refs, "context_files": context_files,
                  "diagnostics": diagnostics}
        while True:
            self._verify_authority()
            delay = self._deadline(max(0.1, min(1.0, self.poll_seconds)))
            view, _ = self._state(run_id)
            try:
                operation = self.store.reserve_session(
                    run_id, view["sequence"], step.step_id, intent,
                    evidence_ids=(*snapshot_refs.values(), *diagnostic_refs),
                )
                break
            except SessionCapacity:
                # Mốc đã tính vẫn dùng được nếu tiến trình dừng trong lúc ngủ.
                self.ledger.record_active(self.segment, final=True)
                self.segment = self.ledger.begin_active()
                self.wait(delay)
        self._launch(operation, step)

    def _import_spec(self, run_id: str, step: Step, source: dict) -> None:
        from wsx.catalog import read_spec_source

        self._verify_authority()
        root = Path(self.task.worktree)
        destination, = step.outputs
        if source["commit"] != self.task.base_commit:
            raise StateConflict("Commit nguồn đặc tả không khớp lượt")
        data = read_spec_source(Path(self.task.repo), source["commit"], source["path"])
        if sha256(data).hexdigest() != source["sha256"]:
            raise StateConflict("Hash đặc tả vừa nhập không khớp kế hoạch")
        identity = sha256(f"{run_id}\0{step.step_id}\0spec_import".encode()).hexdigest()
        operation = Operation(run_id, step.step_id, identity, identity)
        if destination != source["path"]:
            publish_documents(self.store, root, run_id, step.step_id, identity, {destination: data})
        self._verify_import_destination(run_id, destination, source)
        imported = {"kind": "spec_import", "run_id": run_id, "step_id": step.step_id,
                    "source_commit": source["commit"], "source_path": source["path"],
                    "source_digest": source["sha256"]}
        snapshot = collect(self.store, operation, step.write_paths,
                           [{"path": destination, "sha256": source["sha256"]}], imported)
        reference = self._save_json(run_id, {**imported, "snapshot_ref": snapshot.evidence_id})
        view, _ = self._state(run_id)
        request = {"snapshot_sha256": snapshot.sha256, "output_status": "collected",
                   "output_evidence_id": snapshot.evidence_id, "import_receipt_id": reference,
                   "context_files": None, "tracks_dispatch": True}
        self.store.reserve_import_gate(operation, view["sequence"], request, (reference, snapshot.evidence_id))
        self._execute_gate(operation, step, snapshot)

    def _verify_import_destination(self, run_id: str, destination: str, source: dict) -> None:
        root = Path(self.task.worktree)
        if source["path"] != destination:
            check_document_destinations(self.store, run_id, root, (destination,))
        try:
            data = read_scoped(root, destination, max_bytes=1024 * 1024)
        except SnapshotError as exc:
            raise DestinationConflict(destination) from exc
        if sha256(data).hexdigest() != source["sha256"]:
            raise DestinationConflict(destination)

    def _launch(self, operation: Operation, step: Step) -> None:
        self._verify_authority()
        run_id = operation.run_id
        self.store.require_running(run_id)
        self.store.reacquire_session_slot(operation)
        self._check_destinations(run_id, step)
        intent = self.store.read_operation(operation.operation_id)["request"]
        approved, snapshot_refs = self._approved(run_id, step)
        if (canonical_json(intent["approved"]) != canonical_json(asdict(approved) if approved else None)
                or intent["approved_snapshot_refs"] != snapshot_refs):
            raise StateConflict("Đầu vào đã duyệt không khớp ý định mở phiên đã lưu")
        diagnostics = tuple(intent["diagnostics"])
        capability = self._cost_capability()
        self.ledger.admit_session(operation, capability, segment=self.segment)
        prepared = None
        if approved:
            prepared = self.supervisor.prepare(operation, approved, self._deadline())
            for evidence_id in prepared.evidence_ids:
                self._evidence(run_id, evidence_id)
            self._record(run_id, "approved_inputs_prepared",
                         details={**asdict(approved), "prepare": asdict(prepared),
                                  "expected_paths": step.approved_inputs,
                                  "snapshot_refs": snapshot_refs,
                                  "session_operation_id": operation.operation_id},
                         evidence=prepared.evidence_ids + tuple(snapshot_refs.values()))
        output_dir = self.store.path.parent / "session-output" / operation.operation_id
        output_dir.mkdir(parents=True, exist_ok=True)
        self._verify_authority()
        timeout = self._deadline()
        _, checkpoint = self._state(run_id)
        limits = self.task.limits
        request = StartRequest(operation, step.invocation, self.task.worktree, step.write_paths,
                               str(output_dir), step.permission,
                               limits.max_active_seconds * 1_000_000_000 - checkpoint.active_ns,
                               limits.max_cost_microunits - checkpoint.cost_microunits
                               - checkpoint.reserved_microunits + (capability.ceiling_microunits or 0),
                               limits.currency, approved_inputs=approved, diagnostics=diagnostics)
        receipt = self.supervisor.start(request, timeout, prepared=prepared)
        if receipt["state"] == "not_started":
            self._session_receipt(operation, receipt)
            self.store.require_running(run_id)
            raise SupervisorUnverified("Bộ giám sát chưa mở phiên")
        self._follow(operation, step, receipt, intent["context_files"])

    def _cost_capability(self) -> CostCapability | None:
        capabilities = self.supervisor.capabilities(self._deadline())
        self.ledger.verify_evidence(capabilities["evidence_ids"])
        cost = capabilities["cost"]
        if cost["mode"] == "unverified":
            return None
        self.ledger.verify_evidence(cost["evidence_ids"])
        return CostCapability(**{**cost, "evidence_ids": tuple(cost["evidence_ids"])})

    def _follow(self, operation: Operation, step: Step, receipt: dict, context_files: dict, *,
                output: tuple[str, Snapshot | None, str] | None = None) -> None:
        run_id = operation.run_id
        progress = Progress(self.clock())
        while True:
            if self.job is None and receipt["state"] == "running":
                self.job = operation, receipt["job_id"]
            self._session_receipt(operation, receipt)
            self._deadline()
            self.store.require_running(run_id)
            now = self.clock()
            previous = progress
            progress = progress.update(receipt, now)
            action, basis = progress.assess(receipt, now, step.silence_timeout_seconds)
            if action != "collect" and (action != "wait" or progress != previous or receipt["method"] == "start"):
                _, checkpoint = self._state(run_id)
                self._record(run_id, "session_liveness",
                             details={**asdict(operation), **asdict(progress), "observed_at_now_ns": now,
                                      "job_id": receipt.get("job_id"), "session_id": receipt.get("session_id"),
                                      "state": receipt["state"], "action": action, "basis": basis,
                                      "active_ns": checkpoint.active_ns,
                                      "cost_microunits": checkpoint.cost_microunits,
                                      "reserved_microunits": checkpoint.reserved_microunits},
                             evidence=tuple(receipt.get("evidence_ids", ())))
            if action == "collect":
                break
            if action == "handoff":
                raise SupervisorUnverified(basis)
            if action == "stop":
                receipt = self._stop_known_job(run_id, timeout=self._deadline(1))
                if receipt is None:
                    raise SupervisorUnverified(f"{basis}. Chưa xác nhận phiên đã dừng an toàn")
                break
            silence_remaining = step.silence_timeout_seconds - (now - progress.observed_at_ns) / 1e9
            self.wait(self._deadline(min(self.poll_seconds, silence_remaining)))
            receipt = self.supervisor.observe(operation, self._deadline())
        self.store.require_running(run_id)
        self._deadline()
        output_status, snapshot, evidence_id = output or self._collect_output(operation, step, receipt)
        self._gate(run_id, step, operation.attempt_id, snapshot, output_status, evidence_id,
                   context_files=context_files)

    def _session_receipt(self, operation: Operation, receipt: dict) -> None:
        run_id = operation.run_id
        for reference in receipt.get("evidence_ids", ()):
            self._evidence(run_id, reference)
        if receipt["state"] == "stopped_safe":
            attempt = self.store.read_attempt(run_id, operation.attempt_id)
            verify_stop(operation, attempt, receipt, lambda reference: self._evidence(run_id, reference))
        view, _ = self._state(run_id)
        self.store.attach_receipt(operation.operation_id, view["sequence"], receipt)
        if receipt["state"] in ("finished", "stopped_safe"):
            self.job = None
        if receipt["state"] in ("not_started", "unverified"):
            return
        raw_cost = receipt.get("cost_receipt")
        if raw_cost is None:
            raise BudgetStop("Thiếu biên nhận chi phí của phiên")
        cost = CostReceipt(**{**raw_cost, "evidence_ids": tuple(raw_cost["evidence_ids"])})
        if cost.operation_id != operation.operation_id or cost.attempt_id != operation.attempt_id:
            raise BudgetStop("Biên nhận chi phí sai phiên")
        for evidence_id in cost.evidence_ids:
            self._evidence(run_id, evidence_id)
        self.ledger.record_cost(cost)
        if receipt["state"] in ("finished", "stopped_safe") and not cost.final:
            raise BudgetStop("Chưa xác minh được tổng chi phí cuối của phiên")
        if receipt["state"] == "running" and cost.final:
            raise BudgetStop("Phiên còn chạy đã báo tổng chi phí cuối")

    def _collect_output(self, operation: Operation, step: Step, receipt: dict) -> tuple[str, Snapshot | None, str]:
        run_id = operation.run_id
        if self.store.read_run_plan(run_id) and step.step_id != "implement":
            records = self.store.read_publication(run_id, operation.operation_id)
            if records and records[0].get("reason") == "destination_conflict":
                raise DestinationConflict(records[0]["path"])
            if not records or records[0]["outcome"] != "published":
                raise StateConflict("Chưa xác minh nhóm công bố tài liệu")
            self._check_destinations(run_id, step)
        output_id = receipt.get("output_evidence_id")
        try:
            output = json.loads(self._evidence(run_id, output_id))
            attempt = self.store.read_attempt(run_id, operation.attempt_id)
            identity = {**asdict(operation), "job_id": attempt["job_id"] or receipt["job_id"],
                        "session_id": attempt["session_id"] or receipt.get("session_id")}
            if not isinstance(output, dict) or any(output.get(key) != value for key, value in identity.items()):
                raise SnapshotError("Biên nhận đầu ra sai phiên")
            if output["status"] == "missing" and output["manifest"] == []:
                return "missing", None, output_id
            if output["status"] != "collected":
                raise SnapshotError("Chưa xác minh tình trạng đầu ra")
            source = {"kind": "attempt_output", "evidence_id": output_id, **identity}
            snapshot = collect(self.store, operation, step.write_paths, output["manifest"], source)
            return "collected", snapshot, snapshot.evidence_id
        except (OSError, TypeError, KeyError, ValueError) as exc:
            missing = self._save_json(run_id, {**asdict(operation), "receipt_id": receipt["receipt_id"],
                                               "output_evidence_id": output_id, "missing": str(exc)})
            return "unverified", None, missing

    def _gate(self, run_id: str, step: Step, attempt_id: str, snapshot: Snapshot | None,
              output_status: str, evidence_id: str, *, revision: dict | None = None,
              revision_evidence: tuple[str, ...] = (), context_files: dict[str, str] | None = None) -> None:
        self._deadline()
        view, _ = self._state(run_id)
        kind = "review_revision" if revision else "attempt_output"
        req = {"snapshot_sha256": snapshot.sha256 if snapshot else None,
               "output_status": output_status, "output_evidence_id": evidence_id,
               "context_files": context_files, "tracks_dispatch": True}
        operation, _ = self.store.reserve_gate(
            run_id, view["sequence"], attempt_id, req, input_kind=kind,
            evidence_ids=(evidence_id, *revision_evidence), revision_request=revision,
        )
        self._execute_gate(operation, step, snapshot)

    def _execute_gate(self, operation: Operation, step: Step, snapshot: Snapshot | None, *,
                      receipt: dict | None = None) -> None:
        run_id, attempt_id = operation.run_id, operation.attempt_id
        stored = self.store.read_operation(operation.operation_id)
        req = stored["request"]
        kind = req["input_kind"]
        if kind in ("attempt_output", "review_revision"):
            self._check_destinations(run_id, step)
        elif kind == "spec_import":
            self._verify_import_destination(run_id, step.outputs[0], self.store.read_run_plan(run_id)["source"])
        view, _ = self._state(run_id)
        prepared = next((event["details"] for event in reversed(self.store.history(
            run_id, kind="approved_inputs_prepared",
        )) if event["details"]["prepare"]["operation"]["attempt_id"] == attempt_id), None)
        approved_snapshots = ()
        if prepared:
            session = self.store.read_operation(prepared["session_operation_id"])
            start = next(item for item in session["receipts"] if item["state"] in (
                "running", "finished", "stopped_safe"))
            prepared = {**prepared, "start": start}
            approved_snapshots = tuple(load(self.store, run_id, evidence_id)
                                       for evidence_id in prepared["snapshot_refs"].values())
        if receipt is None:
            inputs = GateInput(operation, stored["gate_execution_id"], step.gate_id, step.gate_version,
                               kind, snapshot, req["output_status"], req["output_evidence_id"], view["task"],
                               prepared, step.outputs, req["context_files"], approved_snapshots)
            with run_control_lock(self.store.path.parent, run_id, timeout=self._deadline()):
                self._record(run_id, "gate_dispatch", details=asdict(operation), evidence=(req["output_evidence_id"],))
            receipt = self.gates.execute(inputs, self._deadline())
        receipt_id = self._save_json(run_id, receipt)
        view, _ = self._state(run_id)
        self.store.attach_receipt(operation.operation_id, view["sequence"], receipt,
                                  evidence_ids=(receipt_id,))
        self._deadline()
        if receipt["conclusion"] == "unverified":
            self._handoff(run_id, HandoffReason.MISSING_EVIDENCE, ". ".join(receipt["checks"]),
                          evidence_ids=tuple(receipt["evidence_ids"]))
        elif kind == "review_revision":
            reviewer = self.workflow.steps[step.order]
            self._open_review(run_id, reviewer, snapshot, receipt_id,
                              passed=receipt["conclusion"] == "pass")
        elif receipt["conclusion"] == "fail":
            if kind == "spec_import":
                self._handoff(run_id, HandoffReason.UNSAFE_TO_RETRY,
                              "Spec nguồn đã chốt không qua gate. Sửa nguồn và xác nhận kế hoạch mới.",
                              evidence_ids=(*receipt["evidence_ids"], receipt_id))
                return
            comparison, diagnostic, references = compare_failure(self.store, receipt)
            evidence = (*receipt["evidence_ids"], receipt_id, *references)
            if not any(event["details"]["segment"]["gate_execution_id"] == receipt["gate_execution_id"]
                       for event in self.store.history(run_id, kind="failure_comparison")):
                self._record(run_id, "failure_comparison", details=comparison, evidence=evidence)
            self._deadline()
            _, checkpoint = self._state(run_id)
            if comparison["repeated"]:
                self._handoff(run_id, HandoffReason.REPEATED_FAILURE, "Đoạn lỗi trùng nguyên văn",
                              evidence_ids=evidence)
            elif checkpoint.retries >= self.task.limits.max_retries:
                self._handoff(run_id, HandoffReason.RETRY_LIMIT, "Đã hết số phiên thử lại",
                              evidence_ids=evidence)
            else:
                self._record(run_id, "retry_ready", details={"diagnostic": diagnostic}, evidence=evidence,
                             state="ready")
        else:
            self._advance(run_id, step, snapshot, receipt_id)

    def _advance(self, run_id: str, step: Step, snapshot: Snapshot, gate_evidence_id: str) -> None:
        if step.order == len(self.workflow.steps):
            self._record(run_id, "completed", details={"gate_evidence_id": gate_evidence_id},
                         evidence=(gate_evidence_id,), state="completed")
            return
        following = self.workflow.steps[step.order]
        if following.role == "reviewer":
            self._open_review(run_id, following, snapshot, gate_evidence_id, passed=True)
        else:
            self._record(run_id, "step_ready", details={"gate_evidence_id": gate_evidence_id},
                         evidence=(gate_evidence_id,), state="ready", step_id=following.step_id, attempt_id=None)

    def _open_review(self, run_id: str, step: Step, snapshot: Snapshot,
                     gate_evidence_id: str, *, passed: bool) -> None:
        imported = snapshot.source.get("kind") == "spec_import"
        source_step = self.workflow.steps[step.order - 2]
        if imported:
            self._verify_import_destination(run_id, source_step.outputs[0], self.store.read_run_plan(run_id)["source"])
        elif snapshot.source.get("kind") in ("attempt_output", "review_revision"):
            self._check_destinations(run_id, source_step)
        view, _ = self._state(run_id)
        target = {"target_id": uuid4().hex, "step_id": step.step_id, "owner_id": self.task.owner,
                  "version_digest": snapshot.sha256, "snapshot_evidence_id": snapshot.evidence_id,
                  "gate_evidence_id": gate_evidence_id, "attempt_id": None if imported else snapshot.attempt_id,
                  "paths": [entry.path for entry in snapshot.manifest],
                  "actions": ["approve", "reject"] if imported else
                  ["approve", "reject", "revise"] if passed else ["revise"]}
        self.store.open_review(run_id, view["sequence"], target, (snapshot.evidence_id, gate_evidence_id))

    def _check_destinations(self, run_id: str, step: Step) -> None:
        if step.step_id != "implement" and self.store.read_run_plan(run_id):
            check_document_destinations(self.store, run_id, Path(self.task.worktree), step.outputs)

    def _review(self, run_id: str, step: Step) -> None:
        target = self.store.current_review(run_id)
        if target is None:
            raise StateConflict("Thiếu đích duyệt hiện tại")
        pending = self.review_inbox.pending(run_id, target["target_id"])
        if not pending:
            self.wait(self._deadline(self.poll_seconds))
            return
        row = pending[0]
        request = parse_request(row["data"])
        verify(self.task.to_dict(), row["data"], row["signature"], row["evidence"],
               directory=self.store.path.parent, timeout=self._deadline())
        match_target(request, target)
        signed_refs = tuple(self.store.register_evidence(run_id, content)
                            for content in (row["data"], row["signature"], row["evidence"])
                            if content is not None)
        if request["action"] == "revise":
            original = self.workflow.steps[step.order - 2]
            try:
                snapshot = self._revision(run_id, original, target, request, row["evidence"], signed_refs)
            except (DestinationConflict, IsolationUnavailable):
                raise
            except (TypeError, KeyError, ValueError, OSError) as exc:
                view, _ = self._state(run_id)
                self.store.invalidate_review_request(run_id, view["sequence"], request, str(exc), signed_refs)
                return
            self._gate(run_id, original, target["attempt_id"], snapshot, "collected",
                       snapshot.evidence_id, revision=request, revision_evidence=signed_refs)
            return
        self._deadline()
        view, _ = self._state(run_id)
        following = self.workflow.steps[step.order]
        self.store.apply_review(run_id, view["sequence"], request,
                                next_step_id=following.step_id,
                                evidence_ids=(*signed_refs, target["snapshot_evidence_id"],
                                              target["gate_evidence_id"]))

    def _revision(self, run_id: str, original: Step, target: dict, request: dict,
                  evidence: bytes, signed_refs: tuple[str, ...]) -> Snapshot:
        candidate = json.loads(evidence.decode("utf-8"), object_pairs_hook=_unique_object)
        expected = {"schema_version": 1, "run_id": run_id, "target_id": target["target_id"],
                    "step_id": target["step_id"]}
        if (not isinstance(candidate, dict) or candidate.keys() != {*expected, "manifest"}
                or type(candidate["schema_version"]) is not int
                or any(candidate[key] != value for key, value in expected.items())):
            raise ReviewError("Hồ sơ ứng viên không khớp lượt và đích")
        operation = Operation(run_id, original.step_id, target["attempt_id"], request["request_id"])
        if self.store.read_run_plan(run_id):
            entries = [ApprovedFile(**entry) for entry in candidate["manifest"]]
            paths = {entry.path for entry in entries}
            if len(paths) != len(entries) or paths != set(target["paths"]) or any(
                not any(path_covers(root, path) for root in original.write_paths) for path in paths
            ):
                raise ReviewError("Manifest bản sửa phải khớp các tệp của đích duyệt")
            directory = self.store.path.parent / "review-candidates" / run_id / target["target_id"]
            documents = {entry.path: read_scoped(directory, entry.path, max_bytes=4 * 1024 * 1024)
                         for entry in entries}
            if any(sha256(documents[entry.path]).hexdigest() != entry.sha256 for entry in entries):
                raise ReviewError("Nội dung bản sửa không khớp manifest đã ký")
            self._verify_authority()
            publish_documents(self.store, Path(self.task.worktree), run_id, original.step_id,
                              operation.operation_id, documents, permit_revision=True)
        return collect(self.store, operation, original.write_paths, candidate["manifest"],
                       {"kind": "review_revision", "target_id": target["target_id"],
                        "request_id": request["request_id"], "owner_id": self.task.owner,
                        "signed_evidence_ids": signed_refs})

    def _stop_known_job(self, run_id: str, *, timeout: float = 1, late: bool = False) -> dict | None:
        if self.job is None:
            return None
        operation, job_id = self.job
        self.job = None
        self._record(run_id, "stop_requested", details={**asdict(operation), "job_id": job_id,
                                                        "after_limit": late})
        receipt = None
        raw_response = None

        def capture(request: bytes, seconds: float) -> bytes:
            nonlocal raw_response
            raw_response = self.supervisor.transport(request, seconds)
            return raw_response

        try:
            receipt = replace(self.supervisor, transport=capture).stop(operation, job_id, timeout)
            if receipt["state"] not in ("stopped_safe", "finished"):
                raise SupervisorUnverified("Phản hồi chưa xác nhận dừng an toàn")
            self._session_receipt(operation, receipt)
        except (SupervisorUnverified, StateConflict, BudgetStop, OSError, ValueError, KeyError) as exc:
            record_stop_evidence(self.store, operation, response=receipt, raw_response=raw_response,
                                 error=str(exc), late=late or isinstance(exc.__cause__, TimeoutError))
            return None
        record_stop_evidence(self.store, operation, response=receipt, raw_response=raw_response, late=late)
        return receipt

    def _destination_handoff(self, run_id: str, conflict: DestinationConflict, *, record_active: bool) -> None:
        records = self.store.read_publication(run_id)
        evidence = (self._save_json(run_id, {"kind": "document_publication", "path": conflict.path,
                                            "records": records}),)
        self._handoff(run_id, HandoffReason.DESTINATION_CONFLICT, str(conflict),
                      path=conflict.path, evidence_ids=evidence, record_active=record_active)
        if self.store.read_held_slots(run_id):
            try:
                Recovery(self.ledger, self.supervisor).reconcile(5, abandon_unopened=True)
            except (BudgetStop, SupervisorUnverified, StateConflict, OSError, ValueError, KeyError) as exc:
                self._record(run_id, "recovery_deferred", details={"explanation": str(exc)}, evidence=evidence)

    def _handoff(self, run_id: str, reason: HandoffReason, explanation: str, *,
                 evidence_ids: tuple[str, ...] = (), record_active: bool = True, path: str | None = None,
                 missing_stop: bool = False) -> None:
        if record_active:
            self.ledger.record_active(self.segment)
        view, checkpoint = self._state(run_id)
        if checkpoint.state == "handed_off":
            self._record(run_id, "recovery_deferred", details={"reason": reason.value, "explanation": explanation},
                         evidence=evidence_ids)
            return
        verified = []
        for event in self.store.history(run_id, kind="gate_receipt"):
            operation = self.store.read_operation(event["details"]["operation_id"])
            receipt = next(item for item in operation["receipts"]
                           if item["receipt_id"] == event["details"]["receipt_id"])
            if receipt["conclusion"] in ("pass", "fail") and receipt["input_kind"] != "spec_import":
                verified.append(VerifiedResult(operation["step_id"], operation["attempt_id"],
                                               receipt["conclusion"], tuple(event["evidence_ids"])))
        write_handoff(self.store, run_id, view["sequence"], reason=reason, explanation=explanation,
                      open_items=(explanation,), rerun_risks=("Kiểm tra tác động đã ghi trước khi chạy lại",),
                      verified_results=tuple(verified), evidence_ids=evidence_ids,
                      supplemental_requirements=(explanation,)
                      if reason == HandoffReason.MISSING_EVIDENCE or missing_stop else (),
                      path=path)


def status(store: StateStore, run_id: str) -> dict:
    view = store.read_run(run_id, include_review=True)
    checkpoint = view["checkpoint"]
    attempt = store.read_attempt(run_id, checkpoint["attempt_id"]) if checkpoint["attempt_id"] else None
    return {"run_id": run_id, "state": checkpoint["state"], "step_id": checkpoint["step_id"],
            "attempt": attempt, "checkpoint": {**checkpoint, "sequence": view["sequence"]},
            "usage": {key: checkpoint[key] for key in ("active_ns", "cost_microunits", "reserved_microunits", "retries")},
            "limits": view["task"]["limits"], "target": view["target"],
            "handoff": read_handoff(store, run_id)}
