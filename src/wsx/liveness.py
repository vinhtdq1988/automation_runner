"""Đánh giá tiến độ và xác minh biên nhận dừng phiên."""

from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Literal

from wsx.supervisor import Operation, SupervisorUnverified


@dataclass(frozen=True, slots=True)
class Progress:
    observed_at_ns: int
    sequence: int = -1

    def update(self, receipt: dict, now_ns: int) -> "Progress":
        sequence = receipt.get("progress_sequence")
        if sequence is not None and sequence > self.sequence:
            return Progress(now_ns, sequence)
        return self

    def assess(self, receipt: dict, now_ns: int, silence_seconds: int) -> tuple[
        Literal["collect", "wait", "stop", "handoff"], str
    ]:
        state = receipt["state"]
        if state in ("finished", "stopped_safe"):
            return "collect", "Phiên đã kết thúc hoặc dừng an toàn"
        if state != "running":
            return "handoff", f"Phiên có trạng thái {state}"
        if now_ns - self.observed_at_ns >= silence_seconds * 1_000_000_000:
            return "stop", "Phiên không có tiến độ trong thời hạn"
        return "wait", "Phiên còn trong thời hạn theo dõi tiến độ"


def verify_stop(operation: Operation, attempt: dict, receipt: dict,
                verify_evidence: Callable[[str], bytes]) -> None:
    job_id = receipt.get("job_id")
    if (any(receipt.get(key) != value for key, value in asdict(operation).items())
            or not job_id or (attempt["job_id"] is not None and job_id != attempt["job_id"])
            or (attempt["session_id"] is not None and receipt.get("session_id") != attempt["session_id"])
            or receipt.get("state") != "stopped_safe" or receipt.get("pending_effects") is not False):
        raise SupervisorUnverified("Chưa xác nhận đúng job, phiên và tác động còn chờ đã dừng")
    for field in ("process_evidence_id", "pending_effects_evidence_id"):
        reference = receipt.get(field)
        if not isinstance(reference, str) or not reference:
            raise SupervisorUnverified("Thiếu bằng chứng dừng tiến trình hoặc tác động còn chờ")
        verify_evidence(reference)
