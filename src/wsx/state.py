"""Kho checkpoint và lịch sử lượt trên SQLite cục bộ."""

from collections.abc import Callable, Collection, Iterator, Mapping
from contextlib import ExitStack, contextmanager, nullcontext
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import sqlite3
from uuid import UUID, uuid4

from wsx.adapters.base import ResolvedWorkflow
from wsx.config import (
    TaskConfig, canonical_json, config_digest, git_common_dir, integer, required_text, validate_worktree_root,
)
from wsx.run_lock import DispatcherLease, RunBusy, dispatcher_lock, run_control_lock, run_lock
from wsx.supervisor import Operation


class StateConflict(RuntimeError):
    """Trạng thái lưu đã thay đổi hoặc tham chiếu chưa có căn cứ."""


class StopRequested(StateConflict):
    """Lượt đang dừng hoặc đã dừng tại checkpoint."""


class StateCommandError(StateConflict):
    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code


class RetryLimit(StateConflict):
    """Không còn lượt để giữ chỗ mở phiên thử lại."""


class SessionCapacity(StateConflict):
    """Kho đang giữ đủ số slot phiên đã cấu hình."""


class MaxSessionsBelowReserved(StateConflict):
    """Trần mới thấp hơn số slot đang giữ."""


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

_SCHEMA_VERSION = 2
_SCHEDULER_SCHEMA = """
CREATE TABLE scheduler_settings (
    id INTEGER PRIMARY KEY CHECK (id=1),
    state_dir TEXT NOT NULL,
    legacy_writer INTEGER NOT NULL CHECK (legacy_writer IN (0, 1)),
    max_sessions INTEGER CHECK (max_sessions > 0),
    worktree_root TEXT,
    dispatcher_heartbeat_at TEXT
);
CREATE TABLE run_navigation (
    run_id TEXT PRIMARY KEY REFERENCES runs(run_id),
    mode TEXT CHECK (mode IN ('sample', 'real')),
    display_name TEXT,
    created_at TEXT,
    waiting_reason TEXT,
    observation_revision INTEGER NOT NULL DEFAULT 0 CHECK (observation_revision >= 0)
);
CREATE TABLE run_requests (
    accepted_order INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id TEXT NOT NULL UNIQUE,
    run_id TEXT NOT NULL UNIQUE REFERENCES runs(run_id),
    source_task TEXT NOT NULL,
    approval TEXT NOT NULL,
    state TEXT NOT NULL,
    waiting_reason TEXT
);
CREATE TABLE worktree_allocations (
    run_id TEXT PRIMARY KEY REFERENCES runs(run_id),
    repo TEXT NOT NULL,
    common_dir TEXT NOT NULL,
    base_commit TEXT NOT NULL,
    expected_path TEXT NOT NULL,
    path_key TEXT NOT NULL UNIQUE,
    state TEXT NOT NULL,
    effective_task TEXT,
    effective_sha256 TEXT
);
CREATE TABLE session_slots (
    operation_id TEXT PRIMARY KEY REFERENCES operations(operation_id),
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    step_id TEXT NOT NULL,
    attempt_id TEXT NOT NULL REFERENCES attempts(attempt_id),
    reserved_at TEXT NOT NULL,
    released_at TEXT,
    release_reason TEXT
);
CREATE INDEX held_session_slots ON session_slots(run_id) WHERE released_at IS NULL;
"""

_CONTEXT_SCHEMA = """
CREATE TABLE contexts (
    context_id TEXT PRIMARY KEY,
    workspace TEXT NOT NULL,
    repo TEXT NOT NULL,
    execution_host TEXT NOT NULL,
    mode TEXT NOT NULL CHECK (mode IN ('sample', 'real')),
    state_dir TEXT NOT NULL,
    UNIQUE (workspace, repo, execution_host, mode, state_dir)
);
"""

_WRITE_REQUEST_SCHEMA = """
CREATE TABLE write_requests (
    request_id TEXT PRIMARY KEY,
    context_id TEXT NOT NULL REFERENCES contexts(context_id),
    run_id TEXT REFERENCES runs(run_id),
    action TEXT NOT NULL,
    input_digest TEXT NOT NULL,
    expected_revision INTEGER CHECK (expected_revision >= 0),
    outcome TEXT NOT NULL
);
"""

_RUN_CONTROL_SCHEMA = """
CREATE TABLE IF NOT EXISTS run_controls (
    run_id TEXT PRIMARY KEY REFERENCES runs(run_id),
    stop_state TEXT CHECK (stop_state IN ('stop_requested', 'paused')),
    stop_request_id TEXT NOT NULL,
    pause_checkpoint TEXT
)
"""


class StateStore:
    def __init__(self, directory: Path, *, read_only: bool = False, _migrating: bool = False):
        directory = Path(directory).resolve()
        self.path = directory / "state.sqlite3"
        self._connection_mode = "ro" if read_only else "rw" if _migrating else "rwc"
        if read_only or _migrating:
            return
        directory.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            version = self._writable_version(conn)
            mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
            if mode != "delete":
                mode = conn.execute("PRAGMA journal_mode=DELETE").fetchone()[0]
            if mode != "delete":
                raise StateConflict("Không thể bật SQLite rollback journal")
            if version == _SCHEMA_VERSION:
                return
        with self._transaction() as conn:
            if self._writable_version(conn) == 0:
                self._upgrade_schema(conn, 0, legacy=False)

    def _writable_version(self, conn: sqlite3.Connection) -> int:
        version = self._schema_version(conn)
        if version == 1 or (version == 0 and conn.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone()):
            raise StateCommandError("migration_required", "Chạy migrate-state sau khi đã dừng writer cũ")
        return version

    def _upgrade_schema(self, conn: sqlite3.Connection, version: int, *, legacy: bool) -> None:
        if version == 0:
            # executescript tự commit, nên chạy từng câu trong cùng giao dịch.
            for statement in (_SCHEMA + _SCHEDULER_SCHEMA).split(";"):
                if statement.strip():
                    conn.execute(statement)
            conn.execute("INSERT INTO scheduler_settings (id, state_dir, legacy_writer) VALUES (1, ?, ?)",
                         (str(self.path.parent), int(legacy)))
        else:
            self._scheduler_settings(conn)
            conn.execute("UPDATE scheduler_settings SET dispatcher_heartbeat_at=NULL WHERE id=1")
        conn.execute(_CONTEXT_SCHEMA)
        conn.execute(_WRITE_REQUEST_SCHEMA)
        conn.execute(_RUN_CONTROL_SCHEMA)
        conn.execute(f"PRAGMA user_version={_SCHEMA_VERSION}")

    @classmethod
    def migrate(cls, directory: Path, *, legacy_writers_stopped: bool) -> dict:
        if legacy_writers_stopped is not True:
            raise StateCommandError("legacy_writers_not_confirmed", "Cần xác nhận đã dừng mọi writer cũ của kho")
        store = cls(directory, _migrating=True)
        if not store.path.is_file():
            raise StateCommandError("migration_failed", "Không tìm thấy tệp kho trạng thái")
        try:
            with dispatcher_lock(store.path.parent), ExitStack() as workers, store._transaction() as conn:
                version = store._schema_version(conn)
                if version != _SCHEMA_VERSION:
                    for row in conn.execute("SELECT run_id FROM runs ORDER BY run_id"):
                        workers.enter_context(run_lock(store.path.parent, row["run_id"]))
                    open_operation = conn.execute("SELECT 1 FROM operations WHERE is_open=1 LIMIT 1").fetchone()
                    if open_operation or (version == 1 and store._held_slots(conn)):
                        raise StateCommandError(
                            "migration_reconciliation_required",
                            "Cần đối chiếu phiên, gate và slot bằng runner cũ trước khi nâng cấp",
                        )
                    store._upgrade_schema(conn, version, legacy=True)
        except RunBusy as exc:
            raise StateCommandError("state_busy", "Dispatcher hoặc worker đang giữ khóa kho") from exc
        except sqlite3.Error as exc:
            if (getattr(exc, "sqlite_errorcode", 0) & 0xff) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise StateCommandError("state_busy", "SQLite đang có giao dịch giữ kho") from exc
            raise StateCommandError("migration_failed", str(exc)) from exc
        except StateCommandError:
            raise
        except (OSError, StateConflict) as exc:
            raise StateCommandError("migration_failed", str(exc)) from exc
        return {"schema_version": 2, "state_dir": str(store.path.parent),
                "previous_store_schema_version": version, "store_schema_version": _SCHEMA_VERSION}

    def bind_context(self, workspace: Path, repo: Path, execution_host: str, mode: str, *,
                     expected_id: str | None = None) -> dict:
        identity = (str(workspace), str(repo), execution_host, mode, str(self.path.parent))
        with self._transaction() as conn:
            self._scheduler_settings(conn)
            row = conn.execute(
                "SELECT * FROM contexts WHERE workspace=? AND repo=? AND execution_host=? AND mode=? AND state_dir=?",
                identity,
            ).fetchone()
            if expected_id is not None and (row is None or row["context_id"] != expected_id):
                raise StateCommandError("context_mismatch", "Mã ngữ cảnh khác workspace, host, chế độ hoặc kho đang dùng")
            if row is not None:
                return dict(row)
            return dict(conn.execute(
                "INSERT INTO contexts (context_id, workspace, repo, execution_host, mode, state_dir) "
                "VALUES (?, ?, ?, ?, ?, ?) RETURNING *", (uuid4().hex, *identity),
            ).fetchone())

    def apply_write_request(
        self, request_id: str, context_id: str, action: str, payload: dict, *,
        apply: Callable[[sqlite3.Connection], dict],
        run_id: str | None = None,
        expected_revision: int | None = None,
        read_revision: Callable[[sqlite3.Connection], int] | None = None,
        stale_outcome: Callable[[int], dict] | None = None,
    ) -> tuple[dict, bool]:
        """Ghi thay đổi và kết quả cùng giao dịch. Giá trị bool cho biết phản hồi phát lại."""
        try:
            request_id = str(UUID(required_text(request_id, "request_id")))
        except ValueError as exc:
            raise StateCommandError("invalid_request_id", "request_id phải là UUID hợp lệ") from exc
        required_text(action, "action")
        if (expected_revision is None) != (read_revision is None):
            raise ValueError("Cần cung cấp cả phiên bản yêu cầu và cách đọc phiên bản hiện hành")
        if expected_revision is not None:
            integer(expected_revision, "expected_revision")
        input_digest = config_digest({"run_id": run_id, "payload": payload})
        identity = (context_id, action, input_digest, expected_revision)

        with self._transaction() as conn:
            previous = conn.execute(
                "SELECT outcome, (context_id=? AND action=? AND input_digest=? AND expected_revision IS ?) AS matches "
                "FROM write_requests WHERE request_id=?", (*identity, request_id),
            ).fetchone()
            if previous is not None:
                if not previous["matches"]:
                    raise StateCommandError("request_id_conflict", "Mã yêu cầu đã dùng với đầu vào khác")
                return json.loads(previous["outcome"]), True
            if conn.execute("SELECT 1 FROM run_requests WHERE request_id=?", (request_id,)).fetchone():
                raise StateCommandError("request_id_conflict", "Mã yêu cầu đã dùng với đầu vào khác")
            if conn.execute("SELECT 1 FROM contexts WHERE context_id=? AND state_dir=?",
                            (context_id, str(self.path.parent))).fetchone() is None:
                raise StateCommandError("context_mismatch", "Mã ngữ cảnh không thuộc kho đang dùng")

            current = integer(read_revision(conn), "revision") if read_revision is not None else None
            if current is None or current == expected_revision:
                outcome = apply(conn)
            elif stale_outcome is not None:
                outcome = stale_outcome(current)
            else:
                outcome = {"error": "stale_revision", "detail": "Phiên bản yêu cầu đã lỗi thời",
                           "observation_revision": current}
            bound_run = outcome.get("run_id", run_id)
            if run_id is not None and bound_run != run_id:
                raise StateConflict("Biên nhận trả về khác mã lượt của yêu cầu")
            encoded = canonical_json(outcome)
            conn.execute(
                "INSERT INTO write_requests "
                "(request_id, context_id, action, input_digest, expected_revision, run_id, outcome) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)", (request_id, *identity, bound_run, encoded),
            )
            return json.loads(encoded), False

    def _run_control(self, conn: sqlite3.Connection, run_id: str) -> dict | None:
        if not self._table_exists(conn, "run_controls"):
            return None
        row = conn.execute("SELECT * FROM run_controls WHERE run_id=?", (run_id,)).fetchone()
        if row is None:
            return None
        return {**row, "pause_checkpoint": json.loads(row["pause_checkpoint"]) if row["pause_checkpoint"] else None}

    def read_run_control(self, run_id: str) -> dict | None:
        with self._transaction(write=False) as conn:
            return self._run_control(conn, run_id)

    def _require_running(self, conn: sqlite3.Connection, run_id: str) -> None:
        control = self._run_control(conn, run_id)
        if control and control["stop_state"]:
            raise StopRequested(run_id)

    def require_running(self, run_id: str) -> None:
        with self._transaction(write=False) as conn:
            self._require_running(conn, run_id)

    def pause_run(self, run_id: str, sequence: int, document: dict) -> None:
        with self._transaction() as conn:
            control = self._run_control(conn, run_id)
            if not control or control["stop_state"] != "stop_requested":
                raise StateConflict("Lượt không còn yêu cầu dừng")
            if conn.execute("SELECT 1 FROM session_slots WHERE run_id=? AND released_at IS NULL",
                            (run_id,)).fetchone():
                raise StateConflict("Lượt còn slot phiên chưa được đối chiếu")
            checkpoint = self._checkpoint(self._current(conn, run_id))
            self._advance(conn, run_id, sequence, checkpoint, "run_paused", document,
                          tuple(document["evidence_ids"]))
            conn.execute("UPDATE run_controls SET stop_state='paused', pause_checkpoint=? WHERE run_id=?",
                         (canonical_json(document), run_id))

    def release_unopened_slot(self, operation: Operation, receipt: dict) -> None:
        with self._transaction() as conn:
            stored = self._operation(conn, operation.operation_id)
            control = self._run_control(conn, operation.run_id)
            latest = conn.execute(
                "SELECT response FROM receipts WHERE operation_id=? ORDER BY ordinal DESC LIMIT 1",
                (operation.operation_id,),
            ).fetchone()
            if (not control or control["stop_state"] != "stop_requested" or stored["kind"] != "session"
                    or stored["run_id"] != operation.run_id or stored["job_id"] is not None
                    or receipt["state"] != "not_started" or latest is None
                    or latest["response"] != canonical_json(receipt)):
                raise StateConflict("Chưa xác minh ý định chưa từng mở để trả slot")
            self._release_slot(conn, operation.operation_id, operation.run_id, "paused_unopened",
                               tuple(receipt["evidence_ids"]))

    def request_run_control(self, run_id: str, context_id: str, action: str,
                            request_id: str, expected_revision: int) -> dict:
        from wsx.progress import read_progress

        if action not in ("stop", "continue"):
            raise ValueError("Hành động điều khiển không hợp lệ")
        request_id = str(UUID(required_text(request_id, "request_id")))
        observed = {}

        def observation(conn):
            link = self._run_catalog_context(conn, run_id)
            if not link or link["context_id"] != context_id:
                raise StateCommandError("context_mismatch", "Lượt chưa được xác minh trong ngữ cảnh này")
            progress = read_progress(self, run_id, _connection=conn)
            control = self._run_control(conn, run_id)
            state = (control and control["stop_state"]) or progress["state"]
            return {"state": state, "observation_revision": progress["observation_revision"]}

        def read_revision(conn):
            observed.update(observation(conn))
            return observed["observation_revision"]

        def outcome(result, reason=None):
            return {"schema_version": 2, "context_id": context_id, "run_id": run_id,
                    "request_id": request_id, "request_outcome": result, "reason": reason, **observed}

        def apply(conn):
            state = observed["state"]
            if state in ("completed", "rejected", "handed_off"):
                return outcome("already_terminal")
            if action == "continue":
                if state != "paused":
                    return outcome("blocked", "stop_in_progress" if state == "stop_requested" else "not_paused")
                conn.execute("UPDATE run_controls SET stop_state=NULL, pause_checkpoint=NULL WHERE run_id=?", (run_id,))
            else:
                if state in ("paused", "stop_requested"):
                    return outcome("blocked", "stop_in_progress" if state == "stop_requested" else "already_paused")
                conn.execute(_RUN_CONTROL_SCHEMA)
                conn.execute(
                    "INSERT INTO run_controls VALUES (?, 'stop_requested', ?, NULL) "
                    "ON CONFLICT(run_id) DO UPDATE SET stop_state=excluded.stop_state, "
                    "stop_request_id=excluded.stop_request_id, pause_checkpoint=NULL", (run_id, request_id),
                )
            self._bump_observation(conn, run_id)
            observed.update(observation(conn))
            return outcome("accepted")

        with run_control_lock(self.path.parent, run_id, timeout=5):
            receipt, replayed = self.apply_write_request(
                request_id, context_id, action, {}, run_id=run_id, expected_revision=expected_revision,
                read_revision=read_revision, stale_outcome=lambda _: outcome("stale_revision", "stale_revision"),
                apply=apply,
            )
        if replayed:
            try:
                with self._transaction(write=False) as conn:
                    receipt["current_observation"] = observation(conn)
            except (StateCommandError, sqlite3.Error, KeyError):
                receipt["current_observation"] = None
        return receipt

    @staticmethod
    def _backfill_navigation(conn: sqlite3.Connection) -> None:
        conn.execute(
            "INSERT INTO run_navigation (run_id, created_at, observation_revision) "
            "SELECT runs.run_id, events.recorded_at, runs.sequence FROM runs "
            "LEFT JOIN events ON events.run_id=runs.run_id AND events.sequence=0 WHERE true "
            "ON CONFLICT(run_id) DO UPDATE SET "
            "observation_revision=MAX(run_navigation.observation_revision, excluded.observation_revision)",
        )

    @staticmethod
    def _schema_version(conn: sqlite3.Connection) -> int:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version not in (0, 1, _SCHEMA_VERSION):
            raise StateConflict(f"Phiên bản schema SQLite chưa hỗ trợ: {version}")
        return version

    def _scheduler_settings(self, conn: sqlite3.Connection) -> sqlite3.Row | None:
        if self._schema_version(conn) == 0:
            return None
        row = conn.execute("SELECT * FROM scheduler_settings WHERE id=1").fetchone()
        if row is None or Path(row["state_dir"]) != self.path.parent:
            raise StateConflict("Thư mục trạng thái không khớp cấu hình đã lưu")
        return row

    def read_scheduler_settings(self) -> dict | None:
        with self._transaction(write=False) as conn:
            row = self._scheduler_settings(conn)
            if row is None:
                return None
            return {"schema_version": self._schema_version(conn), **dict(row)}

    def set_dispatcher_heartbeat(self, lease: DispatcherLease, at: datetime | None) -> None:
        lease.require_dispatcher(self.path.parent)
        if at is not None and at.utcoffset() != UTC.utcoffset(None):
            raise ValueError("Tín hiệu điều phối phải dùng UTC")
        with self._transaction() as conn:
            settings = self._scheduler_settings(conn)
            if settings is None or settings["max_sessions"] is None:
                raise StateConflict("Kho chưa cấu hình điều phối")
            conn.execute("UPDATE scheduler_settings SET dispatcher_heartbeat_at=? WHERE id=1",
                         (None if at is None else at.astimezone(UTC).isoformat(),))

    @staticmethod
    def _held_slots(conn: sqlite3.Connection) -> int:
        return conn.execute("SELECT COUNT(*) FROM session_slots WHERE released_at IS NULL").fetchone()[0]

    def configure_scheduler(self, max_sessions: int, worktree_root: Path, *,
                            legacy_writers_stopped: bool = False,
                            reconciled_operations: Collection[str] = ()) -> dict:
        """Bật giới hạn sau khi dừng writer cũ và xử lý các phiên đang mở.

        Mã phiên đang chạy đã được người vận hành đối chiếu phải có biên nhận
        bền vững. Mỗi phiên này giữ một slot trước khi cấu hình có hiệu lực.
        """
        integer(max_sessions, "max_sessions", 1)
        with self._transaction() as conn:
            settings = self._scheduler_settings(conn)
            sources = conn.execute(
                "SELECT task FROM runs WHERE run_id NOT IN (SELECT run_id FROM run_requests) "
                "UNION SELECT source_task FROM run_requests",
            )
            protected = tuple(Path(data[key]) for row in sources
                              for data in (json.loads(row[0]),) for key in ("repo", "worktree"))
            root = validate_worktree_root(worktree_root, self.path.parent, protected=protected)
            if settings["max_sessions"] is None:
                old_runs = conn.execute("SELECT 1 FROM runs WHERE run_id NOT IN (SELECT run_id FROM run_navigation) "
                                        "LIMIT 1").fetchone()
                if (settings["legacy_writer"] or old_runs is not None) and legacy_writers_stopped is not True:
                    raise StateConflict("Cần xác nhận đã dừng mọi writer cũ của kho")
                self._backfill_navigation(conn)
                open_sessions = conn.execute(
                    "SELECT operations.operation_id, operations.run_id, operations.attempt_id, attempts.step_id, "
                    "(SELECT response FROM receipts WHERE receipts.operation_id=operations.operation_id "
                    "ORDER BY ordinal DESC LIMIT 1) AS receipt FROM operations JOIN attempts USING(attempt_id) "
                    "WHERE operations.kind='session' AND operations.is_open=1",
                ).fetchall()
                reconciled = set(reconciled_operations)
                if reconciled != {row["operation_id"] for row in open_sessions}:
                    raise StateConflict("Cần kết thúc hoặc đối chiếu mọi ý định mở phiên trước khi bật điều phối")
                for row in open_sessions:
                    if not row["receipt"] or json.loads(row["receipt"]).get("state") != "running":
                        raise StateConflict("Phiên chuyển đổi thiếu biên nhận đã xác minh đang chạy")
                    self._hold_slot(conn, Operation(*(row[key] for key in (
                        "run_id", "step_id", "attempt_id", "operation_id",
                    ))))
            if max_sessions < self._held_slots(conn):
                raise MaxSessionsBelowReserved("max_sessions_below_reserved")
            conn.execute("UPDATE scheduler_settings SET max_sessions=?, worktree_root=?, legacy_writer=0 WHERE id=1",
                         (max_sessions, str(root)))
            return {"schema_version": 1, "state_dir": str(self.path.parent),
                    "max_sessions": max_sessions, "worktree_root": str(root)}

    @staticmethod
    def _hold_slot(conn: sqlite3.Connection, operation: Operation) -> None:
        conn.execute(
            "INSERT INTO session_slots (operation_id, run_id, step_id, attempt_id, reserved_at) "
            "VALUES (?, ?, ?, ?, ?) ON CONFLICT(operation_id) DO UPDATE SET "
            "reserved_at=excluded.reserved_at, released_at=NULL, release_reason=NULL "
            "WHERE session_slots.release_reason='paused_unopened'",
            (operation.operation_id, operation.run_id, operation.step_id, operation.attempt_id,
             datetime.now(UTC).isoformat()),
        )

    def reacquire_session_slot(self, operation: Operation) -> None:
        with self._transaction() as conn:
            self._require_running(conn, operation.run_id)
            slot = conn.execute("SELECT release_reason FROM session_slots WHERE operation_id=?",
                                (operation.operation_id,)).fetchone()
            if not slot or slot["release_reason"] != "paused_unopened":
                return
            settings = self._scheduler_settings(conn)
            if self._held_slots(conn) < settings["max_sessions"]:
                self._hold_slot(conn, operation)
                self._set_slot_wait(conn, operation.run_id, False)
                return
            self._set_slot_wait(conn, operation.run_id, True)
        raise SessionCapacity("max_sessions")

    def read_held_slots(self, run_id: str | None = None) -> list[dict]:
        with self._transaction(write=False) as conn:
            if self._schema_version(conn) == 0:
                return []
            return [dict(row) for row in conn.execute(
                "SELECT * FROM session_slots WHERE released_at IS NULL AND (? IS NULL OR run_id=?) "
                "ORDER BY reserved_at, operation_id", (run_id, run_id),
            )]

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        database = f"{self.path.as_uri()}?mode={self._connection_mode}"
        conn = sqlite3.connect(database, uri=True, timeout=5, autocommit=True)
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys=ON")
            if self._connection_mode != "ro":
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
            self._insert_run(conn, run_id, task, workflow)
        return run_id

    def _insert_run(self, conn: sqlite3.Connection, run_id: str, task: TaskConfig,
                    workflow: ResolvedWorkflow, *, mode: str | None = None,
                    display_name: str | None = None) -> None:
        conn.execute("INSERT INTO runs VALUES (?, ?, ?, ?, 0)",
                     (run_id, canonical_json(task.to_dict()), task.digest, workflow.adapter_version))
        conn.execute("INSERT INTO workflows VALUES (?, ?)", (run_id, canonical_json(workflow.to_dict())))
        conn.execute("INSERT INTO run_navigation (run_id, mode, display_name, created_at) VALUES (?, ?, ?, ?)",
                     (run_id, mode, display_name, datetime.now(UTC).isoformat()))
        self._append(conn, run_id, 0, "run_created",
                     Checkpoint(step_id=workflow.steps[0].step_id), {}, ())

    def accept_run(self, request_id: str, task: TaskConfig, workflow: ResolvedWorkflow, *,
                   choose_run_id: Callable[[Callable[[str], bool]], str],
                   mode: str, display_name: str, approval: dict, common_dir: Path,
                   allowed_invocations: Collection[tuple[str, ...]],
                   gate_versions: Mapping[str, Collection[str]], connection: sqlite3.Connection | None = None) -> dict:
        """Ghi lượt, yêu cầu và ý định Git trước mọi tác động ngoài SQLite."""
        required_text(request_id, "request_id")
        required_text(display_name, "display_name")
        if mode not in ("sample", "real"):
            raise ValueError("mode phải là sample hoặc real")
        workflow.validate(task, allowed_invocations, gate_versions)
        for root in (task.repo, task.worktree):
            if self.path.is_relative_to(Path(root)):
                raise StateConflict("Kho trạng thái phải nằm ngoài repo và worktree")
        source_task = canonical_json(task.to_dict())
        if git_common_dir(Path(task.repo)) != Path(common_dir):
            raise StateConflict("Git common-dir không khớp repo nguồn")
        with (self._transaction() if connection is None else nullcontext(connection)) as conn:
            if conn.execute("SELECT 1 FROM write_requests WHERE request_id=?", (request_id,)).fetchone():
                raise StateConflict("Mã yêu cầu khởi chạy đã được dùng với đầu vào khác")
            previous = conn.execute(
                "SELECT run_requests.*, run_navigation.mode, run_navigation.display_name, workflows.declaration "
                "FROM run_requests JOIN run_navigation USING(run_id) JOIN workflows USING(run_id) WHERE request_id=?",
                (request_id,),
            ).fetchone()
            if previous is not None:
                declaration = json.loads(previous["declaration"])
                declaration["config_sha256"] = task.digest
                if (previous["source_task"], canonical_json(declaration), previous["mode"], previous["display_name"]) != (
                    source_task, canonical_json(workflow.to_dict()), mode, display_name,
                ):
                    raise StateConflict("Mã yêu cầu khởi chạy đã được dùng với đầu vào khác")
                return self._accepted(previous["run_id"], previous["display_name"])
            settings = self._scheduler_settings(conn)
            if settings is None or settings["max_sessions"] is None:
                raise StateConflict("Kho chưa cấu hình điều phối")

            def exists(run_id: str) -> bool:
                return conn.execute("SELECT 1 FROM runs WHERE run_id=?", (run_id,)).fetchone() is not None

            run_id = required_text(choose_run_id(exists), "run_id")
            if Path(run_id).name != run_id or not run_id.isascii() or not all(
                char.islower() or char.isdigit() or char == "-" for char in run_id
            ) or exists(run_id):
                raise StateConflict("Mã lượt không dùng được cho đường dẫn cấp worktree")
            root = validate_worktree_root(Path(settings["worktree_root"]), self.path.parent,
                                          protected=(Path(task.repo), Path(task.worktree), common_dir))
            expected = root / run_id
            self._insert_run(conn, run_id, task, workflow, mode=mode, display_name=display_name)
            waiting = self._held_slots(conn) >= settings["max_sessions"]
            conn.execute(
                "INSERT INTO run_requests (request_id, run_id, source_task, approval, state, waiting_reason) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (request_id, run_id, source_task, canonical_json(approval),
                 "waiting_for_slot" if waiting else "launch_pending", "max_sessions" if waiting else None),
            )
            if waiting:
                conn.execute("UPDATE run_navigation SET waiting_reason='max_sessions' WHERE run_id=?", (run_id,))
            conn.execute(
                "INSERT INTO worktree_allocations (run_id, repo, common_dir, base_commit, expected_path, path_key, state) "
                "VALUES (?, ?, ?, ?, ?, ?, 'pending')",
                (run_id, task.repo, str(common_dir), task.base_commit, str(expected), os.path.normcase(str(expected))),
            )
            return self._accepted(run_id, display_name)

    def _accepted(self, run_id: str, display_name: str) -> dict:
        return {"schema_version": 1, "run_id": run_id, "display_name": display_name,
                "state_dir": str(self.path.parent), "state": "accepted"}

    def read_run_requests(self) -> list[dict]:
        with self._transaction(write=False) as conn:
            return [{**row, "source_task": json.loads(row["source_task"]), "approval": json.loads(row["approval"])}
                    for row in conn.execute("SELECT * FROM run_requests ORDER BY accepted_order")]

    def read_run_plan(self, run_id: str) -> dict | None:
        with self._transaction(write=False) as conn:
            if not self._table_exists(conn, "execution_plans"):
                return None
            row = conn.execute(
                "SELECT p.declaration FROM catalog_run_links l JOIN execution_plans p USING(plan_id) "
                "WHERE l.run_id=?", (run_id,),
            ).fetchone()
            return json.loads(row["declaration"]) if row else None

    @staticmethod
    def _table_exists(conn, name: str) -> bool:
        return conn.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name=?", (name,)).fetchone() is not None

    def read_publication(self, run_id: str, operation_id: str | None = None) -> list[dict]:
        with self._transaction(write=False) as conn:
            if not self._table_exists(conn, "document_publications"):
                return []
            return [json.loads(row["document"]) for row in conn.execute(
                "SELECT document FROM document_publications WHERE run_id=? AND (? IS NULL OR operation_id=?) "
                "ORDER BY rowid", (run_id, operation_id, operation_id),
            )]

    def save_publication(self, document: dict) -> None:
        with self._transaction() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS document_publications ("
                "operation_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(run_id), document TEXT NOT NULL)",
            )
            conn.execute(
                "INSERT INTO document_publications VALUES (?, ?, ?) "
                "ON CONFLICT(operation_id) DO UPDATE SET document=excluded.document WHERE run_id=excluded.run_id",
                (document["operation_id"], document["run_id"], canonical_json(document)),
            )

    def reserve_import_gate(self, operation: Operation, sequence: int, request: dict, evidence_ids: tuple[str, ...]) -> dict:
        with self._transaction() as conn:
            checkpoint, step = self._intent_context(conn, operation.run_id, sequence, operation.step_id)
            if checkpoint.state != "ready" or checkpoint.attempt_id is not None:
                raise StateConflict("Gate nhập spec phải bắt đầu trước lần thử AI")
            conn.execute("CREATE TABLE IF NOT EXISTS spec_imports ("
                         "run_id TEXT PRIMARY KEY REFERENCES runs(run_id), operation_id TEXT UNIQUE, document TEXT)")
            record = {
                **asdict(operation), "kind": "gate", "is_open": True, "gate_execution_id": uuid4().hex,
                "request": {**request, "gate_id": step["gate_id"], "gate_version": step["gate_version"],
                            "input_kind": "spec_import"}, "receipts": [],
            }
            conn.execute("INSERT INTO spec_imports VALUES (?, ?, ?)",
                         (operation.run_id, operation.operation_id, canonical_json(record)))
            self._advance(conn, operation.run_id, sequence, replace(checkpoint, state="gate_pending"),
                          "gate_intent", {**asdict(operation), "attempt_id": None,
                                          "gate_execution_id": record["gate_execution_id"],
                                          "input_kind": "spec_import"}, evidence_ids)
            return record

    def read_import_gate(self, run_id: str) -> dict | None:
        with self._transaction(write=False) as conn:
            if not self._table_exists(conn, "spec_imports"):
                return None
            row = conn.execute("SELECT document FROM spec_imports WHERE run_id=?", (run_id,)).fetchone()
            return json.loads(row["document"]) if row else None

    def read_worktree_allocation(self, run_id: str) -> dict | None:
        with self._transaction(write=False) as conn:
            if self._schema_version(conn) == 0:
                return None
            row = conn.execute("SELECT * FROM worktree_allocations WHERE run_id=?", (run_id,)).fetchone()
            if row is None:
                return None
            return {**row, "effective_task": json.loads(row["effective_task"]) if row["effective_task"] else None}

    def record_worktree_ready(self, run_id: str, task: TaskConfig) -> None:
        """Lưu cấu hình đã xác minh trước khi worker được dùng cấu hình hiệu lực."""
        with self._transaction() as conn:
            allocation = conn.execute("SELECT * FROM worktree_allocations WHERE run_id=?", (run_id,)).fetchone()
            request = conn.execute("SELECT source_task FROM run_requests WHERE run_id=?", (run_id,)).fetchone()
            if allocation is None or request is None:
                raise StateConflict("Thiếu ý định cấp worktree")
            source = TaskConfig.from_dict(json.loads(request["source_task"]))
            if task != replace(source, worktree=allocation["expected_path"]):
                raise StateConflict("Cấu hình hiệu lực khác cấu hình nguồn hoặc đường dẫn đã cấp")
            if allocation["state"] == "ready" and allocation["effective_sha256"] == task.digest:
                return
            if allocation["state"] != "pending":
                raise StateConflict("Ý định cấp worktree không còn chờ xác minh")
            data = canonical_json(task.to_dict())
            conn.execute(
                "UPDATE worktree_allocations SET state='ready', effective_task=?, effective_sha256=? WHERE run_id=?",
                (data, task.digest, run_id),
            )
            conn.execute("UPDATE runs SET task=?, config_sha256=? WHERE run_id=?", (data, task.digest, run_id))
            workflow = json.loads(conn.execute("SELECT declaration FROM workflows WHERE run_id=?",
                                               (run_id,)).fetchone()[0])
            workflow["config_sha256"] = task.digest
            conn.execute("UPDATE workflows SET declaration=? WHERE run_id=?", (canonical_json(workflow), run_id))
            self._bump_observation(conn, run_id)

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
    def _run_catalog_context(conn, run_id: str) -> sqlite3.Row | None:
        if not StateStore._table_exists(conn, "catalog_run_links"):
            return None
        return conn.execute("SELECT s.context_id, l.plan_id FROM catalog_run_links l JOIN catalog_specs s USING(spec_id) "
                            "WHERE l.run_id=?", (run_id,)).fetchone()

    def read_loop_evidence(self, context: dict, run_id: str, evidence_id: str, *,
                           gate_id: str | None, attempt_id: str | None) -> dict:
        limit = 1024 * 1024
        context_id = context["context_id"]
        with self._transaction(write=False) as conn:
            task = json.loads(self._current(conn, run_id)["task"])
            link = self._run_catalog_context(conn, run_id)
            mode = "sample" if task["execution_profile"] == "fixture" else "real"
            legacy_workspace = None
            if link is None:
                request = (conn.execute("SELECT source_task FROM run_requests WHERE run_id=?", (run_id,)).fetchone()
                           if self._table_exists(conn, "run_requests") else None)
                legacy_workspace = json.loads(request["source_task"])["worktree"] if request else task["worktree"]
            if (task["repo"] != context["repo"] or mode != context["mode"] or
                (link["context_id"] != context_id if link else Path(legacy_workspace) != Path(context["workspace"]))):
                raise StateCommandError("context_mismatch", "Lượt không thuộc ngữ cảnh đã chọn")
            kind = None
            if gate_id is not None:
                gates = conn.execute(
                    "SELECT r.response FROM operations o JOIN receipts r USING(operation_id) "
                    "WHERE o.run_id=? AND r.run_id=? AND o.kind='gate' AND o.gate_execution_id=?",
                    (run_id, run_id, gate_id),
                )
                records = [json.loads(row["response"]) for row in gates]
                if self._table_exists(conn, "spec_imports"):
                    row = conn.execute("SELECT document FROM spec_imports WHERE run_id=?", (run_id,)).fetchone()
                    if row:
                        record = json.loads(row["document"])
                        if record["gate_execution_id"] == gate_id:
                            records.extend(record["receipts"])
                for receipt in records:
                    if evidence_id == receipt.get("log_evidence_id") and evidence_id in receipt["evidence_ids"]:
                        kind = "gate_log"
                    elif evidence_id == receipt.get("output_evidence_id"):
                        kind = "gate_input"
                    elif evidence_id == config_digest(receipt):
                        kind = "gate_result"
                    elif receipt.get("evidence_ids", [])[-1:] == [evidence_id]:
                        kind = "gate_result"
                    if kind:
                        break
            elif attempt_id is not None:
                rows = conn.execute(
                    "SELECT r.response FROM operations o JOIN receipts r USING(operation_id) "
                    "WHERE o.run_id=? AND r.run_id=? AND o.kind='session' AND o.attempt_id=?",
                    (run_id, run_id, attempt_id),
                )
                if any(json.loads(row["response"]).get("output_evidence_id") == evidence_id for row in rows):
                    kind = "attempt_output"
            if kind is None:
                raise StateCommandError("evidence_unavailable", "Bằng chứng thiếu, sai quan hệ hoặc không được phép hiển thị")
            row = conn.execute(
                "SELECT sha256, length(content) AS size, CASE WHEN length(content)<=? THEN content END AS data "
                "FROM evidence WHERE run_id=? AND evidence_id=? AND path IS NULL", (limit, run_id, evidence_id),
            ).fetchone()
            if row is None or row["data"] is None or sha256(row["data"]).hexdigest() != row["sha256"]:
                raise StateCommandError("evidence_unavailable", "Bằng chứng vượt giới hạn, đã đổi hoặc không thể hiển thị")
            try:
                text = row["data"].decode("utf-8")
            except UnicodeError as exc:
                raise StateCommandError("evidence_unavailable", "Bằng chứng không đọc được dưới dạng UTF-8") from exc
            return {"schema_version": 2, "run_id": run_id, "context_id": context_id, "evidence_id": evidence_id,
                    "gate_execution_id": gate_id, "attempt_id": attempt_id, "kind": kind,
                    "sha256": row["sha256"], "size_bytes": row["size"], "text": text}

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
        if kind in ("gate_dispatch", "retry_ready", "step_ready", "completed"):
            self._require_running(conn, run_id)
        if any(getattr(checkpoint, field) < previous[field]
               for field in ("retries", "active_ns", "cost_microunits")):
            raise StateConflict("Bộ đếm đã xác minh không được giảm")
        sequence = expected_sequence + 1
        self._append(conn, run_id, sequence, required_text(kind, "kind"),
                     checkpoint, details, evidence_ids)
        conn.execute("UPDATE runs SET sequence=? WHERE run_id=?", (sequence, run_id))
        if checkpoint.state in ("completed", "rejected", "handed_off"):
            conn.execute("UPDATE run_requests SET state=?, waiting_reason=NULL WHERE run_id=?",
                         (checkpoint.state, run_id))
            conn.execute("UPDATE run_navigation SET waiting_reason=NULL WHERE run_id=?", (run_id,))
            if self._table_exists(conn, "run_controls"):
                conn.execute("UPDATE run_controls SET stop_state=NULL, pause_checkpoint=NULL WHERE run_id=?", (run_id,))
        if kind not in ("active_usage", "cost_admission", "cost_usage", "session_liveness"):
            self._bump_observation(conn, run_id)
        return sequence

    @staticmethod
    def _bump_observation(conn: sqlite3.Connection, run_id: str) -> None:
        conn.execute("UPDATE run_navigation SET observation_revision=observation_revision+1 WHERE run_id=?", (run_id,))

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
            allocation = conn.execute("SELECT state FROM worktree_allocations WHERE run_id=?", (run_id,)).fetchone()
            if allocation is not None and allocation["state"] != "ready":
                raise StateConflict("Worktree của lượt chưa được xác minh")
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
            settings = self._scheduler_settings(conn)
            limit = settings["max_sessions"] if settings is not None else None
            if limit is not None and self._held_slots(conn) >= limit:
                self._set_slot_wait(conn, run_id, True)
            else:
                conn.execute("INSERT INTO attempts VALUES (?, ?, ?, ?, 'launch_pending', NULL, NULL, NULL)",
                             (operation.attempt_id, run_id, step_id, ordinal))
                self._reserve(conn, operation, "session", request, None)
                if limit is not None:
                    self._hold_slot(conn, operation)
                if retry:
                    conn.execute("INSERT INTO retry_reservations VALUES (?)", (operation.operation_id,))
                self._set_slot_wait(conn, run_id, False)
                self._advance(conn, run_id, expected_sequence,
                              replace(checkpoint, state="launch_pending", attempt_id=operation.attempt_id),
                              "session_intent", {**asdict(operation), "retry_reserved": retry}, evidence_ids)
                return operation
        raise SessionCapacity("max_sessions")

    def _set_slot_wait(self, conn: sqlite3.Connection, run_id: str, waiting: bool) -> None:
        reason = "max_sessions" if waiting else None
        changed = conn.execute("UPDATE run_navigation SET waiting_reason=? WHERE run_id=? AND waiting_reason IS NOT ?",
                               (reason, run_id, reason)).rowcount
        conn.execute("UPDATE run_requests SET state=?, waiting_reason=? WHERE run_id=?",
                     ("waiting_for_slot" if waiting else "active", reason, run_id))
        if changed:
            self._bump_observation(conn, run_id)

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
            self._require_running(conn, run_id)
            checkpoint = self._checkpoint(self._current(conn, run_id))
            if checkpoint.state != "gate_pending" or self._current_review(conn, run_id):
                raise StateConflict("Checkpoint không cho phép mở điểm duyệt")
            conn.execute("INSERT INTO review_targets VALUES (?, ?)", (run_id, canonical_json(target)))
            checkpoint = replace(checkpoint, state="awaiting_review", step_id=target["step_id"])
            self._advance(conn, run_id, sequence, checkpoint, "review_opened", target, evidence_ids)

    def _consume_review(self, conn: sqlite3.Connection, run_id: str, request: dict,
                        status: str, gate_execution_id: str | None = None) -> dict:
        self._require_running(conn, run_id)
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
        self._require_running(conn, run_id)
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
            if self._table_exists(conn, "spec_imports"):
                row = conn.execute("SELECT document FROM spec_imports WHERE operation_id=?", (operation_id,)).fetchone()
                if row:
                    return json.loads(row["document"])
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
            imported = (conn.execute("SELECT document FROM spec_imports WHERE operation_id=?", (operation_id,)).fetchone()
                        if self._table_exists(conn, "spec_imports") else None)
            if imported:
                record = json.loads(imported["document"])
                if record["receipts"]:
                    if canonical_json(record["receipts"][0]) != encoded:
                        raise StateConflict("Biên nhận gate nhập spec đã thay đổi")
                    return record["event_sequence"]
                if any(response.get(key) != record[key] for key in ("run_id", "step_id", "attempt_id", "operation_id")):
                    raise StateConflict("Biên nhận gate nhập spec sai định danh")
                self._validate_gate_receipt({**record, "request": canonical_json(record["request"])}, response)
                run_id = record["run_id"]
                checkpoint = self._checkpoint(self._current(conn, run_id))
                sequence = self._advance(conn, run_id, expected_sequence, checkpoint, "gate_receipt",
                                         {"operation_id": operation_id, "receipt_id": receipt_id},
                                         (*response["evidence_ids"], *evidence_ids))
                record.update(is_open=False, receipts=[response], event_sequence=sequence)
                conn.execute("UPDATE spec_imports SET document=? WHERE operation_id=?",
                             (canonical_json(record), operation_id))
                return sequence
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
                if operation["kind"] == "session":
                    self._release_slot(conn, operation_id, run_id, response["state"], all_evidence)
                conn.execute("UPDATE operations SET is_open=0 WHERE operation_id=?", (operation_id,))
            return sequence

    def abandon_unopened_session(self, operation_id: str, expected_sequence: int, receipt: dict) -> None:
        """Đóng vĩnh viễn ý định chưa mở của lượt đã bàn giao.

        Bên đối chiếu giữ khóa lượt, xác minh kết luận từ supervisor và ghi biên
        nhận trước khi hủy. Biên nhận chưa mở thông thường vẫn cho phép phục hồi.
        """
        with self._transaction() as conn:
            operation = self._operation(conn, operation_id)
            run_id = operation["run_id"]
            latest = conn.execute(
                "SELECT response FROM receipts WHERE operation_id=? ORDER BY ordinal DESC LIMIT 1",
                (operation_id,),
            ).fetchone()
            if (operation["kind"] != "session" or operation["job_id"] is not None
                    or receipt.get("state") != "not_started" or latest is None
                    or canonical_json(receipt) != latest["response"]):
                raise StateConflict("Thiếu biên nhận xác minh ý định chưa từng mở")
            if not operation["is_open"]:
                return
            checkpoint = self._checkpoint(self._current(conn, run_id))
            if checkpoint.state != "handed_off" or checkpoint.attempt_id != operation["attempt_id"]:
                raise StateConflict("Chỉ hủy vĩnh viễn ý định hiện hành của lượt đã bàn giao")
            references = tuple(receipt["evidence_ids"])
            self._release_slot(conn, operation_id, run_id, "abandoned_unopened", references)
            conn.execute("UPDATE operations SET is_open=0 WHERE operation_id=?", (operation_id,))
            conn.execute("DELETE FROM retry_reservations WHERE operation_id=?", (operation_id,))
            self._advance(conn, run_id, expected_sequence, checkpoint, "session_intent_abandoned",
                          {"operation_id": operation_id, "receipt_id": receipt["receipt_id"]}, references)

    @staticmethod
    def _release_slot(conn: sqlite3.Connection, operation_id: str, run_id: str, reason: str,
                      evidence_ids: tuple[str, ...]) -> None:
        held = conn.execute("SELECT 1 FROM session_slots WHERE operation_id=? AND released_at IS NULL",
                            (operation_id,)).fetchone()
        if held is None:
            return
        if not evidence_ids:
            raise StateConflict("Trả slot yêu cầu bằng chứng phiên đã được xác minh")
        for reference in set(evidence_ids):
            row = conn.execute("SELECT sha256, path, content FROM evidence WHERE run_id=? AND evidence_id=?",
                               (run_id, reference)).fetchone()
            if row is None:
                raise StateConflict("Thiếu bằng chứng để trả slot phiên")
            if row["path"] is None:
                digest = sha256(row["content"]).hexdigest()
            else:
                with Path(row["path"]).open("rb") as stream:
                    digest = file_digest(stream, "sha256").hexdigest()
            if digest != row["sha256"]:
                raise StateConflict("Hash bằng chứng trả slot không khớp")
        conn.execute("UPDATE session_slots SET released_at=?, release_reason=? WHERE operation_id=?",
                     (datetime.now(UTC).isoformat(), reason, operation_id))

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
            if self._schema_version(conn) != 0:
                observation = conn.execute(
                    "SELECT mode, display_name, created_at, waiting_reason, observation_revision "
                    "FROM run_navigation WHERE run_id=?", (run_id,),
                ).fetchone()
                if observation is not None:
                    result.update(observation)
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
