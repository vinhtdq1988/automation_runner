"""Đối chiếu tác động đã lưu trước khi tiếp tục một lượt."""

from dataclasses import asdict, dataclass, replace
import json
from time import monotonic, monotonic_ns
from uuid import uuid4

from wsx.config import _unique_object, canonical_json, integer, required_text
from wsx.gates.execution import GateExecutor, GateInput
from wsx.limits import BudgetStop, UsageLedger
from wsx.liveness import verify_stop
from wsx.reviews import ReviewError, ReviewInbox
from wsx.snapshots import Snapshot, load
from wsx.state import Checkpoint, StateConflict
from wsx.supervisor import Operation, Supervisor, SupervisorUnverified


@dataclass(frozen=True)
class RecoveryAction:
    name: str
    references: tuple[str, ...] = ()
    operation: Operation | None = None
    receipt: dict | None = None
    snapshot: Snapshot | None = None


class RecoverableGateExecutor(GateExecutor):
    def execute(self, inputs: GateInput, timeout: float) -> dict:
        receipt = super().execute(inputs, timeout)
        operation = inputs.operation
        run_id = operation.run_id
        reference = self.store.register_evidence(run_id, canonical_json(receipt).encode("utf-8"))
        view = self.store.read_run(run_id)
        checkpoint = Checkpoint(**{**view["checkpoint"], "decision_ids": tuple(view["checkpoint"]["decision_ids"])})
        self.store.record(run_id, view["sequence"], checkpoint, "gate_result_saved",
                          details={**asdict(operation), "result_evidence_id": reference},
                          evidence_ids=(reference, *receipt["evidence_ids"]))
        return receipt


class Recovery:
    def __init__(self, ledger: UsageLedger, supervisor: Supervisor):
        self.ledger = ledger
        self.store = ledger.store
        self.run_id = ledger.run_id
        self.supervisor = supervisor
        self.receipts: list[dict] = []
        self.references: tuple[str, ...] = ()

    def reconcile(self, timeout: float, *, abandon_unopened: bool = False) -> None:
        """Đối chiếu dưới khóa lượt, giữ chỗ cho mọi ý định còn có thể mở."""
        deadline = monotonic() + timeout
        report = self.supervisor.reconcile(self.run_id, timeout)
        if report["state"] != "verified":
            raise SupervisorUnverified("Bộ giám sát chưa xác minh được dữ liệu khôi phục")
        self.ledger.verify_evidence(report["evidence_ids"])
        self.references = tuple(report["evidence_ids"])
        self.receipts = report["receipts"]
        for receipt in self.receipts:
            if receipt.get("kind") == "active_usage":
                self.ledger.reconcile_active(receipt)
                self.references += tuple(receipt["evidence_ids"])
        for slot in self.store.read_held_slots(self.run_id):
            operation = Operation(*(slot[key] for key in ("run_id", "step_id", "attempt_id", "operation_id")))
            stored = self.store.read_operation(operation.operation_id)
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise BudgetStop("Hết thời gian đối chiếu slot phiên AI")
            receipt = (self.supervisor.observe(operation, remaining) if abandon_unopened
                       else self._observe_session(operation, stored, remaining))
            self._session(operation, stored, receipt)
            if receipt["state"] in ("finished", "stopped_safe"):
                view = self.store.read_run(self.run_id)
                self.store.attach_receipt(operation.operation_id, view["sequence"], receipt)
            elif receipt["state"] == "not_started" and abandon_unopened:
                view = self.store.read_run(self.run_id)
                if view["checkpoint"]["state"] != "handed_off":
                    raise StateConflict("Chỉ hủy ý định chưa mở của lượt đã bàn giao")
                self.store.attach_receipt(operation.operation_id, view["sequence"], receipt)
                view = self.store.read_run(self.run_id)
                self.store.abandon_unopened_session(operation.operation_id, view["sequence"], receipt)
            if receipt not in self.receipts:
                self.receipts.append(receipt)
        self._reconcile_publication_segment()

    def _reconcile_publication_segment(self) -> None:
        from wsx.linux_profile import publication_clock_source

        pending = self.ledger.pending_active()
        if pending is None or pending["clock_source"] != publication_clock_source():
            return
        if self.store.read_held_slots(self.run_id):
            return
        checkpoint = self.store.read_run(self.run_id)["checkpoint"]
        now = monotonic_ns()
        for record in reversed(self.store.read_publication(self.run_id)):
            boundary = record.get("active_boundary")
            if (not boundary or record["step_id"] != checkpoint["step_id"] or pending["end_ns"] > now
                    or any(boundary[key] != pending[key] for key in ("segment_id", "clock_source", "start_ns"))
                    or not pending["start_ns"] <= boundary["observed_ns"] <= now):
                continue
            # Sau khi đã đối chiếu phiên và giữ khóa lượt, tính đến mốc xác minh này là cận trên.
            proof = {"run_id": self.run_id, "segment_id": pending["segment_id"],
                     "clock_source": pending["clock_source"], "start_ns": pending["start_ns"],
                     "end_ns": now, "final": True,
                     "receipt_id": f"publication-boundary-{record['operation_id']}"}
            reference = self.store.register_evidence(
                self.run_id, canonical_json({**proof, "operation_id": record["operation_id"]}).encode("utf-8"),
            )
            self.ledger.reconcile_active({**proof, "evidence_ids": [reference]})
            self.references += (reference,)
            break

    def verify_pause(self, timeout: float) -> RecoveryAction:
        """Chỉ dùng bằng chứng của công việc đã giao trước khi nhận dừng."""
        deadline = monotonic() + timeout
        self.reconcile(timeout)
        view = self.store.read_run(self.run_id)
        checkpoint = Checkpoint(**{**view["checkpoint"], "decision_ids": tuple(view["checkpoint"]["decision_ids"])})
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise SupervisorUnverified("Hết thời hạn đối chiếu công việc trước khi dừng")
        action = self.choose(checkpoint, remaining)
        if action.name == "start":
            self.store.attach_receipt(action.operation.operation_id, view["sequence"], action.receipt)
            self.store.release_unopened_slot(action.operation, action.receipt)
        elif action.name == "collect":
            self.store.attach_receipt(action.operation.operation_id, view["sequence"], action.receipt)
        elif action.name == "reuse_gate":
            self.store.attach_receipt(action.operation.operation_id, view["sequence"], action.receipt)
        return action

    def choose(self, checkpoint: Checkpoint, timeout: float) -> RecoveryAction:
        if checkpoint.state in ("ready", "awaiting_review"):
            return RecoveryAction("continue", self.references)
        if checkpoint.state == "gate_pending" and checkpoint.attempt_id is None:
            imported = self.store.read_import_gate(self.run_id)
            if imported and imported["step_id"] == checkpoint.step_id:
                operation = Operation(*(imported[key] for key in ("run_id", "step_id", "attempt_id", "operation_id")))
                return self._gate(operation, None)
        kind = "gate" if checkpoint.state == "gate_pending" else "session"
        operation = self._intent(checkpoint, kind)
        if kind == "gate":
            session = self._intent(checkpoint, "session")
            stored_session = self.store.read_operation(session.operation_id)
            receipt = stored_session["receipts"][-1]
            self._session(session, stored_session, receipt)
            return self._gate(operation, receipt)
        stored = self.store.read_operation(operation.operation_id)
        if not stored["is_open"]:
            receipt = stored["receipts"][-1]
            if receipt["state"] == "not_started":
                raise StateConflict("Ý định mở phiên đã bị hủy vĩnh viễn")
        else:
            receipt = self._observe_session(operation, stored, timeout)
        self._session(operation, stored, receipt)
        action = {"not_started": "start", "running": "follow", "finished": "collect",
                  "stopped_safe": "collect"}[receipt["state"]]
        references = (*self.references, *receipt["evidence_ids"])
        if receipt.get("cost_receipt"):
            references += tuple(receipt["cost_receipt"]["evidence_ids"])
        return RecoveryAction(action, references, operation, receipt)

    def _observe_session(self, operation: Operation, stored: dict, timeout: float) -> dict:
        candidates = [item for item in self.receipts if item.get("operation_id") == operation.operation_id
                      and item.get("method") in ("start", "observe", "stop")]
        if candidates:
            receipt = max(candidates, key=lambda item: integer(item.get("sequence"), "sequence"))
            if not stored["receipts"] or receipt["sequence"] >= stored["receipts"][-1]["sequence"]:
                return receipt
        return self.supervisor.observe(operation, timeout)

    def _intent(self, checkpoint: Checkpoint, kind: str) -> Operation:
        for event in reversed(self.store.history(self.run_id, kind=f"{kind}_intent")):
            data = event["details"]
            if data["attempt_id"] == checkpoint.attempt_id:
                return Operation(*(data[key] for key in ("run_id", "step_id", "attempt_id", "operation_id")))
        raise StateConflict("Thiếu ý định khớp lần thử hiện tại")

    def _session(self, operation: Operation, stored: dict, receipt: dict) -> None:
        task = self.supervisor.task
        expected = {**asdict(operation), "schema_version": 1, "profile_id": task.execution_profile,
                    "profile_version": task.profile_version, "config_sha256": task.digest}
        if (type(receipt.get("schema_version")) is not int
                or any(receipt.get(key) != value for key, value in expected.items())
                or receipt.get("method") not in ("start", "observe", "stop")):
            raise SupervisorUnverified("Biên nhận khôi phục sai định danh phiên")
        Supervisor._job_receipt(receipt["method"], receipt)
        state = receipt["state"]
        prior = stored["receipts"][-1] if stored["receipts"] else None
        if (state == "unverified" or (prior is not None and (
                receipt["sequence"] < prior["sequence"] or (
                    receipt["sequence"] == prior["sequence"] and receipt != prior)))
                or (stored["state"] in ("finished", "stopped_safe") and state != stored["state"])
                or any(stored[key] is not None and receipt.get(key) != stored[key]
                       for key in ("job_id", "session_id"))):
            raise SupervisorUnverified("Chưa xác minh được phiên hiện tại hoặc thứ tự biên nhận")
        self.ledger.verify_evidence(receipt["evidence_ids"])
        if state == "not_started":
            return
        if stored["request"]["approved"]:
            prepared = next((event["details"]["prepare"] for event in reversed(self.store.history(
                self.run_id, kind="approved_inputs_prepared"))
                if event["details"]["session_operation_id"] == operation.operation_id), None)
            start = next((item for item in stored["receipts"] if item.get("prepare_receipt_id")
                          and item["state"] in ("running", "finished", "stopped_safe")), None) or receipt
            if prepared is None or any(start.get(key) != prepared[value] for key, value in (
                ("workspace_id", "workspace_id"), ("prepare_receipt_id", "receipt_id"),
                ("inputs_sha256", "inputs_sha256"),
            )):
                raise SupervisorUnverified("Chưa xác minh phiên đã mở trong vùng đầu vào được duyệt")
            self.ledger.verify_evidence(prepared["evidence_ids"])
        if state == "stopped_safe":
            verify_stop(operation, stored, receipt, lambda ref: self.ledger.verify_evidence([ref]))
        data = receipt.get("cost_receipt")
        if not isinstance(data, dict):
            raise BudgetStop("Thiếu tổng chi phí của phiên khi đối chiếu")
        self.ledger.reconcile_cost(operation, data, final=state != "running")

    def _gate(self, operation: Operation, session: dict | None) -> RecoveryAction:
        stored = self.store.read_operation(operation.operation_id)
        request = stored["request"]
        output = request["output_evidence_id"]
        self.ledger.verify_evidence([output])
        snapshot = load(self.store, self.run_id, output) if request["output_status"] == "collected" else None
        if snapshot is not None and (snapshot.sha256 != request["snapshot_sha256"]
                or (snapshot.step_id, snapshot.attempt_id) != (operation.step_id, operation.attempt_id)
                or snapshot.source.get("kind") != request["input_kind"]
                or (request["input_kind"] == "review_revision"
                    and snapshot.source.get("request_id") != request.get("review_request_id"))):
            raise StateConflict("Snapshot khôi phục không khớp ý định gate")
        if request["input_kind"] == "spec_import":
            self.ledger.verify_evidence([request["import_receipt_id"]])
            record = self.store.read_evidence(self.run_id, request["import_receipt_id"])
            imported = json.loads(record["content"])
            plan = self.store.read_run_plan(self.run_id)
            source = plan["source"] if plan else {}
            expected = {"kind": "spec_import", "run_id": self.run_id, "step_id": operation.step_id,
                        "source_commit": source.get("commit"), "source_path": source.get("path"),
                        "source_digest": source.get("sha256")}
            if snapshot is None or snapshot.source != expected or imported != {**expected, "snapshot_ref": output}:
                raise StateConflict("Biên nhận nhập không khớp nguồn và snapshot")
        elif request["input_kind"] == "review_revision":
            if snapshot is None:
                raise StateConflict("Thiếu snapshot ứng viên đã ký")
            self.ledger.verify_evidence(snapshot.source["signed_evidence_ids"])
        elif request["output_status"] == "collected":
            if snapshot.source.get("evidence_id") != session.get("output_evidence_id"):
                raise StateConflict("Nguồn snapshot không khớp biên nhận đầu ra của phiên")
            self.ledger.verify_evidence([session["output_evidence_id"]])
        elif request["output_status"] == "missing" and output != session.get("output_evidence_id"):
            raise StateConflict("Chứng cứ thiếu đầu ra không khớp phiên")
        receipt = stored["receipts"][-1] if stored["receipts"] else self._durable_gate(stored)
        if receipt is not None:
            self._verify_gate(stored, receipt)
            if receipt["conclusion"] in ("pass", "fail"):
                return RecoveryAction("reuse_gate", (*self.references, *receipt["evidence_ids"]),
                                      operation, receipt, snapshot)
        references = (*self.references, output)
        dispatched = any(event["details"]["operation_id"] == operation.operation_id
                         for event in self.store.history(self.run_id, kind="gate_dispatch"))
        if request.get("tracks_dispatch") and not dispatched and receipt is None:
            return RecoveryAction("gate", references, operation, snapshot=snapshot)
        if request["input_kind"] == "spec_import":
            raise StateConflict("Chưa xác minh được kết quả gate đặc tả đã nhập")
        proofs = [proof for proof in self.receipts if proof.get("kind") == "gate"
                  and "state" in proof and self._matches_gate(stored, proof)]
        if len(proofs) == 1 and snapshot is not None:
            proof = proofs[0]
            if proof["state"] in ("not_started", "stopped_safe") and proof.get("rerun_safe") is True:
                self.ledger.verify_evidence(proof["evidence_ids"])
                return RecoveryAction("rerun_gate", (*references, *proof["evidence_ids"]),
                                      operation, snapshot=snapshot)
        raise StateConflict("Chưa xác minh gate trước đã dừng và có thể kiểm tra lại an toàn")

    @staticmethod
    def _matches_gate(stored: dict, receipt: dict) -> bool:
        return (all(receipt.get(field) == stored[field] for field in (
                    "run_id", "step_id", "attempt_id", "operation_id", "gate_execution_id"))
                and all(receipt.get(field) == stored["request"][field] for field in (
                    "gate_id", "gate_version", "input_kind", "snapshot_sha256", "output_evidence_id")))

    def _verify_gate(self, stored: dict, receipt: dict) -> None:
        required_text(receipt.get("receipt_id"), "gate.receipt_id")
        integer(receipt.get("sequence"), "gate.sequence")
        if (not self._matches_gate(stored, receipt)
                or receipt["conclusion"] not in ("pass", "fail", "unverified")
                or (receipt["conclusion"] != "unverified" and receipt.get("stopped") is not True)
                or receipt.get("output_status") != stored["request"]["output_status"]
                or receipt["output_evidence_id"] not in receipt["evidence_ids"]
                or receipt["log_evidence_id"] not in receipt["evidence_ids"]):
            raise StateConflict("Biên nhận gate khôi phục không khớp ý định hoặc thiếu bằng chứng")
        self.ledger.verify_evidence(receipt["evidence_ids"])

    def _durable_gate(self, stored: dict) -> dict | None:
        matches = [event["details"]["result_evidence_id"] for event in self.store.history(
            self.run_id, kind="gate_result_saved") if event["details"]["operation_id"] == stored["operation_id"]]
        if len(matches) > 1:
            raise StateConflict("Có nhiều kết quả bền vững cho cùng mã thực thi gate")
        if matches:
            self.ledger.verify_evidence(matches)
            return json.loads(self.store.read_evidence(self.run_id, matches[0])["content"])
        receipts = [receipt for receipt in self.receipts if receipt.get("kind") == "gate"
                    and "conclusion" in receipt and self._matches_gate(stored, receipt)]
        if len(receipts) > 1:
            raise StateConflict("Bộ giám sát trả nhiều kết quả cho cùng mã thực thi gate")
        return receipts[0] if receipts else None

    def replace_gate(self, action: RecoveryAction) -> Operation:
        old = self.store.read_operation(action.operation.operation_id)
        operation = replace(action.operation, operation_id=uuid4().hex)
        execution_id = uuid4().hex
        request = {**old["request"], "tracks_dispatch": True}
        with self.store._transaction() as conn:
            self.store._require_running(conn, self.run_id)
            current = self.store._current(conn, self.run_id)
            checkpoint = self.store._checkpoint(current)
            if checkpoint.state != "gate_pending" or checkpoint.attempt_id != operation.attempt_id:
                raise StateConflict("Checkpoint đã đổi trước khi giữ chỗ chạy lại gate")
            changed = conn.execute("UPDATE operations SET is_open=0 WHERE operation_id=? AND is_open=1",
                                   (old["operation_id"],))
            if changed.rowcount != 1:
                raise StateConflict("Gate cũ đã đóng trước khi giữ chỗ chạy lại")
            self.store._reserve(conn, operation, "gate", request, execution_id)
            self.store._advance(conn, self.run_id, current["sequence"], checkpoint, "gate_intent",
                                {**asdict(operation), "gate_execution_id": execution_id,
                                 "input_kind": request["input_kind"], "replaces": old["operation_id"]},
                                action.references)
        return operation

    def reopen(self, request: dict, evidence: bytes, refs: tuple[str, ...], state: str,
               action: RecoveryAction) -> None:
        document = json.loads(evidence.decode("utf-8"), object_pairs_hook=_unique_object)
        expected = {"schema_version": 1, "run_id": self.run_id, "handoff_id": request["target_id"]}
        if (not isinstance(document, dict) or document.keys() != {*expected, "evidence_ids"}
                or type(document["schema_version"]) is not int
                or any(document[key] != value for key, value in expected.items())):
            raise ReviewError("Tài liệu bổ sung không khớp lượt và bàn giao")
        supplemental = document["evidence_ids"]
        self.ledger.verify_evidence(supplemental)
        if not set(supplemental) <= set(action.references):
            raise ReviewError("Bằng chứng bổ sung chưa được nguồn tin cậy đối chiếu cho hành động tiếp theo")
        with self.store._transaction() as conn:
            current = self.store._current(conn, self.run_id)
            checkpoint = self.store._checkpoint(current)
            ReviewInbox(self.store).consume_resume(conn, request)
            self.store._advance(conn, self.run_id, current["sequence"], replace(checkpoint, state=state),
                                "handoff_resumed", {"handoff_id": request["target_id"],
                                                    "request_id": request["request_id"],
                                                    "action": action.name}, (*refs, *action.references))
