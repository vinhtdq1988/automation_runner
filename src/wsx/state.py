"""Kho checkpoint và lịch sử lượt trên SQLite cục bộ."""

from collections.abc import Collection, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from hashlib import file_digest, sha256
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

from wsx.adapters.base import ResolvedWorkflow
from wsx.config import TaskConfig, canonical_json, integer, required_text
from wsx.supervisor import Operation


class StateConflict(RuntimeError):
    """Trạng thái lưu đã thay đổi hoặc tham chiếu chưa có căn cứ."""


class RetryLimit(StateConflict):
    """Không còn lượt để giữ chỗ mở phiên thử lại."""


@dataclass(frozen=True, slots=True)
class Checkpoint:
    state: str = "ready"
    step_id: str | None = None
    attempt_id: str | None = None
    retries: int = 0
    active_ns: int = 0
    cost_microunits: int = 0
    reserved_microunits: int = 0
    decision_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.state not in {
            "ready", "launch_pending", "running", "gate_pending", "awaiting_review",
            "completed", "rejected", "handed_off",
        }:
            raise ValueError(f"Trạng thái checkpoint không hợp lệ: {self.state}")
        if self.attempt_id is not None and self.step_id is None:
            raise ValueError("Checkpoint có lần thử phải chỉ định bước")
        for field in ("retries", "active_ns", "cost_microunits", "reserved_microunits"):
            integer(getattr(self, field), field)


_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    task TEXT NOT NULL,
    config_sha256 TEXT NOT NULL,
    adapter_version TEXT NOT NULL,
    sequence INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    sequence INTEGER NOT NULL,
    kind TEXT NOT NULL,
    checkpoint TEXT NOT NULL,
    details TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    PRIMARY KEY (run_id, sequence)
);
CREATE TABLE IF NOT EXISTS evidence (
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    evidence_id TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    path TEXT,
    content BLOB,
    CHECK ((path IS NULL) <> (content IS NULL)),
    PRIMARY KEY (run_id, evidence_id)
);
CREATE TABLE IF NOT EXISTS event_evidence (
    run_id TEXT NOT NULL,
    sequence INTEGER NOT NULL,
    evidence_id TEXT NOT NULL,
    PRIMARY KEY (run_id, sequence, evidence_id),
    FOREIGN KEY (run_id, sequence) REFERENCES events(run_id, sequence),
    FOREIGN KEY (run_id, evidence_id) REFERENCES evidence(run_id, evidence_id)
);
CREATE TABLE IF NOT EXISTS workflows (
    run_id TEXT PRIMARY KEY REFERENCES runs(run_id),
    declaration TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS attempts (
    attempt_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    step_id TEXT NOT NULL,
    ordinal INTEGER NOT NULL,
    state TEXT NOT NULL,
    job_id TEXT,
    session_id TEXT,
    progress_sequence INTEGER,
    UNIQUE (run_id, step_id, ordinal)
);
CREATE TABLE IF NOT EXISTS operations (
    operation_id TEXT PRIMARY KEY,
    attempt_id TEXT NOT NULL REFERENCES attempts(attempt_id),
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    kind TEXT NOT NULL CHECK (kind IN ('session', 'gate')),
    request TEXT NOT NULL,
    gate_execution_id TEXT UNIQUE,
    is_open INTEGER NOT NULL CHECK (is_open IN (0, 1))
);
CREATE UNIQUE INDEX IF NOT EXISTS one_open_operation ON operations(run_id) WHERE is_open=1;
CREATE TABLE IF NOT EXISTS retry_reservations (
    operation_id TEXT PRIMARY KEY REFERENCES operations(operation_id)
);
CREATE TABLE IF NOT EXISTS receipts (
    operation_id TEXT NOT NULL REFERENCES operations(operation_id),
    receipt_id TEXT NOT NULL,
    ordinal INTEGER NOT NULL,
    response TEXT NOT NULL,
    run_id TEXT NOT NULL,
    event_sequence INTEGER NOT NULL,
    PRIMARY KEY (operation_id, receipt_id),
    UNIQUE (operation_id, ordinal),
    FOREIGN KEY (run_id, event_sequence) REFERENCES events(run_id, sequence)
);
CREATE TABLE IF NOT EXISTS review_targets (
    run_id TEXT PRIMARY KEY REFERENCES runs(run_id),
    target TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS review_requests (
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    request_id TEXT NOT NULL,
    target_id TEXT NOT NULL,
    data BLOB NOT NULL,
    signature BLOB NOT NULL,
    evidence BLOB,
    result TEXT,
    PRIMARY KEY (run_id, request_id)
);
"""


class StateStore:
    def __init__(self, directory: Path):
        directory = Path(directory).resolve()
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / "state.sqlite3"
        with self._connect() as conn:
            mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
            if mode != "delete":
                mode = conn.execute("PRAGMA journal_mode=DELETE").fetchone()[0]
            if mode != "delete":
                raise StateConflict("Không thể bật SQLite rollback journal")
            if conn.execute("SELECT 1 FROM sqlite_master WHERE name='review_requests'").fetchone() is None:
                conn.executescript(f"BEGIN IMMEDIATE; {_SCHEMA} COMMIT;")

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=5, autocommit=True)
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA synchronous=EXTRA")
            yield conn
        finally:
            conn.close()

    @contextmanager
    def _transaction(self, *, write: bool = True) -> Iterator[sqlite3.Connection]:
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            try:
                yield conn
                conn.execute("COMMIT")
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise

    def create_run(
        self, task: TaskConfig, workflow: ResolvedWorkflow, *,
        allowed_invocations: Collection[tuple[str, ...]],
        gate_versions: Mapping[str, Collection[str]],
        run_id: str | None = None,
    ) -> str:
        run_id = uuid4().hex if run_id is None else required_text(run_id, "run_id")
        workflow.validate(task, allowed_invocations, gate_versions)
        for root in (task.repo, task.worktree):
            if self.path.is_relative_to(Path(root)):
                raise StateConflict("Kho trạng thái phải nằm ngoài repo và worktree")
        with self._transaction() as conn:
            if conn.execute("SELECT 1 FROM runs WHERE run_id=?", (run_id,)).fetchone():
                raise StateConflict(f"Lượt đã tồn tại: {run_id}")
            conn.execute("INSERT INTO runs VALUES (?, ?, ?, ?, 0)",
                         (run_id, canonical_json(task.to_dict()), task.digest, workflow.adapter_version))
            conn.execute("INSERT INTO workflows VALUES (?, ?)", (run_id, canonical_json(workflow.to_dict())))
            self._append(conn, run_id, 0, "run_created",
                         Checkpoint(step_id=workflow.steps[0].step_id), {}, ())
        return run_id

    def register_evidence(self, run_id: str, content: bytes) -> str:
        """Lưu bằng chứng nhỏ bền vững trước khi tham chiếu vào checkpoint."""
        digest = sha256(content).hexdigest()
        with self._transaction() as conn:
            conn.execute(
                "INSERT INTO evidence VALUES (?, ?, ?, NULL, ?) "
                "ON CONFLICT(run_id, evidence_id) DO NOTHING",
                (run_id, digest, digest, content),
            )
        return digest

    def register_evidence_file(self, run_id: str, path: Path, digest: str) -> str:
        """Đăng ký tệp bất biến đã ghi bền vững vào kho do runner kiểm soát."""
        path = Path(path).resolve(strict=True)
        task = self.read_run(run_id)["task"]
        if path.is_relative_to(Path(task["worktree"])) or path.is_relative_to(Path(task["repo"])):
            raise StateConflict("Bằng chứng phải nằm ngoài repo và worktree")
        with path.open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != digest:
                raise StateConflict("Hash tệp bằng chứng không khớp")
        evidence_id = uuid4().hex
        with self._transaction() as conn:
            conn.execute("INSERT INTO evidence VALUES (?, ?, ?, ?, NULL)",
                         (run_id, evidence_id, digest, str(path)))
        return evidence_id

    def read_evidence(self, run_id: str, evidence_id: str) -> dict:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM evidence WHERE run_id=? AND evidence_id=?",
                               (run_id, evidence_id)).fetchone()
        if row is None:
            raise KeyError(evidence_id)
        return dict(row)

    @staticmethod
    def _append(conn: sqlite3.Connection, run_id: str, sequence: int, kind: str,
                checkpoint: Checkpoint, details: dict, evidence_ids: tuple[str, ...]) -> None:
        conn.execute("INSERT INTO events VALUES (?, ?, ?, ?, ?, ?)",
                     (run_id, sequence, kind, canonical_json(asdict(checkpoint)),
                      canonical_json(details), datetime.now(UTC).isoformat()))
        for evidence_id in dict.fromkeys(evidence_ids):
            if conn.execute("SELECT 1 FROM evidence WHERE run_id=? AND evidence_id=?",
                            (run_id, evidence_id)).fetchone() is None:
                raise StateConflict(f"Bằng chứng chưa được lưu cho lượt: {evidence_id}")
            conn.execute("INSERT INTO event_evidence VALUES (?, ?, ?)", (run_id, sequence, evidence_id))

    @staticmethod
    def _current(conn: sqlite3.Connection, run_id: str) -> sqlite3.Row:
        row = conn.execute(
            "SELECT runs.*, events.checkpoint, events.recorded_at FROM runs JOIN events "
            "USING (run_id, sequence) WHERE run_id=?", (run_id,),
        ).fetchone()
        if row is None:
            raise KeyError(run_id)
        return row

    def _advance(self, conn: sqlite3.Connection, run_id: str, expected_sequence: int,
                 checkpoint: Checkpoint, kind: str, details: dict,
                 evidence_ids: tuple[str, ...]) -> int:
        current = self._current(conn, run_id)
        if current["sequence"] != expected_sequence:
            raise StateConflict(f"Checkpoint của {run_id} đã thay đổi")
        previous = json.loads(current["checkpoint"])
        if any(getattr(checkpoint, field) < previous[field]
               for field in ("retries", "active_ns", "cost_microunits")):
            raise StateConflict("Bộ đếm đã xác minh không được giảm")
        sequence = expected_sequence + 1
        self._append(conn, run_id, sequence, required_text(kind, "kind"),
                     checkpoint, details, evidence_ids)
        conn.execute("UPDATE runs SET sequence=? WHERE run_id=?", (sequence, run_id))
        return sequence

    def record(self, run_id: str, expected_sequence: int, checkpoint: Checkpoint, kind: str, *,
               details: dict | None = None, evidence_ids: tuple[str, ...] = ()) -> int:
        with self._transaction() as conn:
            return self._advance(conn, run_id, expected_sequence, checkpoint,
                                 kind, details or {}, evidence_ids)

    def read_workflow(self, run_id: str) -> dict:
        with self._connect() as conn:
            row = conn.execute("SELECT declaration FROM workflows WHERE run_id=?", (run_id,)).fetchone()
        if row is None:
            raise KeyError(run_id)
        return json.loads(row["declaration"])

    def reserve_session(self, run_id: str, expected_sequence: int, step_id: str,
                        request: dict, *, evidence_ids: tuple[str, ...] = ()) -> Operation:
        operation = Operation(run_id, step_id, uuid4().hex, uuid4().hex)
        with self._transaction() as conn:
            checkpoint, step = self._intent_context(conn, run_id, expected_sequence, step_id)
            if checkpoint.state != "ready" or step["role"] != "agent":
                raise StateConflict("Chỉ có thể chuẩn bị phiên cho bước agent đang sẵn sàng")
            ordinal = conn.execute(
                "SELECT COALESCE(MAX(ordinal), 0) + 1 FROM attempts WHERE run_id=? AND step_id=?",
                (run_id, step_id),
            ).fetchone()[0]
            retry = ordinal > 1
            if retry:
                limits = json.loads(self._current(conn, run_id)["task"])["limits"]
                held = conn.execute(
                    "SELECT COUNT(*) FROM retry_reservations JOIN operations USING(operation_id) WHERE run_id=?",
                    (run_id,),
                ).fetchone()[0]
                if checkpoint.retries + held >= limits["max_retries"]:
                    raise RetryLimit("Đã hết số phiên thử lại")
            conn.execute("INSERT INTO attempts VALUES (?, ?, ?, ?, 'launch_pending', NULL, NULL, NULL)",
                         (operation.attempt_id, run_id, step_id, ordinal))
            self._reserve(conn, operation, "session", request, None)
            if retry:
                conn.execute("INSERT INTO retry_reservations VALUES (?)", (operation.operation_id,))
            self._advance(conn, run_id, expected_sequence,
                          replace(checkpoint, state="launch_pending", attempt_id=operation.attempt_id),
                          "session_intent", {**asdict(operation), "retry_reserved": retry}, evidence_ids)
        return operation

    def reserve_gate(self, run_id: str, expected_sequence: int, attempt_id: str,
                     request: dict, *, input_kind: str = "attempt_output",
                     rerun: bool = False, evidence_ids: tuple[str, ...] = (),
                     revision_request: dict | None = None) -> tuple[Operation, str]:
        if input_kind not in ("attempt_output", "review_revision"):
            raise ValueError("Loại đầu vào gate không hợp lệ")
        with self._transaction() as conn:
            attempt = conn.execute("SELECT * FROM attempts WHERE run_id=? AND attempt_id=?",
                                   (run_id, attempt_id)).fetchone()
            if attempt is None or attempt["state"] not in ("finished", "stopped_safe"):
                raise StateConflict("Chưa xác minh lần thử đã kết thúc hoặc dừng an toàn")
            checkpoint, step = self._intent_context(conn, run_id, expected_sequence, attempt["step_id"],
                                                    review_revision=input_kind == "review_revision")
            if input_kind == "attempt_output" and (
                checkpoint.state != ("gate_pending" if rerun else "running") or checkpoint.attempt_id != attempt_id
            ):
                raise StateConflict("Gate đầu ra không khớp lần thử hiện tại")
            if rerun and not evidence_ids:
                raise StateConflict("Chạy lại gate cần căn cứ đã lưu")
            operation = Operation(run_id, step["step_id"], attempt_id, uuid4().hex)
            gate_execution_id = uuid4().hex
            request = {**request, "gate_id": step["gate_id"], "gate_version": step["gate_version"],
                       "input_kind": input_kind}
            if revision_request is not None:
                if input_kind != "review_revision" or revision_request["action"] != "revise":
                    raise StateConflict("Yêu cầu sửa đổi không khớp loại gate")
                self._consume_review(conn, run_id, revision_request, "applied", gate_execution_id)
                request["review_request_id"] = revision_request["request_id"]
            self._reserve(conn, operation, "gate", request, gate_execution_id)
            self._advance(conn, run_id, expected_sequence,
                          replace(checkpoint, state="gate_pending", attempt_id=attempt_id),
                          "gate_intent", {**asdict(operation), "gate_execution_id": gate_execution_id,
                                          "input_kind": input_kind}, evidence_ids)
        return operation, gate_execution_id

    def _current_review(self, conn: sqlite3.Connection, run_id: str) -> dict | None:
        checkpoint = self._checkpoint(self._current(conn, run_id))
        if checkpoint.state != "awaiting_review":
            return None
        row = conn.execute("SELECT target FROM review_targets WHERE run_id=?", (run_id,)).fetchone()
        return None if row is None else json.loads(row["target"])

    def current_review(self, run_id: str) -> dict | None:
        with self._transaction(write=False) as conn:
            return self._current_review(conn, run_id)

    def open_review(self, run_id: str, sequence: int, target: dict, evidence_ids: tuple[str, ...]) -> None:
        with self._transaction() as conn:
            checkpoint = self._checkpoint(self._current(conn, run_id))
            if checkpoint.state != "gate_pending" or self._current_review(conn, run_id):
                raise StateConflict("Checkpoint không cho phép mở điểm duyệt")
            conn.execute("INSERT INTO review_targets VALUES (?, ?)", (run_id, canonical_json(target)))
            checkpoint = replace(checkpoint, state="awaiting_review", step_id=target["step_id"])
            self._advance(conn, run_id, sequence, checkpoint, "review_opened", target, evidence_ids)

    def _consume_review(self, conn: sqlite3.Connection, run_id: str, request: dict,
                        status: str, gate_execution_id: str | None = None) -> dict:
        target = self._current_review(conn, run_id)
        if (target is None or request["target_id"] != target["target_id"]
                or request["version_digest"] != target["version_digest"]
                or request["action"] not in target["actions"]):
            raise StateConflict("Yêu cầu không khớp đích duyệt hiện tại")
        request_id = request["request_id"]
        result = {"request_id": request_id, "status": status}
        if gate_execution_id is not None:
            result["gate_execution_id"] = gate_execution_id
        updated = conn.execute(
            "UPDATE review_requests SET result=? WHERE run_id=? AND request_id=? "
            "AND target_id=? AND result IS NULL",
            (canonical_json(result), run_id, request_id, target["target_id"]),
        )
        if updated.rowcount != 1:
            raise StateConflict("Yêu cầu duyệt đã áp dụng hoặc chưa được nộp")
        if status == "applied":
            conn.execute("DELETE FROM review_targets WHERE run_id=?", (run_id,))
        return target

    def apply_review(self, run_id: str, sequence: int, request: dict, *,
                     next_step_id: str | None, evidence_ids: tuple[str, ...]) -> None:
        with self._transaction() as conn:
            checkpoint = self._checkpoint(self._current(conn, run_id))
            target = self._consume_review(conn, run_id, request, "applied")
            if request["action"] == "approve":
                checkpoint = replace(checkpoint, state="ready", step_id=next_step_id, attempt_id=None)
            elif request["action"] == "reject":
                checkpoint = replace(checkpoint, state="rejected")
            else:
                raise StateConflict("Quyết định sửa đổi phải lưu cùng ý định gate")
            checkpoint = replace(checkpoint, decision_ids=(*checkpoint.decision_ids, request["request_id"]))
            self._advance(conn, run_id, sequence, checkpoint, "review_decision",
                          {**target, **request}, evidence_ids)

    def invalidate_review_request(self, run_id: str, sequence: int, request: dict,
                                  reason: str, evidence_ids: tuple[str, ...]) -> None:
        with self._transaction() as conn:
            checkpoint = self._checkpoint(self._current(conn, run_id))
            self._consume_review(conn, run_id, request, "invalid")
            self._advance(conn, run_id, sequence, checkpoint, "review_request_invalid",
                          {"request_id": request["request_id"], "reason": reason}, evidence_ids)

    def _intent_context(self, conn: sqlite3.Connection, run_id: str, sequence: int,
                        step_id: str, *, review_revision: bool = False) -> tuple[Checkpoint, dict]:
        current = self._current(conn, run_id)
        if current["sequence"] != sequence:
            raise StateConflict(f"Checkpoint của {run_id} đã thay đổi")
        if conn.execute("SELECT 1 FROM operations WHERE run_id=? AND is_open=1", (run_id,)).fetchone():
            raise StateConflict("Lượt còn thao tác chưa giải quyết")
        checkpoint = self._checkpoint(current)
        row = conn.execute("SELECT declaration FROM workflows WHERE run_id=?", (run_id,)).fetchone()
        steps = {step["step_id"]: step for step in json.loads(row["declaration"])["steps"]}
        if review_revision:
            current_step = steps.get(checkpoint.step_id, {})
            if checkpoint.state != "awaiting_review" or current_step.get("review_source") != step_id:
                raise StateConflict("Gate sửa đổi không khớp điểm duyệt hiện tại")
        elif checkpoint.step_id != step_id:
            raise StateConflict("Ý định không khớp bước hiện tại")
        return checkpoint, steps[step_id]

    @staticmethod
    def _checkpoint(row: sqlite3.Row) -> Checkpoint:
        values = json.loads(row["checkpoint"])
        values["decision_ids"] = tuple(values["decision_ids"])
        return Checkpoint(**values)

    @staticmethod
    def _reserve(conn: sqlite3.Connection, operation: Operation, kind: str,
                 request: dict, gate_execution_id: str | None) -> None:
        conn.execute("INSERT INTO operations VALUES (?, ?, ?, ?, ?, ?, 1)",
                     (operation.operation_id, operation.attempt_id, operation.run_id,
                      kind, canonical_json(request), gate_execution_id))

    def read_operation(self, operation_id: str) -> dict:
        with self._transaction(write=False) as conn:
            operation = dict(self._operation(conn, operation_id))
            operation["request"] = json.loads(operation["request"])
            operation["receipts"] = [
                json.loads(row["response"]) for row in conn.execute(
                    "SELECT response FROM receipts WHERE operation_id=? ORDER BY ordinal", (operation_id,),
                )
            ]
        return operation

    def read_attempt(self, run_id: str, attempt_id: str) -> dict:
        with self._transaction(write=False) as conn:
            attempt = conn.execute("SELECT * FROM attempts WHERE run_id=? AND attempt_id=?",
                                   (run_id, attempt_id)).fetchone()
            if attempt is None:
                raise KeyError(attempt_id)
            receipt = conn.execute(
                "SELECT response FROM receipts JOIN operations USING(operation_id) "
                "WHERE operations.attempt_id=? AND operations.kind='session' "
                "ORDER BY receipts.ordinal DESC LIMIT 1", (attempt_id,),
            ).fetchone()
        state = attempt["state"] if receipt is None else json.loads(receipt["response"])["state"]
        return {**dict(attempt), "observed_state": state}

    @staticmethod
    def _operation(conn: sqlite3.Connection, operation_id: str) -> sqlite3.Row:
        row = conn.execute(
            "SELECT operations.*, attempts.step_id, attempts.ordinal, attempts.state, attempts.job_id, "
            "attempts.session_id, attempts.progress_sequence FROM operations "
            "JOIN attempts USING(attempt_id) WHERE operation_id=?", (operation_id,),
        ).fetchone()
        if row is None:
            raise KeyError(operation_id)
        return row

    def attach_receipt(self, operation_id: str, expected_sequence: int, response: dict, *,
                       evidence_ids: tuple[str, ...] = ()) -> int:
        """Gắn phản hồi vào ý định đã lưu và ghi checkpoint cùng giao dịch."""
        receipt_id = required_text(response.get("receipt_id"), "receipt_id")
        ordinal = integer(response.get("sequence"), "sequence")
        encoded = canonical_json(response)
        with self._transaction() as conn:
            operation = self._operation(conn, operation_id)
            previous = conn.execute(
                "SELECT * FROM receipts WHERE operation_id=? AND receipt_id=?", (operation_id, receipt_id),
            ).fetchone()
            if previous is not None:
                if previous["response"] != encoded:
                    raise StateConflict("Cùng mã biên nhận có nội dung khác nhau")
                return previous["event_sequence"]
            latest = conn.execute("SELECT MAX(ordinal) FROM receipts WHERE operation_id=?",
                                  (operation_id,)).fetchone()[0]
            if not operation["is_open"] or (latest is not None and ordinal <= latest):
                raise StateConflict("Biên nhận đến sau khi đóng thao tác hoặc lùi số thứ tự")
            if any(response.get(field) != operation[field]
                   for field in ("run_id", "step_id", "attempt_id", "operation_id")):
                raise StateConflict("Biên nhận sai định danh thao tác")
            run_id = operation["run_id"]
            checkpoint = self._checkpoint(self._current(conn, run_id))
            if operation["kind"] == "session":
                checkpoint, terminal = self._apply_session_receipt(conn, operation, response, checkpoint)
                verified = response["state"] != "unverified"
            else:
                terminal = self._validate_gate_receipt(operation, response)
                verified = terminal
            referenced = response.get("evidence_ids", [])
            if not isinstance(referenced, list) or any(not isinstance(item, str) for item in referenced):
                raise StateConflict("Danh sách bằng chứng của biên nhận không hợp lệ")
            if verified and not referenced:
                raise StateConflict("Biên nhận đã xác minh phải dẫn đến bằng chứng gốc")
            supplemental = tuple(response[field] for field in (
                "process_evidence_id", "pending_effects_evidence_id", "output_evidence_id",
            ) if response.get(field) is not None)
            all_evidence = (*referenced, *supplemental, *evidence_ids)
            sequence = self._advance(
                conn, run_id, expected_sequence, checkpoint, f"{operation['kind']}_receipt",
                {"operation_id": operation_id, "receipt_id": receipt_id}, all_evidence,
            )
            conn.execute("INSERT INTO receipts VALUES (?, ?, ?, ?, ?, ?)",
                         (operation_id, receipt_id, ordinal, encoded, run_id, sequence))
            if terminal:
                conn.execute("UPDATE operations SET is_open=0 WHERE operation_id=?", (operation_id,))
            return sequence

    @staticmethod
    def _apply_session_receipt(conn: sqlite3.Connection, operation: sqlite3.Row,
                               response: dict, checkpoint: Checkpoint) -> tuple[Checkpoint, bool]:
        state = response.get("state")
        if state not in ("not_started", "running", "finished", "stopped_safe", "unverified"):
            raise StateConflict("Trạng thái biên nhận phiên không hợp lệ")
        if checkpoint.attempt_id != operation["attempt_id"]:
            raise StateConflict("Biên nhận phiên không khớp checkpoint hiện tại")
        if state == "not_started" and (operation["job_id"] or response.get("job_id") or response.get("session_id")):
            raise StateConflict("Phiên từng có định danh không thể trở về chưa mở")
        if state in ("running", "finished", "stopped_safe"):
            required_text(response.get("job_id"), "job_id")
        if state == "stopped_safe":
            required_text(response.get("process_evidence_id"), "process_evidence_id")
            required_text(response.get("pending_effects_evidence_id"), "pending_effects_evidence_id")
            if response.get("pending_effects") is not False:
                raise StateConflict("Chưa xác nhận hết tác động đang chờ")
        job_id = response.get("job_id") or operation["job_id"]
        session_id = response.get("session_id") or operation["session_id"]
        if ((operation["job_id"] and job_id != operation["job_id"])
                or (operation["session_id"] and session_id != operation["session_id"])):
            raise StateConflict("Danh tính job hoặc phiên đã thay đổi")
        progress = response.get("progress_sequence")
        if progress is not None:
            integer(progress, "progress_sequence", operation["progress_sequence"] or 0)
        else:
            progress = operation["progress_sequence"]
        last_state = operation["state"] if state == "unverified" else state
        conn.execute("UPDATE attempts SET state=?, job_id=?, session_id=?, progress_sequence=? WHERE attempt_id=?",
                     (last_state, job_id, session_id, progress, operation["attempt_id"]))
        opened = state in ("running", "finished", "stopped_safe")
        if opened or state == "not_started":
            released = conn.execute("DELETE FROM retry_reservations WHERE operation_id=?",
                                    (operation["operation_id"],)).rowcount
            if opened and checkpoint.state == "launch_pending":
                if operation["ordinal"] > 1 and not released:
                    # Một biên nhận vắng mặt có thể đã giải phóng khoản giữ chỗ.
                    limits = json.loads(StateStore._current(conn, operation["run_id"])["task"])["limits"]
                    if checkpoint.retries >= limits["max_retries"]:
                        raise RetryLimit("Biên nhận mở phiên thử lại vượt giới hạn")
                checkpoint = replace(checkpoint, state="running",
                                     retries=checkpoint.retries + int(operation["ordinal"] > 1))
        return checkpoint, state in ("finished", "stopped_safe")

    @staticmethod
    def _validate_gate_receipt(operation: sqlite3.Row, response: dict) -> bool:
        request = json.loads(operation["request"])
        if (response.get("gate_execution_id") != operation["gate_execution_id"]
                or any(response.get(field) != request.get(field)
                       for field in ("gate_id", "gate_version", "input_kind", "snapshot_sha256"))):
            raise StateConflict("Biên nhận gate không khớp ý định và đầu vào đã lưu")
        conclusion = response.get("conclusion")
        if conclusion not in ("pass", "fail", "unverified"):
            raise StateConflict("Kết luận gate không hợp lệ")
        return conclusion != "unverified"

    def read_run(self, run_id: str, *, include_review: bool = False) -> dict:
        with self._transaction(write=False) as conn:
            result = dict(self._current(conn, run_id))
            result["evidence_ids"] = self._evidence_ids(conn, run_id, result["sequence"])
            if include_review:
                result["target"] = self._current_review(conn, run_id)
        for field in ("task", "checkpoint"):
            result[field] = json.loads(result[field])
        return result

    @staticmethod
    def _evidence_ids(conn: sqlite3.Connection, run_id: str, sequence: int) -> list[str]:
        return [row["evidence_id"] for row in conn.execute(
            "SELECT evidence_id FROM event_evidence WHERE run_id=? AND sequence=? ORDER BY evidence_id",
            (run_id, sequence),
        )]

    def history(self, run_id: str, *, kind: str | None = None) -> list[dict]:
        with self._transaction(write=False) as conn:
            self._current(conn, run_id)
            rows = conn.execute(
                "SELECT * FROM events WHERE run_id=? AND (? IS NULL OR kind=?) ORDER BY sequence",
                (run_id, kind, kind),
            )
            result = []
            for row in rows:
                item = dict(row)
                item["checkpoint"] = json.loads(item["checkpoint"])
                item["details"] = json.loads(item["details"])
                item["evidence_ids"] = self._evidence_ids(conn, run_id, item["sequence"])
                result.append(item)
        return result
