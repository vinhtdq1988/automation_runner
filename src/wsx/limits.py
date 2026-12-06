"""Sổ thời gian điều phối và chi phí đã xác minh của một lượt."""

from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from hashlib import sha256
import math
from pathlib import Path
from time import monotonic_ns
from typing import Literal
from uuid import uuid4

from wsx.config import Limits, integer, required_text
from wsx.state import Checkpoint, StateConflict, StateStore
from wsx.supervisor import Operation


class BudgetStop(RuntimeError):
    """Giới hạn đã chạm hoặc chưa đủ căn cứ để dùng ngân sách."""


@dataclass(frozen=True, slots=True)
class ActiveSegment:
    segment_id: str
    clock_source: str
    start_ns: int

    def __post_init__(self) -> None:
        required_text(self.segment_id, "segment_id")
        required_text(self.clock_source, "clock_source")
        integer(self.start_ns, "start_ns")


@dataclass(frozen=True, slots=True)
class CostCapability:
    mode: Literal["metered", "bounded"]
    currency: str
    source: str
    evidence_ids: tuple[str, ...]
    controls_in_flight: bool = False
    ceiling_microunits: int | None = None
    operation_id: str | None = None

    def __post_init__(self) -> None:
        required_text(self.source, "cost.source")
        required_text(self.currency, "cost.currency")
        if not self.evidence_ids:
            raise BudgetStop("Thiếu bằng chứng năng lực chi phí")
        if self.mode == "metered":
            if self.controls_in_flight is not True or self.ceiling_microunits is not None:
                raise BudgetStop("Chưa xác minh khả năng giới hạn hoặc dừng chi phí đang xử lý")
        elif self.mode == "bounded":
            integer(self.ceiling_microunits, "ceiling_microunits")
            required_text(self.operation_id, "operation_id của cam kết trần")
        else:
            raise BudgetStop("Chưa có năng lực chi phí đã xác minh")


@dataclass(frozen=True, slots=True)
class CostReceipt:
    receipt_id: str
    operation_id: str
    attempt_id: str
    source: str
    currency: str
    sequence: int
    total_microunits: int
    final: bool
    evidence_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        for field in ("receipt_id", "operation_id", "attempt_id", "source", "currency"):
            required_text(getattr(self, field), field)
        integer(self.sequence, "cost.sequence")
        integer(self.total_microunits, "cost.total_microunits")
        if type(self.final) is not bool or not self.evidence_ids:
            raise BudgetStop("Thiếu trạng thái hoặc chứng cứ của biên nhận chi phí")


class UsageLedger:
    def __init__(self, store: StateStore, run_id: str, *, clock: Callable[[], int] = monotonic_ns,
                 clock_source: str | None = None):
        self.store = store
        self.run_id = run_id
        self.clock = clock
        self.clock_source = clock_source or f"monotonic:{uuid4().hex}"

    def _state(self) -> tuple[int, Checkpoint, Limits]:
        view = self.store.read_run(self.run_id)
        checkpoint = view["checkpoint"]
        checkpoint["decision_ids"] = tuple(checkpoint["decision_ids"])
        return view["sequence"], Checkpoint(**checkpoint), Limits(**view["task"]["limits"])

    def _entries(self, kind: str, through: int) -> list[dict]:
        return [event for event in self.store.history(self.run_id, kind=kind)
                if event["sequence"] <= through]

    def begin_active(self) -> ActiveSegment:
        return ActiveSegment(uuid4().hex, self.clock_source, self.clock())

    def pending_active(self) -> dict | None:
        entries = self.store.history(self.run_id, kind="active_usage")
        if entries and not entries[-1]["details"]["final"]:
            return entries[-1]["details"]
        return None

    def close_for_pause(self, segment: ActiveSegment | None) -> tuple[dict, str | None]:
        if segment is not None:
            self.record_active(segment, final=True)
        if self.pending_active() is not None:
            raise BudgetStop("Chưa xác minh mốc đóng của khoảng hoạt động")
        _, checkpoint, limits = self._state()
        entries = self.store.history(self.run_id, kind="active_usage")
        usage = {"retries_used": checkpoint.retries, "active_seconds_used": checkpoint.active_ns / 1e9,
                 "cost_microunits_used": checkpoint.cost_microunits, "currency": limits.currency}
        return usage, entries[-1]["recorded_at"] if entries else None

    def verify_evidence(self, references: list[str] | tuple[str, ...]) -> None:
        if (not isinstance(references, (list, tuple)) or not references
                or any(not isinstance(reference, str) for reference in references)
                or len(set(references)) != len(references)):
            raise BudgetStop("Thiếu danh sách bằng chứng mức sử dụng hợp lệ")
        for reference in references:
            item = self.store.read_evidence(self.run_id, reference)
            content = item["content"] if item["path"] is None else Path(item["path"]).read_bytes()
            if sha256(content).hexdigest() != item["sha256"]:
                raise BudgetStop("Hash bằng chứng mức sử dụng không khớp")

    def reconcile_active(self, receipt: dict) -> None:
        """Đóng khoảng cũ bằng mốc có chứng cứ, không dùng đồng hồ của tiến trình mới."""
        sequence, checkpoint, _ = self._state()
        entries = self._entries("active_usage", sequence)
        segment = next((entry["details"] for entry in reversed(entries)
                        if entry["details"]["segment_id"] == receipt.get("segment_id")), None)
        receipt_id = required_text(receipt.get("receipt_id"), "active.receipt_id")
        if (receipt.get("run_id") != self.run_id or receipt.get("final") is not True
                or segment is None or any(receipt.get(field) != segment[field]
                                         for field in ("clock_source", "start_ns"))):
            raise BudgetStop("Biên nhận ranh giới không khớp khoảng hoạt động đã lưu")
        integer(receipt.get("start_ns"), "active.start_ns")
        end_ns = integer(receipt.get("end_ns"), "active.end_ns", segment["end_ns"])
        references = receipt.get("evidence_ids")
        self.verify_evidence(references)
        if segment["final"]:
            if end_ns != segment["end_ns"] or segment.get("recovery_receipt_id", receipt_id) != receipt_id:
                raise BudgetStop("Biên nhận thay đổi ranh giới hoạt động đã đóng")
            return
        if segment != entries[-1]["details"] or any(
            entry["details"].get("recovery_receipt_id") == receipt_id for entry in entries
        ):
            raise BudgetStop("Biên nhận hoạt động bị trùng hoặc sai khoảng đang mở")
        elapsed = end_ns - segment["end_ns"]
        self.store.record(self.run_id, sequence, replace(checkpoint, active_ns=checkpoint.active_ns + elapsed),
                          "active_usage", details={**segment, "end_ns": end_ns, "added_ns": elapsed,
                                                   "final": True, "recovery_receipt_id": receipt_id},
                          evidence_ids=tuple(references))

    def reconcile_cost(self, operation: Operation, data: dict, *, final: bool) -> int:
        receipt = CostReceipt(**{**data, "evidence_ids": tuple(data["evidence_ids"])})
        if (operation.run_id != self.run_id or receipt.operation_id != operation.operation_id
                or receipt.attempt_id != operation.attempt_id or receipt.final is not final):
            raise BudgetStop("Biên nhận chi phí khôi phục sai lần thử hoặc trạng thái kết thúc")
        self.verify_evidence(data["evidence_ids"])
        return self.record_cost(receipt)

    def record_active(self, segment: ActiveSegment, *, end_ns: int | None = None,
                      final: bool = False, evidence_ids: tuple[str, ...] = ()) -> int:
        if type(final) is not bool:
            raise ValueError("Trạng thái kết thúc khoảng hoạt động phải là boolean")
        if segment.clock_source != self.clock_source:
            raise BudgetStop("Chưa đối chiếu được nguồn đồng hồ của khoảng hoạt động")
        now = self.clock()
        end_ns = now if end_ns is None else integer(end_ns, "end_ns", segment.start_ns)
        if end_ns > now or end_ns < segment.start_ns:
            raise BudgetStop("Mốc khoảng hoạt động nằm ngoài đồng hồ đã xác minh")
        sequence, checkpoint, _ = self._state()
        entries = self._entries("active_usage", sequence)
        last = entries[-1]["details"] if entries else None
        segment_data = asdict(segment)
        if last and last["segment_id"] == segment.segment_id:
            if any(last[field] != value for field, value in segment_data.items()):
                raise StateConflict("Cùng segment_id có ranh giới hoạt động khác nhau")
            if end_ns == last["end_ns"] and (last["final"] or not final):
                return sequence
            if last["final"] or end_ns < last["end_ns"]:
                raise StateConflict("Khoảng hoạt động đã đóng hoặc lùi mốc")
            previous_end = last["end_ns"]
        else:
            if any(item["details"]["segment_id"] == segment.segment_id for item in entries):
                raise StateConflict("Không thể dùng lại khoảng hoạt động cũ")
            if last and last["clock_source"] == segment.clock_source and segment.start_ns < last["end_ns"]:
                raise StateConflict("Hai khoảng hoạt động trên cùng đồng hồ chồng lấn")
            if last and not last["final"]:
                raise BudgetStop("Khoảng hoạt động trước chưa có mốc kết thúc đã xác minh")
            previous_end = segment.start_ns
        elapsed = end_ns - previous_end
        return self.store.record(
            self.run_id, sequence, replace(checkpoint, active_ns=checkpoint.active_ns + elapsed),
            "active_usage", details={**segment_data, "end_ns": end_ns, "added_ns": elapsed,
                                     "final": final}, evidence_ids=evidence_ids,
        )

    def deadline_seconds(self, call_timeout: float, *, segment: ActiveSegment | None = None) -> float:
        """Tính thời hạn cho phiên, gate, duyệt hoặc lời gọi theo dõi còn lại."""
        if type(call_timeout) not in (int, float) or not math.isfinite(call_timeout) or call_timeout <= 0:
            raise ValueError("Thời hạn lời gọi phải dương và hữu hạn")
        sequence, checkpoint, limits = self._state()
        self._check_cost(checkpoint, limits)
        active_ns = checkpoint.active_ns
        if segment is not None:
            if segment.clock_source != self.clock_source:
                raise BudgetStop("Chưa xác minh được đồng hồ tính thời hạn")
            entries = self._entries("active_usage", sequence)
            last = entries[-1]["details"] if entries else None
            if last and last["segment_id"] == segment.segment_id:
                if last["start_ns"] != segment.start_ns or last["clock_source"] != segment.clock_source:
                    raise StateConflict("Cùng segment_id có ranh giới hoạt động khác nhau")
                start = last["end_ns"]
                closed = last["final"]
            else:
                if last and (not last["final"] or any(
                    item["details"]["segment_id"] == segment.segment_id for item in entries
                ) or (last["clock_source"] == segment.clock_source and segment.start_ns < last["end_ns"])):
                    raise BudgetStop("Khoảng hoạt động không khớp lịch sử đã lưu")
                start, closed = segment.start_ns, False
            now = self.clock()
            if now < start:
                raise BudgetStop("Đồng hồ hoạt động lùi mốc")
            if not closed:
                active_ns += now - start
        return min(call_timeout, self._remaining_time(active_ns, limits))

    def admit_session(self, operation: Operation, capability: CostCapability | None, *,
                      segment: ActiveSegment | None = None) -> int:
        """Kiểm tra trước khi mở phiên và giữ phần trần trong cùng checkpoint."""
        return self._session_budget(operation, capability, segment=segment, reserve=True)

    def check_resume_admission(self, operation: Operation, capability: CostCapability | None) -> None:
        self._session_budget(operation, capability, segment=None, reserve=False)

    def _session_budget(self, operation: Operation, capability: CostCapability | None, *,
                        segment: ActiveSegment | None, reserve: bool) -> int:
        if capability is None:
            raise BudgetStop("Không có năng lực chi phí đã xác minh trước khi mở phiên")
        if segment is not None:
            self.record_active(segment)
        sequence, checkpoint, limits = self._state()
        stored = self.store.read_operation(operation.operation_id)
        if (operation.run_id != self.run_id or stored["run_id"] != self.run_id
                or stored["attempt_id"] != operation.attempt_id or stored["step_id"] != operation.step_id
                or stored["kind"] != "session" or not stored["is_open"]
                or checkpoint.state != ("launch_pending" if reserve else "handed_off")
                or checkpoint.attempt_id != operation.attempt_id):
            raise StateConflict("Giữ chỗ chi phí không khớp ý định mở phiên đang chờ")
        self._remaining_time(checkpoint.active_ns, limits)
        self._check_cost(checkpoint, limits)
        if stored["ordinal"] > 1 and checkpoint.retries >= limits.max_retries:
            raise BudgetStop("Đã hết số phiên thử lại")
        if capability.currency != limits.currency:
            raise BudgetStop("Loại tiền của nguồn chi phí không khớp giới hạn")
        if capability.operation_id is not None and capability.operation_id != operation.operation_id:
            raise BudgetStop("Cam kết chi phí thuộc thao tác khác")
        details = {**asdict(capability), "evidence_ids": list(capability.evidence_ids),
                   "attempt_id": operation.attempt_id, "operation_id": operation.operation_id}
        admissions = self._entries("cost_admission", sequence)
        admission = next((item["details"] for item in admissions
                          if item["details"]["attempt_id"] == operation.attempt_id), None)
        if admission is not None:
            if admission != details:
                raise StateConflict("Lần thử đã có cam kết chi phí khác")
            return sequence
        remaining = limits.max_cost_microunits - checkpoint.cost_microunits - checkpoint.reserved_microunits
        ceiling = capability.ceiling_microunits or 0
        if remaining <= 0 or ceiling > remaining:
            raise BudgetStop("Không đủ ngân sách chi phí cho phiên")
        if not reserve:
            return sequence
        return self.store.record(
            self.run_id, sequence, replace(checkpoint, reserved_microunits=checkpoint.reserved_microunits + ceiling),
            "cost_admission", details=details, evidence_ids=capability.evidence_ids,
        )

    def record_cost(self, receipt: CostReceipt) -> int:
        """Cộng chênh lệch tổng theo lần thử và trả phần giữ chỗ khi có tổng cuối."""
        sequence, checkpoint, limits = self._state()
        admissions = self._entries("cost_admission", sequence)
        admission = next((entry["details"] for entry in admissions
                          if entry["details"]["attempt_id"] == receipt.attempt_id), None)
        if (admission is None or receipt.currency != limits.currency
                or receipt.source != admission["source"] or receipt.operation_id != admission["operation_id"]):
            raise BudgetStop("Biên nhận chi phí không khớp nguồn hoặc lần thử đã cấp ngân sách")
        entries = self._entries("cost_usage", sequence)
        details = {**asdict(receipt), "evidence_ids": list(receipt.evidence_ids)}
        for entry in entries:
            previous = entry["details"]
            if (previous["source"], previous["receipt_id"]) == (receipt.source, receipt.receipt_id):
                if previous != details:
                    raise StateConflict("Cùng mã biên nhận chi phí có nội dung khác nhau")
                return entry["sequence"]
        last = next((entry["details"] for entry in reversed(entries)
                     if entry["details"]["attempt_id"] == receipt.attempt_id), None)
        previous_total = 0 if last is None else last["total_microunits"]
        if last and (last["final"] or receipt.sequence <= last["sequence"]
                     or receipt.total_microunits < previous_total):
            raise BudgetStop("Biên nhận chi phí lùi mốc, giảm tổng hoặc đến sau tổng cuối")
        ceiling = admission["ceiling_microunits"] or 0
        previous_hold = max(0, ceiling - previous_total)
        hold = 0 if receipt.final else max(0, ceiling - receipt.total_microunits)
        updated = replace(checkpoint, cost_microunits=checkpoint.cost_microunits
                          + receipt.total_microunits - previous_total,
                          reserved_microunits=checkpoint.reserved_microunits - previous_hold + hold)
        return self.store.record(self.run_id, sequence, updated, "cost_usage",
                                 details=details, evidence_ids=receipt.evidence_ids)

    @staticmethod
    def _check_cost(checkpoint: Checkpoint, limits: Limits) -> None:
        if checkpoint.cost_microunits >= limits.max_cost_microunits:
            raise BudgetStop("Đã chạm giới hạn chi phí")

    @staticmethod
    def _remaining_time(active_ns: int, limits: Limits) -> float:
        remaining_ns = limits.max_active_seconds * 1_000_000_000 - active_ns
        if remaining_ns <= 0:
            raise BudgetStop("Đã chạm giới hạn thời gian hoạt động")
        return remaining_ns / 1_000_000_000
