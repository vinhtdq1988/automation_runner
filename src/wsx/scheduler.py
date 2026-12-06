"""Tiếp nhận yêu cầu và điều phối worker trên host của runner."""

from collections.abc import Callable
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import re
import signal
import sqlite3
import subprocess
import sys
from time import monotonic, sleep
import unicodedata
from uuid import UUID

from wsx.config import (
    ConfigError, TaskConfig, _git, derive_effective_task, git_common_dir, validate_worktree_root,
)
from wsx.handoff import HandoffReason, write_handoff
from wsx.limits import BudgetStop, UsageLedger
from wsx.recovery import Recovery
from wsx.run_lock import RunBusy, dispatcher_lock, run_control_lock, run_lock
from wsx.state import StateConflict, StateStore, StopRequested
from wsx.supervisor import SupervisorUnverified


def settings(store: StateStore) -> dict:
    result = store.read_scheduler_settings()
    if result is None or result["max_sessions"] is None:
        raise ConfigError("Kho chưa cấu hình điều phối")
    return result


def accept(store: StateStore, runner, task_path: Path, request_id: str, approval: dict, *,
           connection: sqlite3.Connection | None = None) -> dict:
    request_id = str(UUID(request_id))
    task = runner.task
    name = " ".join(task.task_id.split()) or " ".join(task_path.stem.split()) or "Lượt"
    slug = unicodedata.normalize("NFKD", name.lower().replace("đ", "d"))
    slug = "".join(char for char in slug if not unicodedata.combining(char))
    slug = re.sub(r"[^a-z0-9]+", "-", slug).strip("-")[:48].rstrip("-") or "luot"

    def choose(exists: Callable[[str], bool]) -> str:
        ordinal = 1
        while exists(f"{slug}-{ordinal:02d}"):
            ordinal += 1
        return f"{slug}-{ordinal:02d}"

    return store.accept_run(
        request_id, task, runner.workflow, choose_run_id=choose, display_name=name,
        mode="sample" if task.execution_profile == "fixture" else "real",
        approval=approval, common_dir=git_common_dir(Path(task.repo)),
        allowed_invocations=runner.allowed_invocations, gate_versions=runner.gate_versions, connection=connection,
    )


def _checkout_options(repo: Path) -> list[str]:
    options = ["-c", f"core.hooksPath={os.devnull}", "-c", "core.fsmonitor=false",
               "-c", "submodule.recurse=false", "-c", "maintenance.auto=false"]
    for entry in _git(repo, "config", "--null", "--list").split("\0"):
        key = entry.partition("\n")[0]
        if key.startswith("filter."):
            if key.endswith((".smudge", ".process", ".clean")):
                options.extend(("-c", f"{key}="))
            elif key.endswith(".required"):
                options.extend(("-c", f"{key}=false"))
    return options


def effective_task(store: StateStore, request: dict, *, provision: bool = False) -> TaskConfig:
    run_id = request["run_id"]
    source = TaskConfig.from_dict(request["source_task"])
    allocation = store.read_worktree_allocation(run_id)
    if allocation is None or allocation["state"] not in ("pending", "ready"):
        raise StateConflict("Không có ý định cấp worktree hợp lệ")
    repo = Path(source.repo)
    common = git_common_dir(repo)
    root = validate_worktree_root(Path(settings(store)["worktree_root"]), store.path.parent,
                                  protected=(repo, Path(source.worktree), common))
    path = Path(allocation["expected_path"])
    if (allocation["repo"], allocation["common_dir"], allocation["base_commit"], path) != (
        source.repo, str(common), source.base_commit, root / run_id,
    ):
        raise StateConflict("Ý định cấp worktree không khớp repo và vị trí tin cậy")
    pending = allocation["state"] == "pending"
    if pending and not provision:
        raise StateConflict("Worktree của lượt chưa được cấp")
    options = _checkout_options(repo) if pending else []
    if pending and not os.path.lexists(path):
        entries = _git(repo, "worktree", "list", "--porcelain", "-z").split("\0")
        if any(entry.startswith("worktree ") and Path(entry[9:]) == path for entry in entries):
            raise StateConflict("Git còn đăng ký worktree dở dang của lượt")
        with run_control_lock(store.path.parent, run_id, timeout=5):
            store.require_running(run_id)
        _git(repo, *options, "worktree", "add", "--detach", "--", str(path), source.base_commit)
    task = derive_effective_task(source, state_dir=store.path.parent, worktree_root=root,
                                 expected_path=path, common_dir=common, activating=pending)
    if pending:
        if _git(path, *options, "status", "--porcelain", "--untracked-files=no", "--ignore-submodules=all"):
            raise StateConflict("Worktree còn tệp đã theo dõi bị thiếu hoặc khác commit cơ sở")
        store.record_worktree_ready(run_id, task)
    elif (task.digest != allocation["effective_sha256"]
          or task != TaskConfig.from_dict(allocation["effective_task"])
          or task.digest != store.read_run(run_id)["config_sha256"]):
        raise StateConflict("Cấu hình hiệu lực khác bản đã lưu")
    return task


def scheduler_status(store: StateStore) -> dict:
    config = settings(store)
    heartbeat = config["dispatcher_heartbeat_at"]
    received = datetime.fromisoformat(heartbeat) if heartbeat else None
    if received is not None and received.utcoffset() is None:
        raise ConfigError("Tín hiệu điều phối thiếu múi giờ")
    age = (datetime.now(UTC) - received).total_seconds() if received else None
    return {"schema_version": 1, "state_dir": config["state_dir"],
            "dispatch_ready": age is not None and 0 <= age <= 5}


def _handoff(store: StateStore, run_id: str, error: Exception) -> None:
    view = store.read_run(run_id)
    if view["checkpoint"]["state"] not in ("completed", "rejected", "handed_off"):
        explanation = str(error)
        write_handoff(store, run_id, view["sequence"], reason=HandoffReason.UNSAFE_TO_RETRY,
                      explanation=explanation, open_items=(explanation,),
                      rerun_risks=("Đối chiếu worktree, quyền và phiên hiện có trên host.",))


def run_worker(store: StateStore, request: dict, build: Callable):
    run_id = request["run_id"]
    with run_lock(store.path.parent, run_id):
        control = store.read_run_control(run_id)
        if control and control["stop_state"] == "paused":
            return
        try:
            if control and control["stop_state"] == "stop_requested" and _pause_before_checkout(store, request):
                return
            runner = build(request, provision=True)
        except StopRequested:
            try:
                if not _pause_before_checkout(store, request):
                    raise StateConflict("Cần đối chiếu lại ý định cấp worktree khi dừng")
            except (OSError, ValueError, StateConflict, KeyError) as exc:
                _handoff(store, run_id, exc)
            return
        except (OSError, ValueError, StateConflict, KeyError) as exc:
            _handoff(store, run_id, exc)
            return
        runner.run_admitted(run_id)


def _pause_before_checkout(store: StateStore, request: dict) -> bool:
    run_id = request["run_id"]
    allocation = store.read_worktree_allocation(run_id)
    if allocation is None or allocation["state"] != "pending":
        return False
    path = Path(allocation["expected_path"])
    if os.path.lexists(path):
        return False
    entries = _git(Path(allocation["repo"]), "worktree", "list", "--porcelain", "-z").split("\0")
    if any(entry.startswith("worktree ") and Path(entry[9:]) == path for entry in entries):
        raise StateConflict("Git còn đăng ký worktree dở dang của lượt đang dừng")
    view = store.read_run(run_id)
    if any(event["kind"] not in ("run_created", "run_paused") for event in store.history(run_id)):
        return False
    store.pause_run(run_id, view["sequence"], {
        "run_id": run_id, "checkpoint_version": 1, "step_id": view["checkpoint"]["step_id"],
        "source_step_id": None, "operation_refs": [], "review_refs": [], "evidence_ids": [],
        "usage": {"retries_used": 0, "active_seconds_used": 0, "cost_microunits_used": 0,
                  "currency": view["task"]["limits"]["currency"]}, "active_time_boundary": None,
    })
    return True


def _reconcile_startup(store: StateStore, requests: dict, build: Callable, legacy: Callable) -> None:
    held = {slot["run_id"] for slot in store.read_held_slots()}
    known = dict.fromkeys((*requests, *sorted(held)))
    for run_id in known:
        request = requests.get(run_id)
        control = store.read_run_control(run_id)
        if control and control["stop_state"]:
            continue
        allocation = store.read_worktree_allocation(run_id) if request else None
        if run_id not in held and (allocation is None or
                                   not os.path.lexists(allocation["expected_path"])):
            continue
        try:
            with run_lock(store.path.parent, run_id):
                try:
                    view = store.read_run(run_id)
                    state = view["checkpoint"]["state"]
                    if state in ("completed", "rejected", "handed_off") and run_id not in held:
                        continue
                    runner = (build(request, provision=True) if request is not None
                              else legacy(store, None, run_id))
                    if run_id in held:
                        Recovery(UsageLedger(store, run_id, clock=runner.clock), runner.supervisor).reconcile(
                            5, abandon_unopened=state == "handed_off",
                        )
                except (BudgetStop, SupervisorUnverified, OSError, ValueError, KeyError, StateConflict) as exc:
                    _handoff(store, run_id, exc)
        except RunBusy:
            # Tiến trình giữ khóa vẫn sở hữu ý định, mọi slot của nó vẫn được tính.
            continue


def _eligible(store: StateStore, workers: dict) -> list[dict]:
    eligible = []
    with store._transaction() as conn:
        limit = store._scheduler_settings(conn)["max_sessions"]
        full = store._held_slots(conn) >= limit
        launching = False
        rows = conn.execute(
            "SELECT run_requests.*, events.checkpoint FROM run_requests JOIN runs USING(run_id) "
            "JOIN events USING(run_id, sequence) ORDER BY accepted_order",
        )
        for row in rows:
            run_id = row["run_id"]
            checkpoint = json.loads(row["checkpoint"])
            if checkpoint["state"] in ("completed", "rejected", "handed_off"):
                continue
            control = store._run_control(conn, run_id)
            if control and control["stop_state"]:
                if control["stop_state"] == "stop_requested" and run_id not in workers:
                    eligible.append(dict(row))
                continue
            if row["state"] == "waiting_for_slot" or (row["state"] != "active" and checkpoint["attempt_id"] is None):
                if full:
                    store._set_slot_wait(conn, run_id, True)
                    continue
                if launching:
                    continue
                launching = True
            if run_id not in workers:
                eligible.append(dict(row))
        if store._table_exists(conn, "run_controls"):
            for row in conn.execute(
                "SELECT runs.run_id, events.checkpoint FROM run_controls JOIN runs USING(run_id) "
                "JOIN events USING(run_id, sequence) LEFT JOIN run_requests USING(run_id) "
                "WHERE run_requests.run_id IS NULL AND run_controls.stop_state IS NOT 'paused'",
            ):
                if row["run_id"] not in workers and json.loads(row["checkpoint"])["state"] not in (
                    "completed", "rejected", "handed_off",
                ):
                    eligible.append(dict(row))
    return eligible


def _spawn_worker(store: StateStore, run_id: str) -> subprocess.Popen:
    command = [sys.executable, "-I", "-m", "wsx.cli", "--state-dir", str(store.path.parent),
               "_worker", "--run", run_id]
    options = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
               if os.name == "nt" else {"start_new_session": True})
    return subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, **options)


def dispatch(store: StateStore, build: Callable, legacy: Callable) -> None:
    settings(store)
    workers: dict[str, subprocess.Popen] = {}
    stopped = False

    def stop(_signum, _frame):
        nonlocal stopped
        stopped = True

    with dispatcher_lock(store.path.parent) as lease:
        previous = signal.signal(signal.SIGTERM, stop)
        try:
            store.set_dispatcher_heartbeat(lease, None)
            requests = {item["run_id"]: item for item in store.read_run_requests()}
            _reconcile_startup(store, requests, build, legacy)
            heartbeat_due = 0.0
            while not stopped:
                if monotonic() >= heartbeat_due:
                    store.set_dispatcher_heartbeat(lease, datetime.now(UTC))
                    heartbeat_due = monotonic() + 1
                workers = {run_id: worker for run_id, worker in workers.items() if worker.poll() is None}
                for request in _eligible(store, workers):
                    run_id = request["run_id"]
                    try:
                        with run_lock(store.path.parent, run_id):
                            pass
                    except RunBusy:
                        continue
                    workers[run_id] = _spawn_worker(store, run_id)
                sleep(0.2)
        except KeyboardInterrupt:
            pass
        finally:
            signal.signal(signal.SIGTERM, previous)
            store.set_dispatcher_heartbeat(lease, None)
