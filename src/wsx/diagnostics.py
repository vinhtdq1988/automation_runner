"""Đối chiếu nguyên văn đoạn lỗi với bằng chứng gate đã lưu."""

from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path

from wsx.config import canonical_json
from wsx.state import StateStore


@dataclass(frozen=True, slots=True)
class ErrorSegment:
    run_id: str
    step_id: str
    attempt_id: str
    gate_id: str
    gate_version: str
    gate_execution_id: str
    log_evidence_id: str
    start: int
    end: int
    sha256: str

    def read(self, store: StateStore) -> bytes:
        evidence = store.read_evidence(self.run_id, self.log_evidence_id)
        log = evidence["content"] if evidence["path"] is None else Path(evidence["path"]).read_bytes()
        if (sha256(log).hexdigest() != evidence["sha256"]
                or type(self.start) is not int or type(self.end) is not int
                or not 0 <= self.start < self.end <= len(log)):
            raise ValueError("Nhật ký gốc hoặc khoảng byte lỗi chưa được xác minh")
        segment = log[self.start:self.end]
        if self.sha256 and sha256(segment).hexdigest() != self.sha256:
            raise ValueError("Hash đoạn lỗi đã lưu không khớp")
        return segment


def compare_failure(store: StateStore, receipt: dict) -> tuple[dict, str, tuple[str, ...]]:
    operation = store.read_operation(receipt["operation_id"])
    if (operation["kind"] != "gate" or operation["is_open"]
            or not any(canonical_json(item) == canonical_json(receipt) for item in operation["receipts"])
            or receipt["conclusion"] != "fail"
            or receipt["input_kind"] != "attempt_output" or receipt["stopped"] is not True):
        raise ValueError("Thiếu kết luận gate trượt đã xác minh cho lần thử")
    bounds = receipt["error_range"]
    if not isinstance(bounds, (list, tuple)) or len(bounds) != 2:
        raise ValueError("Gate chưa xác định khoảng byte của lỗi")
    current = ErrorSegment(
        receipt["run_id"], receipt["step_id"], receipt["attempt_id"],
        receipt["gate_id"], receipt["gate_version"], receipt["gate_execution_id"],
        receipt["log_evidence_id"], *bounds, "",
    )
    content = current.read(store)
    current_record = {**asdict(current), "sha256": sha256(content).hexdigest()}
    comparisons = []
    evidence = [current.log_evidence_id]
    for event in store.history(current.run_id, kind="failure_comparison"):
        prior = ErrorSegment(**event["details"]["segment"])
        if ((prior.step_id, prior.gate_id) != (current.step_id, current.gate_id)
                or prior.attempt_id == current.attempt_id):
            continue
        matches = prior.read(store) == content
        comparisons.append({"segment": asdict(prior), "matches": matches})
        evidence.append(prior.log_evidence_id)
    repeated = any(item["matches"] for item in comparisons)
    details = {"segment": current_record, "comparisons": comparisons, "repeated": repeated}
    preview = content[:4096].decode("utf-8", errors="replace")
    diagnostic = (
        f"Gate {current.gate_id} trượt ở lần thử {current.attempt_id}. "
        f"Nhật ký {current.log_evidence_id}, byte [{current.start}, {current.end}).\n{preview}"
    )
    return details, diagnostic, tuple(evidence)
