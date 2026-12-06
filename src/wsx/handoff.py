"""Bàn giao có căn cứ và truy được về lịch sử của lượt."""

from dataclasses import asdict, dataclass, replace
from enum import StrEnum
from uuid import uuid4

from wsx.config import canonical_json, required_text
from wsx.state import Checkpoint, StateConflict, StateStore
from wsx.supervisor import Operation


class HandoffReason(StrEnum):
    MISSING_EVIDENCE = "missing_evidence"
    TIME_LIMIT = "time_limit"
    COST_LIMIT = "cost_limit"
    RETRY_LIMIT = "retry_limit"
    REPEATED_FAILURE = "repeated_failure"
    UNSAFE_TO_RETRY = "unsafe_to_retry"
    DESTINATION_CONFLICT = "destination_conflict"


@dataclass(frozen=True, slots=True)
class VerifiedResult:
    step_id: str
    attempt_id: str
    summary: str
    evidence_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        for field in ("step_id", "attempt_id", "summary"):
            required_text(getattr(self, field), field)
        if not self.evidence_ids:
            raise ValueError("Kết quả đã xác minh phải dẫn đến bằng chứng gốc")


def record_stop_evidence(store: StateStore, operation: Operation, *, response: dict | None = None,
                         raw_response: bytes | None = None, error: str | None = None,
                         late: bool = False) -> str:
    """Giữ phản hồi dừng gốc kể cả khi nó chưa đủ căn cứ hoặc đến sau giới hạn."""
    run_id = operation.run_id
    raw_id = store.register_evidence(run_id, raw_response) if raw_response is not None else None
    details = {**asdict(operation), "response": response, "raw_evidence_id": raw_id,
               "error": error, "late": late}
    reference = store.register_evidence(run_id, canonical_json(details).encode("utf-8"))
    view = store.read_run(run_id)
    checkpoint = Checkpoint(**{**view["checkpoint"], "decision_ids": tuple(view["checkpoint"]["decision_ids"])})
    store.record(run_id, view["sequence"], checkpoint, "stop_evidence",
                 details={**asdict(operation), "late": late, "evidence_id": reference},
                 evidence_ids=(reference, raw_id) if raw_id else (reference,))
    return reference


def write_handoff(
    store: StateStore,
    run_id: str,
    expected_sequence: int,
    *,
    reason: HandoffReason,
    explanation: str,
    open_items: tuple[str, ...],
    rerun_risks: tuple[str, ...],
    verified_results: tuple[VerifiedResult, ...] = (),
    evidence_ids: tuple[str, ...] = (),
    supplemental_requirements: tuple[str, ...] = (),
    path: str | None = None,
) -> dict:
    explanation = required_text(explanation, "lý do bàn giao")
    reason = HandoffReason(reason)
    for item in (*open_items, *rerun_risks, *supplemental_requirements):
        required_text(item, "mục bàn giao")
    can_submit_evidence = reason is HandoffReason.MISSING_EVIDENCE or (
        reason in (HandoffReason.TIME_LIMIT, HandoffReason.COST_LIMIT) and bool(supplemental_requirements)
    )
    if can_submit_evidence and not supplemental_requirements:
        raise ValueError("Bàn giao do thiếu bằng chứng phải chỉ rõ nội dung cần bổ sung")
    view = store.read_run(run_id)
    if view["sequence"] != expected_sequence:
        raise StateConflict(f"Checkpoint của {run_id} đã thay đổi")
    values = view["checkpoint"]
    checkpoint = Checkpoint(**{**values, "decision_ids": tuple(values["decision_ids"])})
    if checkpoint.state in {"completed", "rejected", "handed_off"}:
        raise StateConflict(f"Không thể bàn giao từ trạng thái {checkpoint.state}")
    attempt = store.read_attempt(run_id, checkpoint.attempt_id) if checkpoint.attempt_id else {}
    references = list((*view["evidence_ids"], *evidence_ids))
    for event in store.history(run_id, kind="stop_evidence"):
        if event["details"]["attempt_id"] == checkpoint.attempt_id:
            references.extend(event["evidence_ids"])
    for result in verified_results:
        result_attempt = store.read_attempt(run_id, result.attempt_id)
        if result_attempt["step_id"] != result.step_id:
            raise StateConflict("Kết quả bàn giao không khớp bước và lần thử")
        references.extend(result.evidence_ids)
    handoff_id = uuid4().hex
    owner = view["task"]["owner"]
    details = {
        "handoff_id": handoff_id,
        "run_id": run_id,
        "step_id": checkpoint.step_id,
        "attempt_id": checkpoint.attempt_id,
        "job_id": attempt.get("job_id"),
        "session_id": attempt.get("session_id"),
        "last_job_state": attempt.get("observed_state"),
        "last_verified_job_state": attempt.get("state"),
        "last_state": checkpoint.state,
        "previous_sequence": expected_sequence,
        "reason": reason.value,
        "explanation": explanation,
        "usage": {
            "retries": checkpoint.retries,
            "active_ns": checkpoint.active_ns,
            "cost_microunits": checkpoint.cost_microunits,
            "reserved_microunits": checkpoint.reserved_microunits,
            "currency": view["task"]["limits"]["currency"],
        },
        "verified_results": [{**asdict(result), "evidence_ids": list(result.evidence_ids)}
                             for result in verified_results],
        "open_items": list(open_items),
        "rerun_risks": list(rerun_risks),
        "recipient": owner,
        "supplemental_requirements": list(supplemental_requirements),
        "resume_request": (
            {"action": "resume-evidence", "target_id": handoff_id, "owner_id": owner}
            if can_submit_evidence else None
        ),
    }
    if path is not None:
        details["path"] = path
    sequence = store.record(run_id, expected_sequence, replace(checkpoint, state="handed_off"),
                            "handoff", details=details, evidence_ids=tuple(references))
    return {**details, "sequence": sequence, "evidence_ids": sorted(set(references))}


def read_handoff(store: StateStore, run_id: str, handoff_id: str | None = None) -> dict | None:
    """Trả bàn giao theo mã hoặc bản gần nhất của lượt, kể cả sau khi tiếp tục."""
    for event in reversed(store.history(run_id, kind="handoff")):
        details = event["details"]
        if handoff_id is None or details["handoff_id"] == handoff_id:
            late = {
                reference for stop in store.history(run_id, kind="stop_evidence")
                if stop["sequence"] > event["sequence"]
                and stop["details"]["attempt_id"] == details["attempt_id"]
                for reference in stop["evidence_ids"]
            }
            return {**details, "sequence": event["sequence"],
                    "evidence_ids": sorted(set(event["evidence_ids"]) | late)}
    return None
