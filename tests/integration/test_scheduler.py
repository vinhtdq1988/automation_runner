"""Kiểm thử hàng chờ, slot và phục hồi của CLI 005."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from threading import Event
from time import monotonic, sleep, time_ns
from uuid import uuid4

import pytest

from tests.fixtures.wsx_demo import FEATURE, create_demo, load_runner
from wsx.cli import _managed_runner, main
from wsx.limits import UsageLedger
from wsx.run_lock import dispatcher_lock, run_lock
from wsx.scheduler import effective_task, run_worker
from wsx.state import MaxSessionsBelowReserved, StateStore


def command(root: Path, *args) -> list[str]:
    return [sys.executable, "-m", "wsx.cli", "--state-dir", str(root / "state"), *map(str, args)]


def cli(root: Path, *args, code=0) -> dict:
    result = subprocess.run(command(root, *args), capture_output=True, text=True, timeout=45)
    assert result.returncode == code, (result.stdout, result.stderr)
    return json.loads(result.stdout.splitlines()[-1])


def configure(root: Path, max_sessions: int, *, code=0) -> dict:
    return cli(root, "configure-scheduler", "--max-sessions", max_sessions,
               "--worktree-root", root / "worktrees", code=code)


def enqueue(root: Path, request=None, task=None, *, code=0) -> dict:
    return cli(root, "enqueue", "--task", task or root / "task.json", "--request-id", request or uuid4(), code=code)


@pytest.fixture
def queue(tmp_path):
    root = tmp_path / "demo"
    create_demo(root, session_seconds=60)
    configure(root, 1)
    return root


def test_accept_and_replay_concurrently(queue):
    path = queue / "task.json"
    task = json.loads(path.read_bytes())
    task["task_id"] = "Cập nhật báo cáo"
    path.write_text(json.dumps(task), encoding="utf-8")
    request = uuid4()
    with ThreadPoolExecutor(max_workers=3) as clients:
        responses = list(clients.map(lambda key: enqueue(queue, key), (request, request, uuid4())))
    first, replay, other = responses
    assert first == replay == enqueue(queue, request)
    assert {first["run_id"], other["run_id"]} == {"cap-nhat-bao-cao-01", "cap-nhat-bao-cao-02"}
    assert first["display_name"] == "Cập nhật báo cáo"
    assert first["state"] == "accepted"
    assert first["state_dir"] == str(queue / "state")
    progress = cli(queue, "progress", "--run", first["run_id"])
    assert progress["state"] == "launch_pending"
    assert progress["worktree"] is None
    assert cli(queue, "scheduler-status")["dispatch_ready"] is False
    assert len(StateStore(queue / "state").read_run_requests()) == 2
    task["description"] += " khác"
    path.write_text(json.dumps(task), encoding="utf-8")
    assert "đầu vào khác" in enqueue(queue, request, code=2)["error"]


def wait_for(read, timeout=30):
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        if value := read():
            return value
        sleep(0.05)
    pytest.fail("Hết thời gian chờ trạng thái điều phối")


@contextmanager
def process(root, *args, stdout=subprocess.DEVNULL):
    with subprocess.Popen(command(root, *args), stdin=subprocess.DEVNULL,
                          stdout=stdout) as child:
        try:
            yield child
        finally:
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=15)


def finish_session_clock(store, run_id):
    def start_receipt():
        for slot in store.read_held_slots(run_id):
            path = store.path.parent / "fixture" / slot["operation_id"] / "start.json"
            if path.is_file():
                return path
        return None

    receipt = wait_for(start_receipt)
    # Fixture dùng mtime của biên nhận mở phiên để tính thời lượng mô phỏng.
    past = time_ns() - 61_000_000_000
    os.utime(receipt, ns=(past, past))


def reject_review(root, run_id):
    request = root / f"{run_id}-reject.json"
    cli(root, "request", "--run", run_id, "--action", "reject", "--reason", "Kết thúc ca kiểm thử",
        "--out", request)
    subprocess.run(["ssh-keygen", "-Y", "sign", "-n", "wsx-control", "-f", str(root / "owner_key"),
                    str(request)], check=True, capture_output=True)
    cli(root, "submit", "--request", request, "--signature", request.with_suffix(".json.sig"))


def legacy_schema(store, version):
    with sqlite3.connect(store.path, autocommit=False) as conn:
        conn.execute("DROP TABLE write_requests")
        conn.execute("DROP TABLE contexts")
        if version == 0:
            for table in ("session_slots", "worktree_allocations", "run_requests",
                          "run_navigation", "scheduler_settings"):
                conn.execute(f"DROP TABLE {table}")
        conn.execute(f"PRAGMA user_version={version}")


def schema_version(store):
    with store._connect() as conn:
        return store._schema_version(conn)


@pytest.mark.parametrize("version", [0, 1])
def test_migration_preserves_legacy_history_and_v1_commands(tmp_path, version):
    root = tmp_path / "demo"
    task = create_demo(root)
    store = StateStore(root / "state")
    assert schema_version(store) == 2
    if version == 1:
        configure(root, 1)
    run_id = "historical"

    def current_target():
        try:
            return store.current_review(run_id)
        except KeyError:
            return None

    with process(root, "start", "--task", task, "--run-id", run_id) as worker:
        target = wait_for(current_target)
        reject_review(root, run_id)
        assert worker.wait(timeout=40) == 3
    request_id = uuid4()
    accepted = enqueue(root, request_id) if version == 1 else None
    legacy_schema(store, version)
    progress = cli(root, "progress", "--run", run_id)
    snapshot_args = ("review-snapshot", "--run", run_id, "--target", target["target_id"],
                     "--version", target["version_digest"], "--historical")
    snapshot = cli(root, *snapshot_args)
    with store._connect() as conn:
        receipts = list(conn.execute("SELECT * FROM receipts ORDER BY rowid"))
        slots = list(conn.execute("SELECT * FROM session_slots ORDER BY rowid")) if version == 1 else []
    history = store.history(run_id)

    assert cli(root, "migrate-state", "--legacy-writers-stopped") == {
        "schema_version": 2, "state_dir": str(store.path.parent),
        "previous_store_schema_version": version, "store_schema_version": 2,
    }
    assert cli(root, "migrate-state", "--legacy-writers-stopped")["previous_store_schema_version"] == 2
    assert schema_version(store) == 2
    assert cli(root, "progress", "--run", run_id) == progress
    assert cli(root, *snapshot_args) == snapshot
    assert store.history(run_id) == history
    with store._connect() as conn:
        assert list(conn.execute("SELECT * FROM receipts ORDER BY rowid")) == receipts
        assert list(conn.execute("SELECT * FROM session_slots ORDER BY rowid")) == slots
    if accepted is None:
        cli(root, "configure-scheduler", "--max-sessions", 1,
            "--worktree-root", root / "worktrees", "--legacy-writers-stopped")
        accepted = enqueue(root, request_id)
    assert accepted["schema_version"] == 1
    assert enqueue(root, request_id) == accepted


@pytest.mark.parametrize("version", [0, 1])
def test_migration_rejects_missing_confirmation_and_rolls_back(tmp_path, monkeypatch, capsys, version):
    root = tmp_path / "demo"
    create_demo(root)
    store = StateStore(root / "state")
    legacy_schema(store, version)
    baseline = store.path.read_bytes()
    assert cli(root, "migrate-state", code=2)["error"] == "legacy_writers_not_confirmed"
    for args in (("configure-scheduler", "--max-sessions", 1, "--worktree-root", root / "worktrees"),
                 ("dispatch",), ("enqueue", "--task", root / "task.json", "--request-id", uuid4())):
        assert cli(root, *args, code=2)["error"] == "migration_required"
    assert store.path.read_bytes() == baseline

    upgrade = StateStore._upgrade_schema

    def interrupted(self, connection, previous, *, legacy):
        upgrade(self, connection, previous, legacy=legacy)
        raise sqlite3.OperationalError("Ngắt thử giao dịch nâng cấp")

    with monkeypatch.context() as patch:
        patch.setattr(StateStore, "_upgrade_schema", interrupted)
        assert main(command(root, "migrate-state", "--legacy-writers-stopped")[3:]) == 2
        assert json.loads(capsys.readouterr().out)["error"] == "migration_failed"
    assert schema_version(store) == version
    assert store.path.read_bytes() == baseline
    assert cli(root, "migrate-state", "--legacy-writers-stopped")["previous_store_schema_version"] == version


@pytest.mark.parametrize("version", [0, 1])
def test_migration_checks_dispatcher_worker_and_unverified_session(tmp_path, version):
    root = tmp_path / "demo"
    task = create_demo(root)
    store = StateStore(root / "state")
    run_id = "unverified"
    runner = load_runner(store, task, run_id)
    store.create_run(runner.task, runner.workflow, run_id=run_id,
                     allowed_invocations=runner.allowed_invocations, gate_versions=runner.gate_versions)
    if version == 1:
        configure(root, 1)
    view = store.read_run(run_id)
    store.reserve_session(run_id, view["sequence"], "specify", {})
    legacy_schema(store, version)
    baseline = store.path.read_bytes()

    args = ("migrate-state", "--legacy-writers-stopped")
    with dispatcher_lock(store.path.parent):
        assert cli(root, *args, code=2)["error"] == "state_busy"
    with run_lock(store.path.parent, run_id):
        assert cli(root, *args, code=2)["error"] == "state_busy"
    assert cli(root, *args, code=2)["error"] == "migration_reconciliation_required"
    assert schema_version(store) == version
    assert store.path.read_bytes() == baseline


def test_dispatch_moves_second_run_without_clients(queue):
    first = enqueue(queue)["run_id"]
    store = StateStore(queue / "state")
    with process(queue, "dispatch"):
        wait_for(lambda: cli(queue, "scheduler-status")["dispatch_ready"])
        wait_for(lambda: store.read_held_slots(first))
        second = enqueue(queue)["run_id"]
        waiting = cli(queue, "progress", "--run", second)
        assert (waiting["state"], waiting["waiting_reason"], waiting["current_step_id"]) == (
            "waiting_for_slot", "max_sessions", "specify",
        )
        assert not store.history(second, kind="session_intent")
        for run_id in (first, second):
            finish_session_clock(store, run_id)
            wait_for(lambda: store.current_review(run_id))
            reject_review(queue, run_id)
            wait_for(lambda: store.read_run(run_id)["checkpoint"]["state"] == "rejected")
            intent, = store.history(run_id, kind="session_intent")
            assert intent["details"]["step_id"] == "specify"
            allocation = store.read_worktree_allocation(run_id)
            assert allocation["state"] == "ready"
            assert allocation["expected_path"] == str(queue / "worktrees" / run_id)
            assert allocation["effective_sha256"] == store.read_run(run_id)["config_sha256"]
    with store._transaction(write=False) as conn:
        first_slot, second_slot = conn.execute("SELECT * FROM session_slots ORDER BY reserved_at")
    assert (first_slot["run_id"], second_slot["run_id"]) == (first, second)
    assert first_slot["released_at"] <= second_slot["reserved_at"]


def test_same_task_runs_in_two_worktrees_with_separate_evidence(tmp_path):
    root = tmp_path / "demo"
    task_path = create_demo(root, session_seconds=60)
    configure(root, 2)
    task = json.loads(task_path.read_bytes())
    task["task_id"] = "Cập nhật báo cáo"
    task_path.write_text(json.dumps(task), encoding="utf-8")
    with ThreadPoolExecutor(max_workers=2) as clients:
        accepted = list(clients.map(lambda request: enqueue(root, request), (uuid4(), uuid4())))
    first, second = sorted(item["run_id"] for item in accepted)
    assert (first, second) == ("cap-nhat-bao-cao-01", "cap-nhat-bao-cao-02")
    assert {item["display_name"] for item in accepted} == {"Cập nhật báo cáo"}
    store = StateStore(root / "state")
    output = f"{FEATURE}/spec.md"

    with process(root, "dispatch"):
        for run_id in (first, second):
            wait_for(lambda: store.read_run(run_id)["checkpoint"]["state"] == "running")
        assert {slot["run_id"] for slot in store.read_held_slots()} == {first, second}
        views = {run_id: cli(root, "progress", "--run", run_id) for run_id in (first, second)}
        worktrees = {run_id: Path(view["worktree"]) for run_id, view in views.items()}
        for run_id, view in views.items():
            assert view["state"] == "running"
            assert worktrees[run_id] == root / "worktrees" / run_id

        finish_session_clock(store, first)
        first_target = wait_for(lambda: store.current_review(first))
        assert (worktrees[first] / output).is_file()
        assert not (worktrees[second] / output).exists()
        assert {slot["run_id"] for slot in store.read_held_slots()} == {second}
        finish_session_clock(store, second)
        second_target = wait_for(lambda: store.current_review(second))
        assert first_target["target_id"] != second_target["target_id"]

        gate_ids = set()
        decision_ids = {}
        for run_id, other in ((first, second), (second, first)):
            intent, = store.history(run_id, kind="session_intent")
            operation = store.read_operation(intent["details"]["operation_id"])
            receipt, = (receipt for receipt in operation["receipts"] if receipt["state"] == "finished")
            output_id = receipt["output_evidence_id"]
            evidence = json.loads(store.read_evidence(run_id, output_id)["content"])
            assert evidence["run_id"] == run_id
            assert evidence["manifest"] == [{
                "path": output, "sha256": sha256((worktrees[run_id] / output).read_bytes()).hexdigest(),
            }]
            with pytest.raises(KeyError):
                store.read_evidence(other, output_id)

            view = cli(root, "progress", "--run", run_id)
            step = view["stages"][0]["steps"][0]
            attempt, = step["attempts"]
            check, = attempt["checks"]
            assert attempt["attempt_id"] == operation["attempt_id"]
            assert check["conclusion"] == "pass"
            assert check["gate_execution_id"] not in gate_ids
            gate_ids.add(check["gate_execution_id"])

            reject_review(root, run_id)
            wait_for(lambda: store.read_run(run_id)["checkpoint"]["state"] == "rejected")
            decision, = store.history(run_id, kind="review_decision")
            assert decision["details"]["run_id"] == run_id
            assert decision["details"]["target_id"] == view["target"]["target_id"]
            decision_ids[run_id] = decision["details"]["request_id"]
            assert store.read_run(run_id)["checkpoint"]["decision_ids"] == [decision_ids[run_id]]
            if run_id == first:
                assert store.current_review(second) == second_target
                assert not store.history(second, kind="review_decision")
        assert decision_ids[first] != decision_ids[second]


def test_start_and_resume_use_shared_slots_and_limit_update(tmp_path):
    root = tmp_path / "demo"
    task = create_demo(root, "bad-spec", session_seconds=60)
    configure(root, 1)
    store = StateStore(root / "state")
    resumed_id = enqueue(root)["run_id"]
    request, = store.read_run_requests()
    effective_task(store, request, provision=True)
    with process(root, "start", "--task", task, "--run-id", "start") as first:
        wait_for(lambda: store.read_held_slots("start"))
        with process(root, "resume", "--run", resumed_id) as resumed:
            wait_for(lambda: store.read_run(resumed_id).get("waiting_reason") == "max_sessions")
            assert not store.history(resumed_id, kind="session_intent")
            assert configure(root, 2)["max_sessions"] == 2
            # Hạ trần cạnh tranh với worker đang đợi cấp slot thứ hai.
            try:
                result = store.configure_scheduler(1, root / "worktrees")
            except MaxSessionsBelowReserved:
                assert store.read_scheduler_settings()["max_sessions"] == 2
                assert configure(root, 1, code=2)["error"] == "max_sessions_below_reserved"
            else:
                assert result["max_sessions"] == 1
                assert len(store.read_held_slots()) <= 1
            finish_session_clock(store, "start")
            finish_session_clock(store, resumed_id)
            assert first.wait(timeout=40) == resumed.wait(timeout=40) == 4
    assert configure(root, 1)["max_sessions"] == 1
    assert all(len(store.history(run_id, kind="session_intent")) == 1 for run_id in ("start", resumed_id))


@pytest.mark.parametrize("restart", [False, True])
def test_retry_waits_at_same_step_without_opening_an_attempt(tmp_path, restart):
    root = tmp_path / "demo"
    task_path = create_demo(root, "bad-spec", session_seconds=60)
    configure(root, 1)
    task = json.loads(task_path.read_bytes())
    task["limits"]["max_retries"] = 1
    task_path.write_text(json.dumps(task), encoding="utf-8")
    run_id = enqueue(root)["run_id"]
    task["limits"]["max_retries"] = 0
    task_path.write_text(json.dumps(task), encoding="utf-8")
    store = StateStore(root / "state")
    request, = store.read_run_requests()
    gate_entered, release_gate = Event(), Event()

    def build(request, *, provision=False):
        runner = _managed_runner(store, request, provision=provision)
        key = ("speckit-specify", "1")
        gate = runner.gates.gates[key]

        def delay_first(inputs, timeout):
            if not gate_entered.is_set():
                gate_entered.set()
                assert release_gate.wait(timeout=15)
            return gate(inputs, timeout)

        runner.gates.gates[key] = delay_first
        if restart:
            original_wait = runner.wait

            def interrupt_at_slot(seconds):
                if store.read_run(run_id).get("waiting_reason") == "max_sessions":
                    assert UsageLedger(store, run_id).pending_active() is None
                    raise SystemExit(73)
                original_wait(seconds)

            runner.wait = interrupt_at_slot
        return runner

    with ThreadPoolExecutor(max_workers=1) as pool:
        running = pool.submit(run_worker, store, request, build)
        finish_session_clock(store, run_id)
        assert gate_entered.wait(timeout=25)
        try:
            with process(root, "start", "--task", task_path, "--run-id", "other") as other:
                wait_for(lambda: store.read_held_slots("other"))
                release_gate.set()
                wait_for(lambda: store.read_run(run_id).get("waiting_reason") == "max_sessions")
                current = store.read_run(run_id)["checkpoint"]
                assert (current["step_id"], current["retries"]) == ("specify", 0)
                assert current["cost_microunits"] == 2
                assert len(store.history(run_id, kind="session_intent")) == 1
                if restart:
                    with pytest.raises(SystemExit):
                        running.result(timeout=10)
                    with process(root, "dispatch"):
                        finish_session_clock(store, "other")
                        finish_session_clock(store, run_id)
                        wait_for(lambda: store.read_run(run_id)["checkpoint"]["state"] == "handed_off")
                else:
                    finish_session_clock(store, "other")
                    finish_session_clock(store, run_id)
                assert other.wait(timeout=30) == 4
        finally:
            release_gate.set()
        if not restart:
            running.result(timeout=30)
    assert len(store.history(run_id, kind="session_intent")) == 2
    assert store.read_run(run_id)["checkpoint"]["retries"] == 1


@pytest.mark.parametrize("git_state", ["before_checkout", "checkout_complete", "checkout_incomplete"])
def test_dispatch_reconciles_worktree_intent(tmp_path, monkeypatch, git_state):
    root = tmp_path / "demo"
    create_demo(root, "bad-spec")
    configure(root, 1)
    run_id = enqueue(root)["run_id"]
    store = StateStore(root / "state")
    request, = store.read_run_requests()
    expected = root / "worktrees" / run_id
    if git_state != "before_checkout":
        with monkeypatch.context() as patch:
            def interrupted(*args):
                raise SystemExit(73)
            patch.setattr(store, "record_worktree_ready", interrupted)
            with pytest.raises(SystemExit):
                effective_task(store, request, provision=True)
        assert expected.is_dir()
        assert store.read_worktree_allocation(run_id)["state"] == "pending"
        (expected / "recovery-marker").touch()
    if git_state == "checkout_incomplete":
        (expected / "src" / "example.txt").unlink()
    with process(root, "dispatch"):
        wait_for(lambda: store.read_run(run_id)["checkpoint"]["state"] == "handed_off")
    if git_state == "checkout_incomplete":
        assert store.read_worktree_allocation(run_id)["state"] == "pending"
        assert (expected / "recovery-marker").is_file()
        assert not store.history(run_id, kind="session_intent")
        return
    assert store.read_worktree_allocation(run_id)["state"] == "ready"
    assert (expected / "recovery-marker").exists() is (git_state == "checkout_complete")
    assert len(store.history(run_id, kind="session_intent")) == 1
    assert len(list((root / "state" / "fixture").glob("*/start.json"))) == 1


@pytest.mark.parametrize("point", ["session.before", "session.after"])
def test_dispatch_recovers_same_held_intent(tmp_path, point):
    root = tmp_path / "demo"
    create_demo(root, "bad-spec")
    configure(root, 1)
    run_id = enqueue(root)["run_id"]
    control = root / "state" / "fixture-control.json"
    control.write_text(json.dumps({"interrupt": {"point": point, "step": "specify", "input_kind": None}}),
                       encoding="utf-8")
    result = subprocess.run(command(root, "_worker", "--run", run_id), timeout=30)
    assert result.returncode == 73
    store = StateStore(root / "state")
    held, = store.read_held_slots(run_id)
    assert store.read_run(run_id)["checkpoint"]["state"] == "launch_pending"
    session = root / "state" / "fixture" / held["operation_id"] / "start.json"
    assert session.exists() is (point == "session.after")
    with process(root, "dispatch"):
        wait_for(lambda: store.read_run(run_id)["checkpoint"]["state"] == "handed_off")
        assert cli(root, "scheduler-status")["dispatch_ready"]
    assert not store.read_held_slots(run_id)
    intent, = store.history(run_id, kind="session_intent")
    assert intent["details"]["operation_id"] == held["operation_id"]
    assert session.is_file()
    assert len(list(session.parent.parent.glob("*/start.json"))) == 1


def test_crashed_dispatch_heartbeat_expires(queue):
    with process(queue, "dispatch") as dispatcher:
        wait_for(lambda: cli(queue, "scheduler-status")["dispatch_ready"])
        dispatcher.kill()
        dispatcher.wait(timeout=10)
    assert StateStore(queue / "state").read_scheduler_settings()["dispatcher_heartbeat_at"] is not None
    wait_for(lambda: cli(queue, "scheduler-status")["dispatch_ready"] is False, timeout=12)
    with process(queue, "dispatch"):
        wait_for(lambda: cli(queue, "scheduler-status")["dispatch_ready"])
