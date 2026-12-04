"""Đối chiếu ý định gate và lưu biên nhận trong kho runner."""

from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from time import monotonic
from typing import Literal
from uuid import uuid4

from wsx.config import canonical_json
from wsx.snapshots import Snapshot, SnapshotError
from wsx.state import StateStore
from wsx.supervisor import Operation


@dataclass(frozen=True)
class GateResult:
    conclusion: Literal["pass", "fail", "unverified"]
    checks: tuple[str, ...]
    log: bytes = b""
    stopped: bool = True
    error_range: tuple[int, int] | None = None


@dataclass(frozen=True)
class GateInput:
    operation: Operation
    gate_execution_id: str
    gate_id: str
    gate_version: str
    input_kind: str
    snapshot: Snapshot | None
    output_status: Literal["collected", "missing", "unverified"]
    output_evidence_id: str
    task: dict
    approved: dict | None = None
    expected_outputs: tuple[str, ...] = ()
    context_files: dict[str, str] | None = None
    approved_snapshots: tuple[Snapshot, ...] = ()


Gate = Callable[[GateInput, float], GateResult]


class GateExecutor:
    def __init__(self, store: StateStore, gates: Mapping[tuple[str, str], Gate]):
        self.store = store
        self.gates = dict(gates)

    def execute(self, inputs: GateInput, timeout: float) -> dict:
        operation = inputs.operation
        run_id = operation.run_id
        intent = self.store.read_operation(operation.operation_id)
        request = intent["request"]
        snapshot_digest = inputs.snapshot.sha256 if inputs.snapshot else None
        expected = {"gate_id": inputs.gate_id, "gate_version": inputs.gate_version,
                    "input_kind": inputs.input_kind, "snapshot_sha256": snapshot_digest,
                    "output_status": inputs.output_status, "output_evidence_id": inputs.output_evidence_id,
                    "context_files": inputs.context_files}
        if (intent["kind"] != "gate" or not intent["is_open"]
                or intent["gate_execution_id"] != inputs.gate_execution_id
                or any(intent[field] != value for field, value in asdict(operation).items())
                or any(request.get(field) != value for field, value in expected.items())):
            raise SnapshotError("Đầu vào gate không khớp ý định đã lưu")
        self.store.read_evidence(run_id, inputs.output_evidence_id)
        gate = self.gates[(inputs.gate_id, inputs.gate_version)]
        deadline = monotonic() + timeout
        try:
            if timeout <= 0:
                raise TimeoutError
            if inputs.snapshot:
                snapshot = inputs.snapshot
                if (snapshot.run_id, snapshot.step_id, snapshot.attempt_id) != (
                        run_id, operation.step_id, operation.attempt_id):
                    raise SnapshotError("Snapshot gate sai lần thử")
                if snapshot.evidence_id != inputs.output_evidence_id:
                    raise SnapshotError("Snapshot gate sai bằng chứng")
                snapshot.verify()
            if inputs.output_status == "unverified":
                result = GateResult("unverified", ("Cần xác minh tình trạng đầu ra",))
            elif inputs.output_status == "missing":
                result = GateResult("fail", ("Thiếu đầu ra bắt buộc",))
            elif inputs.snapshot is None:
                raise SnapshotError("Thiếu snapshot đầu vào gate")
            else:
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise TimeoutError
                result = gate(inputs, remaining)
                inputs.snapshot.verify()
                if monotonic() > deadline:
                    raise TimeoutError
        except TimeoutError:
            result = GateResult("unverified", ("Hết thời hạn theo dõi gate",), stopped=False)
        except (SnapshotError, OSError) as exc:
            result = GateResult("unverified", (str(exc),))
        if result.conclusion not in ("pass", "fail", "unverified") or (
                result.conclusion != "unverified" and not result.stopped):
            result = GateResult("unverified", ("Thiếu xác nhận gate đã dừng",), stopped=False)
        log = result.log or "\n".join(result.checks).encode("utf-8")
        error_range = result.error_range
        if error_range is not None and not 0 <= error_range[0] < error_range[1] <= len(log):
            result = GateResult("unverified", ("Khoảng byte lỗi không hợp lệ",))
            error_range = None
        if error_range is None and result.conclusion == "fail" and log:
            error_range = (0, len(log))
        log_id = self.store.register_evidence(run_id, log)
        receipt = {**asdict(operation), **expected, "gate_execution_id": inputs.gate_execution_id,
                   "receipt_id": uuid4().hex, "sequence": 1, "conclusion": result.conclusion,
                   "checks": result.checks, "stopped": result.stopped, "log_evidence_id": log_id,
                   "error_range": error_range}
        receipt_id = self.store.register_evidence(run_id, canonical_json(receipt).encode("utf-8"))
        receipt["evidence_ids"] = [inputs.output_evidence_id, log_id, receipt_id]
        return receipt
