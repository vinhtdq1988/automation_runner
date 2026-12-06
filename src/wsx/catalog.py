"""Danh mục theo ngữ cảnh và lịch sử lượt trong cùng kho SQLite."""

from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path, PurePosixPath
import sqlite3
import stat
import subprocess
from uuid import uuid4

from wsx.config import ConfigError, TaskConfig, _git, canonical_json, config_digest, relative_path
from wsx.progress import _has_decision
from wsx.reviews import ReviewInbox
from wsx.snapshots import SnapshotError, _inspect_scoped
from wsx.state import StateStore


RUN_STATES = (
    "waiting_for_slot", "launch_pending", "running", "gate_pending", "awaiting_review", "decision_pending",
    "completed", "rejected", "handed_off", "unknown", "stop_requested", "paused",
)


_SCHEMA = """
CREATE TABLE IF NOT EXISTS catalog_specs (
    spec_id TEXT PRIMARY KEY,
    context_id TEXT NOT NULL REFERENCES contexts(context_id),
    display_name TEXT NOT NULL,
    source_kind TEXT NOT NULL CHECK (source_kind IN ('existing', 'planned')),
    source_path TEXT NOT NULL,
    fingerprint TEXT,
    revision INTEGER NOT NULL DEFAULT 0,
    archived_at TEXT
);
CREATE INDEX IF NOT EXISTS catalog_specs_context ON catalog_specs(context_id);
CREATE TABLE IF NOT EXISTS catalog_tasks (
    task_ref_id TEXT PRIMARY KEY,
    spec_id TEXT NOT NULL REFERENCES catalog_specs(spec_id),
    display_name TEXT NOT NULL,
    task_path TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 0,
    archived_at TEXT,
    UNIQUE (spec_id, task_ref_id)
);
CREATE TABLE IF NOT EXISTS catalog_run_links (
    run_id TEXT PRIMARY KEY REFERENCES runs(run_id),
    spec_id TEXT NOT NULL REFERENCES catalog_specs(spec_id),
    task_ref_id TEXT,
    plan_id TEXT,
    input_identity TEXT NOT NULL,
    link_kind TEXT NOT NULL,
    linked_at TEXT NOT NULL,
    FOREIGN KEY (spec_id, task_ref_id) REFERENCES catalog_tasks(spec_id, task_ref_id)
);
CREATE INDEX IF NOT EXISTS catalog_runs_spec ON catalog_run_links(spec_id, task_ref_id);
CREATE TABLE IF NOT EXISTS execution_plans (
    plan_id TEXT PRIMARY KEY,
    spec_id TEXT NOT NULL,
    task_ref_id TEXT NOT NULL,
    input_digest TEXT NOT NULL,
    declaration TEXT NOT NULL,
    confirmed_at TEXT,
    FOREIGN KEY (spec_id, task_ref_id) REFERENCES catalog_tasks(spec_id, task_ref_id),
    UNIQUE (spec_id, task_ref_id, input_digest)
);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _entry(row: sqlite3.Row) -> dict:
    return {key: row[key] for key in row.keys() if key != "fingerprint"}


def _git_entry(repo: Path, commit: str, path: str) -> tuple[str, str] | None:
    line = _git(repo, "--literal-pathspecs", "ls-tree", "-z", commit, "--", path)
    if not line:
        return None
    metadata, _, name = line.removesuffix("\0").partition("\t")
    mode, _, oid = metadata.split()
    if name != path:
        raise ConfigError("Đường dẫn Git không khớp đầu vào kế hoạch")
    return mode, oid


def read_spec_source(repo: Path, commit: str, path: str) -> bytes:
    entry = _git_entry(repo, commit, path)
    if entry is None or entry[0] not in ("100644", "100755"):
        raise ConfigError("Nguồn đặc tả phải là tệp thường ở commit cơ sở")
    size = int(_git(repo, "cat-file", "-s", entry[1]))
    if size > 1024 * 1024:
        raise ConfigError("Nguồn đặc tả vượt giới hạn 1 MiB")
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")}
    try:
        return subprocess.run(
            ["git", "--no-replace-objects", "-C", str(repo), "cat-file", "blob", entry[1]],
            env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=10, check=True,
        ).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise ConfigError("Không đọc được nội dung nguồn tại commit cơ sở") from exc


class CatalogError(ValueError):
    def __init__(self, code: str, detail: str, **fields):
        super().__init__(detail)
        self.outcome = {"error": code, "detail": detail, **fields}


class Catalog:
    def __init__(self, store: StateStore, context: dict, load_task: Callable[[Path], TaskConfig]):
        self.store = store
        self.context = context
        self.repo = Path(context["repo"])
        self.load_task = load_task
        # Kho schema 2 đã tạo ở giai đoạn nền tảng cũng khởi tạo danh mục khi dùng lần đầu.
        with store._connect() as conn:
            if conn.execute("SELECT 1 FROM sqlite_schema WHERE name='execution_plans'").fetchone():
                return
        with store._transaction() as conn:
            for statement in _SCHEMA.split(";"):
                if statement.strip():
                    conn.execute(statement)

    def _spec(self, conn: sqlite3.Connection, spec_id: str) -> sqlite3.Row:
        row = conn.execute("SELECT * FROM catalog_specs WHERE spec_id=? AND context_id=?",
                           (spec_id, self.context["context_id"])).fetchone()
        if row is None:
            raise CatalogError("entry_not_found", "Không tìm thấy spec trong ngữ cảnh đã chọn")
        return row

    def _task(self, conn: sqlite3.Connection, task_ref_id: str) -> sqlite3.Row:
        row = conn.execute(
            "SELECT t.* FROM catalog_tasks t JOIN catalog_specs s USING(spec_id) "
            "WHERE t.task_ref_id=? AND s.context_id=?", (task_ref_id, self.context["context_id"]),
        ).fetchone()
        if row is None:
            raise CatalogError("entry_not_found", "Không tìm thấy tác vụ trong ngữ cảnh đã chọn")
        return row

    def _target(self, conn: sqlite3.Connection, data: dict) -> sqlite3.Row:
        if "task_ref_id" in data and data["action"] != "link_run":
            return self._task(conn, data["task_ref_id"])
        return self._spec(conn, data["spec_id"])

    def _inspect(self, name: str, *, planned: bool = False, task: bool = False) -> tuple[str, str | None, TaskConfig | None]:
        """Đọc được tệp thường trong repo và lấy dấu liên kết hiện hành."""
        relative_path(name, "task_path" if task else "source_path")
        path = self.repo / name
        try:
            for parent in (*reversed(path.parents), path):
                if parent != self.repo and not parent.is_relative_to(self.repo):
                    continue
                info = parent.lstat()
                if (stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) &
                        getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)):
                    return "access_denied", None, None
                if parent != path and not stat.S_ISDIR(info.st_mode):
                    return "access_denied", None, None
            if not stat.S_ISREG(info.st_mode):
                return "access_denied", None, None
            if planned:
                return "planned", None, None
            def digest(stream):
                return file_digest(stream, "sha256").hexdigest()

            fingerprint = _inspect_scoped(self.repo, name, digest)
            if not task:
                return "verified", fingerprint, None
            config = self.load_task(path)
            if (Path(config.repo) != self.repo or
                    (config.execution_profile == "fixture") != (self.context["mode"] == "sample")):
                return "access_denied", None, None
            if _inspect_scoped(self.repo, name, digest) != fingerprint:
                return "unknown", None, None
            return "verified", config_digest({"file_sha256": fingerprint, "config_sha256": config.digest}), config
        except FileNotFoundError:
            return ("planned" if planned else "missing"), None, None
        except PermissionError:
            return "access_denied", None, None
        except SnapshotError as exc:
            if isinstance(exc.__cause__, PermissionError):
                return "access_denied", None, None
            if isinstance(exc.__cause__, FileNotFoundError):
                return "missing", None, None
            return "unknown", None, None
        except (OSError, RuntimeError, ValueError):
            return "unknown", None, None

    def _fingerprint(self, path: str, *, planned: bool = False, task: bool = False) -> str | None:
        state, digest, _ = self._inspect(path, planned=planned, task=task)
        if state not in ("verified", "planned"):
            raise CatalogError(
                "access_denied" if state == "access_denied" else "source_unverified",
                "Cần chọn đường dẫn có thể xác minh trong repo", path=path, link_status=state,
            )
        return digest

    def _save_spec(self, conn: sqlite3.Connection, data: dict, old: sqlite3.Row | None) -> dict:
        name = data.get("display_name", old["display_name"] if old else None)
        kind = data.get("source_kind", old["source_kind"] if old else None)
        path = data.get("source_path", old["source_path"] if old else None)
        digest = old["fingerprint"] if old and not {"source_kind", "source_path"} & data.keys() else (
            self._fingerprint(path, planned=kind == "planned")
        )
        if old is None:
            row = conn.execute(
                "INSERT INTO catalog_specs (spec_id, context_id, display_name, source_kind, source_path, fingerprint) "
                "VALUES (?, ?, ?, ?, ?, ?) RETURNING *",
                (uuid4().hex, self.context["context_id"], name, kind, path, digest),
            ).fetchone()
        else:
            row = conn.execute(
                "UPDATE catalog_specs SET display_name=?, source_kind=?, source_path=?, fingerprint=?, "
                "revision=revision+1 WHERE spec_id=? RETURNING *",
                (name, kind, path, digest, old["spec_id"]),
            ).fetchone()
        return _entry(row)

    def _save_task(self, conn: sqlite3.Connection, data: dict, old: sqlite3.Row | None) -> dict:
        parent = self._spec(conn, old["spec_id"] if old else data["spec_id"])
        if old is None and parent["archived_at"] is not None:
            raise CatalogError("entry_archived", "Cần khôi phục spec trước khi thêm tác vụ")
        name = data.get("display_name", old["display_name"] if old else None)
        path = data.get("task_path", old["task_path"] if old else None)
        digest = self._fingerprint(path, task=True) if "task_path" in data else old["fingerprint"]
        if old is None:
            row = conn.execute(
                "INSERT INTO catalog_tasks (task_ref_id, spec_id, display_name, task_path, fingerprint) "
                "VALUES (?, ?, ?, ?, ?) RETURNING *", (uuid4().hex, parent["spec_id"], name, path, digest),
            ).fetchone()
        else:
            row = conn.execute(
                "UPDATE catalog_tasks SET display_name=?, task_path=?, fingerprint=?, revision=revision+1 "
                "WHERE task_ref_id=? RETURNING *", (name, path, digest, old["task_ref_id"]),
            ).fetchone()
        return _entry(row)

    def _terminal(self, conn: sqlite3.Connection, run_id: str) -> bool:
        try:
            state = self.store._checkpoint(self.store._current(conn, run_id)).state
            if state == "handed_off":
                if not conn.execute("SELECT 1 FROM events WHERE run_id=? AND kind='handoff'", (run_id,)).fetchone():
                    return False
                if ReviewInbox(self.store)._resume_target(conn, run_id):
                    return False
            elif state not in ("completed", "rejected"):
                return False
            return not conn.execute(
                "SELECT 1 FROM operations WHERE run_id=? AND is_open=1 "
                "UNION ALL SELECT 1 FROM session_slots WHERE run_id=? AND released_at IS NULL LIMIT 1",
                (run_id, run_id),
            ).fetchone()
        except (KeyError, TypeError, ValueError):
            return False

    def _archive(self, conn: sqlite3.Connection, old: sqlite3.Row, *, restore: bool) -> dict:
        task = "task_ref_id" in old.keys()
        key = "task_ref_id" if task else "spec_id"
        target = old[key]
        if restore and task and self._spec(conn, old["spec_id"])["archived_at"] is not None:
            raise CatalogError("parent_archived", "Cần khôi phục spec cha trước khi khôi phục tác vụ")
        archived = old["archived_at"] is not None
        if (restore and not archived) or (not restore and archived):
            return _entry(old)
        if not restore:
            linked = conn.execute(f"SELECT run_id FROM catalog_run_links WHERE {key}=? ORDER BY run_id", (target,))
            blocking = [row["run_id"] for row in linked if not self._terminal(conn, row["run_id"])]
            if blocking:
                raise CatalogError("archive_blocked", "Mục còn lượt chưa kết thúc hoặc có thể tiếp tục",
                                   blocking_run_ids=blocking)
        table = "catalog_tasks" if task else "catalog_specs"
        row = conn.execute(f"UPDATE {table} SET archived_at=?, revision=revision+1 WHERE {key}=? RETURNING *",
                           (None if restore else _now(), target)).fetchone()
        return _entry(row)

    @staticmethod
    def _link_entry(row: sqlite3.Row | dict) -> dict:
        return {**dict(row), "input_identity": json.loads(row["input_identity"])}

    def _link_run(self, conn: sqlite3.Connection, spec: sqlite3.Row, data: dict) -> dict:
        run_id = data["run_id"]
        task_ref = data.get("task_ref_id")
        parent_id = spec["spec_id"]
        task = self._task(conn, task_ref) if task_ref else None
        if task and task["spec_id"] != parent_id:
            raise CatalogError("parent_mismatch", "Tác vụ không thuộc spec đã chọn")
        previous = conn.execute("SELECT * FROM catalog_run_links WHERE run_id=?", (run_id,)).fetchone()
        if previous:
            if (previous["spec_id"], previous["task_ref_id"]) != (parent_id, task_ref):
                raise CatalogError("run_link_conflict", "Lượt đã gắn với mục khác")
            return {"entity": self._link_entry(previous), "spec_revision": spec["revision"]}
        if spec["archived_at"] is not None or (task and task["archived_at"] is not None):
            raise CatalogError("entry_archived", "Cần khôi phục mục trước khi gắn lượt")
        row = conn.execute(
            "SELECT runs.task, run_requests.source_task, run_navigation.mode FROM runs "
            "LEFT JOIN run_requests USING(run_id) LEFT JOIN run_navigation USING(run_id) WHERE run_id=?", (run_id,),
        ).fetchone()
        if row is None:
            raise CatalogError("run_unverified", "Không xác minh được lượt trong kho hiện tại")
        source = TaskConfig.from_dict(json.loads(row["source_task"] or row["task"]))
        mode = "sample" if source.execution_profile == "fixture" else "real"
        feature_spec = f"{source.feature_dir}/spec.md"
        if (Path(source.repo) != self.repo or Path(source.worktree) != Path(self.context["workspace"]) or
                mode != self.context["mode"] or row["mode"] not in (None, mode) or spec["source_path"] != feature_spec):
            raise CatalogError("run_unverified", "Ngữ cảnh hoặc vị trí spec khác đầu vào gốc của lượt")
        digest = self._fingerprint(feature_spec, planned=spec["source_kind"] == "planned")
        if spec["source_kind"] == "existing":
            try:
                tree = _git(self.repo, "--literal-pathspecs", "ls-tree", source.base_commit, "--", feature_spec)
                mode_and_blob = tree.split("\t", 1)[0].split()
                blob = _git(self.repo, "hash-object", "--no-filters", "--", feature_spec)
                if mode_and_blob not in (["100644", "blob", blob], ["100755", "blob", blob]):
                    raise ConfigError("Tệp không khớp commit")
            except ConfigError as exc:
                raise CatalogError("run_unverified", "Tệp spec hiện tại không khớp commit gốc của lượt") from exc
            if digest != spec["fingerprint"] or digest != self._fingerprint(feature_spec):
                raise CatalogError("source_unverified", "Cần xác minh lại liên kết spec đã thay đổi")
        if task:
            status, fingerprint, config = self._inspect(task["task_path"], task=True)
            if status != "verified" or fingerprint != task["fingerprint"] or config.digest != source.digest:
                raise CatalogError("run_unverified", "Cấu hình tác vụ không khớp đầu vào gốc đã lưu")
        identity = {"repo": source.repo, "base_commit": source.base_commit, "config_sha256": source.digest,
                    "feature_dir": source.feature_dir, "source_path": feature_spec, "source_sha256": digest}
        link = conn.execute(
            "INSERT INTO catalog_run_links (run_id, spec_id, task_ref_id, input_identity, link_kind, linked_at) "
            "VALUES (?, ?, ?, ?, 'legacy', ?) RETURNING *",
            (run_id, parent_id, task_ref, canonical_json(identity), _now()),
        ).fetchone()
        conn.execute("UPDATE catalog_specs SET revision=revision+1 WHERE spec_id=?", (parent_id,))
        return {"entity": self._link_entry(link), "spec_revision": spec["revision"] + 1}

    def update(self, data: dict) -> dict:
        action = data["action"]
        context_id = self.context["context_id"]
        expected = data.get("expected_revision")

        def apply(conn):
            try:
                old = self._target(conn, data) if expected is not None else None
                if action == "link_run":
                    outcome = {"entity_kind": "run_link", **self._link_run(conn, old, data)}
                elif action in ("add_spec", "update_spec"):
                    outcome = {"entity_kind": "spec", "entity": self._save_spec(conn, data, old)}
                elif action in ("add_task", "update_task"):
                    outcome = {"entity_kind": "task", "entity": self._save_task(conn, data, old)}
                else:
                    kind = "task" if "task_ref_id" in data else "spec"
                    outcome = {"entity_kind": kind, "entity": self._archive(conn, old, restore=action == "restore")}
            except CatalogError as exc:
                return exc.outcome
            return {"schema_version": 2, "request_id": data["request_id"], "context_id": context_id, **outcome}

        outcome, _ = self.store.apply_write_request(
            data["request_id"], context_id, action, data, apply=apply, expected_revision=expected,
            read_revision=(lambda conn: self._target(conn, data)["revision"]) if expected is not None else None,
            stale_outcome=lambda revision: {"error": "stale_revision", "detail": "Mục đã thay đổi, cần tải lại",
                                            "current_revision": revision},
        )
        return outcome

    def _plan_row(self, conn, plan_id: str) -> sqlite3.Row:
        row = conn.execute(
            "SELECT p.* FROM execution_plans p JOIN catalog_specs s USING(spec_id) "
            "WHERE p.plan_id=? AND s.context_id=?", (plan_id, self.context["context_id"]),
        ).fetchone()
        if row is None:
            raise CatalogError("plan_not_found", "Không tìm thấy kế hoạch trong ngữ cảnh đã chọn")
        return row

    def _plan_inputs(self, conn, spec_id: str, task_ref_id: str, resolve: Callable) -> tuple[dict, list, object, dict, Path]:
        spec = self._spec(conn, spec_id)
        item = self._task(conn, task_ref_id)
        if item["spec_id"] != spec_id:
            raise CatalogError("entry_not_found", "Tác vụ không thuộc spec đã chọn")
        path = self.repo / item["task_path"]
        status, fingerprint, task = self._inspect(item["task_path"], task=True)
        if status != "verified" or task is None:
            raise CatalogError("source_unverified", "Không xác minh được cấu hình tác vụ", path=item["task_path"])
        try:
            runner, approval = resolve(path)
        except (OSError, ValueError) as exc:
            raise CatalogError("access_denied", str(exc), path=item["task_path"]) from exc
        if runner.task.digest != task.digest:
            raise CatalogError("plan_outdated", "Cấu hình tác vụ đổi trong khi lập kế hoạch")
        policy = runner.workflow.planning
        if policy is None:
            raise CatalogError("plan_unavailable", "Adapter chưa khai báo chính sách xem trước")
        steps = runner.workflow.preview(spec["source_kind"])
        paths = [path for step in runner.workflow.steps if step.step_id in policy.document_steps
                 for path in step.outputs]
        dest_spec = runner.workflow.steps[0].outputs[0]
        source = {"kind": spec["source_kind"], "path": spec["source_path"], "commit": None, "sha256": None}
        blockers = []

        def block(code, detail, path=None):
            blockers.append({"code": code, "detail": detail, "path": path})

        if spec["archived_at"] or item["archived_at"]:
            block("entry_archived", "Khôi phục spec và tác vụ trước khi xác nhận.")
        if source["kind"] == "planned":
            if source["path"] != dest_spec:
                block("source_unverified", "Vị trí spec dự kiến phải khớp đích tác vụ.", source["path"])
        else:
            try:
                contents = read_spec_source(self.repo, task.base_commit, source["path"])
                local_status, local_hash, _ = self._inspect(source["path"])
                if local_status != "verified" or local_hash != sha256(contents).hexdigest():
                    raise ConfigError("Nguồn phải khớp tệp đọc được ở commit cơ sở")
                source.update(commit=task.base_commit, sha256=local_hash)
            except ConfigError as exc:
                block("source_unverified", str(exc), source["path"])

        for target in paths:
            parents = reversed(PurePosixPath(target).parents)
            obstructed = any(
                entry is not None and entry[0] != "040000"
                for parent in parents if parent != PurePosixPath(".")
                for entry in [_git_entry(self.repo, task.base_commit, parent.as_posix())]
            )
            entry = _git_entry(self.repo, task.base_commit, target)
            same_source = target == dest_spec == source["path"] and source["sha256"] is not None
            if obstructed or (entry is not None and not same_source):
                block("destination_conflict", "Chọn cấu hình tác vụ có đích mới, rồi lập và xác nhận lại kế hoạch.",
                      target)
        settings = self.store._scheduler_settings(conn)
        if settings is None or settings["max_sessions"] is None:
            block("scheduler_unavailable", "Cấu hình điều phối trước khi xác nhận kế hoạch.")
        limits = asdict(task.limits)
        inputs = {"repo": task.repo, "task_path": item["task_path"], "task_fingerprint": fingerprint,
                  "config_sha256": task.digest, "feature_dir": task.feature_dir,
                  "source_path": source["path"], "source_sha256": source["sha256"],
                  "base_commit": task.base_commit, "approval": approval,
                  "workflow_sha256": runner.workflow.workflow_sha256, "adapter_version": runner.workflow.adapter_version,
                  "worktree_policy": {"kind": "detached-per-run", "root": settings["worktree_root"] if settings else None}}
        preview = {"source": source, "destination": {"feature_dir": task.feature_dir, "paths": paths},
                   "steps": steps, "limits": limits, "inputs": inputs}
        return preview, blockers, runner, approval, path

    def _plan_result(self, conn, row, resolve: Callable) -> dict:
        saved = json.loads(row["declaration"])
        try:
            preview, blockers, _, _, _ = self._plan_inputs(conn, row["spec_id"], row["task_ref_id"], resolve)
            changed = [key for key in saved if key in preview and canonical_json(saved[key]) != canonical_json(preview[key])]
        except CatalogError as exc:
            blockers = [{"code": exc.outcome["error"], "detail": str(exc), "path": exc.outcome.get("path")}]
            changed = ["inputs"]
        if changed:
            blockers.append({"code": "plan_outdated", "detail": "Đầu vào đã thay đổi: " + ", ".join(changed),
                             "path": None})
        confirmed = row["confirmed_at"]
        return {**saved, "confirmed_at": confirmed, "blockers": blockers,
                "state": "outdated" if changed else "confirmed" if confirmed else "draft",
                "ready_to_run": bool(confirmed and not blockers)}

    def plan(self, resolve: Callable, *, plan_id: str | None = None, spec_id: str | None = None,
             task_ref_id: str | None = None) -> dict:
        with self.store._transaction(write=plan_id is None) as conn:
            if plan_id is not None:
                return self._plan_result(conn, self._plan_row(conn, plan_id), resolve)
            preview, blockers, _, _, _ = self._plan_inputs(conn, spec_id, task_ref_id, resolve)
            digest = config_digest(preview)
            draft = {"schema_version": 2, "context_id": self.context["context_id"], "plan_id": uuid4().hex,
                     "spec_id": spec_id, "task_ref_id": task_ref_id, "input_digest": digest,
                     "created_at": _now(), **preview}
            conn.execute(
                "INSERT INTO execution_plans VALUES (?, ?, ?, ?, ?, NULL) "
                "ON CONFLICT(spec_id, task_ref_id, input_digest) DO NOTHING",
                (draft["plan_id"], spec_id, task_ref_id, digest, canonical_json(draft)),
            )
            row = conn.execute("SELECT * FROM execution_plans WHERE spec_id=? AND task_ref_id=? AND input_digest=?",
                               (spec_id, task_ref_id, digest)).fetchone()
            confirmed = row["confirmed_at"]
            return {**json.loads(row["declaration"]), "confirmed_at": confirmed, "blockers": blockers,
                    "state": "confirmed" if confirmed else "draft", "ready_to_run": bool(confirmed and not blockers)}

    @staticmethod
    def require_valid_plan(result: dict) -> None:
        if not result["blockers"]:
            return
        blocker = next((item for item in result["blockers"] if item["code"] == "destination_conflict"),
                       result["blockers"][-1])
        fields = {"path": blocker["path"]} if blocker["path"] is not None else {}
        raise CatalogError(blocker["code"], blocker["detail"], **fields)

    def confirm_plan(self, plan_id: str, digest: str, request_id: str, resolve: Callable) -> dict:
        context_id = self.context["context_id"]

        def apply(conn):
            try:
                row = self._plan_row(conn, plan_id)
                if digest != row["input_digest"]:
                    raise CatalogError("plan_outdated", "Dấu xác nhận không khớp kế hoạch đã lưu")
                result = self._plan_result(conn, row, resolve)
                self.require_valid_plan(result)
                confirmed = result["confirmed_at"] or _now()
                conn.execute("UPDATE execution_plans SET confirmed_at=? WHERE plan_id=?", (confirmed, plan_id))
                return {**result, "confirmed_at": confirmed, "state": "confirmed", "ready_to_run": True}
            except CatalogError as exc:
                return exc.outcome

        outcome, _ = self.store.apply_write_request(
            request_id, context_id, "confirm-plan", {"plan_id": plan_id, "digest": digest}, apply=apply,
        )
        return outcome

    def enqueue_plan(self, plan_id: str, request_id: str, resolve: Callable, accept: Callable) -> dict:
        context_id = self.context["context_id"]

        def apply(conn):
            try:
                row = self._plan_row(conn, plan_id)
                if row["confirmed_at"] is None:
                    raise CatalogError("plan_unconfirmed", "Cần xác nhận kế hoạch trước khi tiếp nhận lượt")
                preview, blockers, runner, approval, path = self._plan_inputs(
                    conn, row["spec_id"], row["task_ref_id"], resolve,
                )
                self.require_valid_plan({"blockers": blockers})
                if config_digest(preview) != row["input_digest"]:
                    raise CatalogError("plan_outdated", "Đầu vào đã đổi. Lập và xác nhận lại kế hoạch.")
            except CatalogError as exc:
                return exc.outcome
            accepted = accept(conn, runner, path, approval)
            conn.execute(
                "INSERT INTO catalog_run_links (run_id, spec_id, task_ref_id, plan_id, input_identity, "
                "link_kind, linked_at) VALUES (?, ?, ?, ?, ?, 'confirmed_plan', ?)",
                (accepted["run_id"], row["spec_id"], row["task_ref_id"], plan_id,
                 canonical_json(preview["inputs"]), _now()),
            )
            return {**accepted, "schema_version": 2, "context_id": context_id, "plan_id": plan_id}

        outcome, _ = self.store.apply_write_request(
            request_id, context_id, "enqueue-plan", {"plan_id": plan_id}, apply=apply,
        )
        return outcome

    def _run_state(self, conn: sqlite3.Connection, run_id: str) -> str:
        control = self.store._run_control(conn, run_id)
        if control and control["stop_state"]:
            return control["stop_state"]
        checkpoint = json.loads(self.store._current(conn, run_id)["checkpoint"])
        state = checkpoint["state"]
        target = self.store._current_review(conn, run_id)
        if target and _has_decision(conn, run_id, target):
            return "decision_pending"
        if state == "ready":
            request = conn.execute(
                "SELECT run_requests.state, run_navigation.waiting_reason FROM run_requests "
                "JOIN run_navigation USING(run_id) WHERE run_id=?", (run_id,),
            ).fetchone()
            if request and request["waiting_reason"] == "max_sessions":
                return "waiting_for_slot"
            return "launch_pending" if request and request["state"] == "launch_pending" else "unknown"
        if state in ("gate_pending", "running"):
            operation = conn.execute(
                "SELECT is_open, (SELECT response FROM receipts WHERE operation_id=operations.operation_id "
                "ORDER BY ordinal DESC LIMIT 1) AS receipt FROM operations JOIN attempts USING(attempt_id) "
                "WHERE operations.run_id=? AND attempt_id=? AND kind=? ORDER BY operations.rowid DESC LIMIT 1",
                (run_id, checkpoint["attempt_id"], "gate" if state == "gate_pending" else "session"),
            ).fetchone()
            if not operation:
                return "unknown"
            if state == "gate_pending":
                return state if operation["is_open"] and not operation["receipt"] else "unknown"
            if not operation["receipt"] or json.loads(operation["receipt"])["state"] != "running":
                return "unknown"
        return state if state in RUN_STATES else "unknown"

    def list(self, *, query: str = "", run_state: str | None = None, archived: bool = False) -> dict:
        ctx = self.context["context_id"]
        needle = query.strip().casefold()

        def matches(*values: str) -> bool:
            return any(needle in value.casefold() for value in values)

        def status(row, path, *, planned=False, task=False):
            state, digest, _ = self._inspect(row[path], planned=planned, task=task)
            return "unknown" if state == "verified" and digest != row["fingerprint"] else state

        entries = []
        with self.store._transaction(write=False) as conn:
            for spec in conn.execute("SELECT * FROM catalog_specs WHERE context_id=? ORDER BY display_name, spec_id",
                                     (ctx,)):
                spec_id = spec["spec_id"]
                if not archived and spec["archived_at"] is not None:
                    continue
                spec_match = matches(spec_id, spec["display_name"])
                all_tasks = conn.execute(
                    "SELECT * FROM catalog_tasks WHERE spec_id=? ORDER BY display_name, task_ref_id", (spec_id,),
                )
                tasks = [task for task in all_tasks
                         if spec["archived_at"] is not None or (task["archived_at"] is not None) == archived]
                if archived and spec["archived_at"] is None and not tasks:
                    continue
                task_ids = {task["task_ref_id"] for task in tasks}
                task_matches = {task["task_ref_id"] for task in tasks if matches(task["task_ref_id"], task["display_name"])}
                runs = []
                matched = []
                for row in conn.execute(
                    "SELECT catalog_run_links.*, display_name FROM catalog_run_links "
                    "LEFT JOIN run_navigation USING(run_id) WHERE spec_id=? ORDER BY linked_at, run_id", (spec_id,),
                ):
                    link = dict(row)
                    label = link.pop("display_name") or ""
                    run_id, task_id = row["run_id"], row["task_ref_id"]
                    if task_id not in task_ids and (task_id is not None or (archived and spec["archived_at"] is None)):
                        continue
                    if not (spec_match or task_id in task_matches or matches(run_id, label)):
                        continue
                    try:
                        state = self._run_state(conn, run_id)
                    except (KeyError, TypeError, ValueError):
                        state = "unknown"
                    runs.append({**self._link_entry(link), "state": state})
                    if run_state is None or state == run_state:
                        matched.append(run_id)
                if (not spec_match and not task_matches and not matched) or (run_state is not None and not matched):
                    continue
                matched_ids = set(matched)
                visible_tasks = {run["task_ref_id"] for run in runs if run["run_id"] in matched_ids}
                if run_state is None:
                    visible_tasks.update(task_ids if spec_match else task_matches)
                entries.append((spec, [task for task in tasks if task["task_ref_id"] in visible_tasks], runs, matched))
        items = [{
            "spec": _entry(spec),
            "tasks": [{**_entry(task), "link_status": status(task, "task_path", task=True)} for task in tasks],
            "run_links": runs, "matched_run_ids": matched,
            "source_status": status(spec, "source_path", planned=spec["source_kind"] == "planned"),
        } for spec, tasks, runs, matched in entries]
        return {"schema_version": 2, "context_id": ctx, "items": items}
