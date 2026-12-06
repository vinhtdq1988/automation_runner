"""Kiểm tra biên nhận và các ranh giới dừng của lượt theo kế hoạch."""

import json
from pathlib import Path
import subprocess
from uuid import uuid4

import pytest

from tests.fixtures.wsx_demo import FEATURE, create_demo, revision
from tests.integration.test_destination_conflict import (
    catalog_entry, confirm, enqueue_plan, preview, write_control,
)
from tests.integration.test_scheduler import cli, configure, enqueue, finish_session_clock, process, reject_review, wait_for
from wsx.progress import read_progress
from wsx.scheduler import effective_task
from wsx.state import StateStore


@pytest.fixture
def admitted(tmp_path):
    root = tmp_path / "demo"
    create_demo(root, "stop-boundaries", session_seconds=60)
    configure(root, 1)
    context = cli(root, "catalog-list", "--workspace", root / "repo", "--mode", "sample")["context_id"]
    spec = catalog_entry(root, context, "add_spec", display_name="Mẫu dừng",
                         source_kind="planned", source_path=f"{FEATURE}/spec.md")
    run_id = enqueue_plan(root, context, confirm(root, context, preview(root, context, spec)))
    return root, context, run_id, StateStore(root / "state")


def progress(case):
    _, _, run_id, store = case
    return read_progress(store, run_id, format_version=2)


def wait_state(case, state, *, step=None):
    def read():
        view = progress(case)
        if view["state"] == state and (step is None or view["current_step_id"] == step):
            return view
        if view["state"] == "handed_off" and state != "handed_off":
            pytest.fail(f"Lượt bàn giao trước khi đạt {state}: {view['handoff']}")
        return None
    return wait_for(read)


def control(case, action, view=None, request_id=None):
    root, context, run_id, _ = case
    view = view if view is not None else progress(case)
    return cli(root, action, "--context", context, "--run", run_id, "--request-id", request_id or uuid4(),
               "--expected-revision", view["observation_revision"])


def boundary(root, point):
    directory = root / "state" / "fixture" / "sync"
    marker = wait_for(lambda: next(directory.glob(f"*/{point}.reached.json"), None))
    return Path(json.loads(marker.read_bytes())["release_file"])


def decide(root, run_id, target, action, *, evidence=None):
    request = root / f"{action}.json"
    extra = ("--evidence", evidence) if evidence is not None else ()
    cli(root, "request", "--run", run_id, "--action", action, "--out", request,
        "--target", target["target_id"], "--version", target["version_digest"], *extra)
    subprocess.run(["ssh-keygen", "-Y", "sign", "-n", "wsx-control", "-f", str(root / "owner_key"), str(request)],
                   check=True, capture_output=True, timeout=15)
    cli(root, "submit", "--request", request, "--signature", request.with_suffix(".json.sig"), *extra)


def finish_and_reject(case):
    root, _, run_id, store = case
    finish_session_clock(store, run_id)
    wait_state(case, "awaiting_review")
    reject_review(root, run_id)
    wait_state(case, "rejected")


@pytest.mark.parametrize("checkout_created", [False, True])
def test_stop_during_checkout_recovery(admitted, checkout_created, monkeypatch):
    root, _, run_id, store = admitted
    if checkout_created:
        def interrupted(*args):
            raise InterruptedError("Dừng worker sau khi Git cấp worktree")
        with monkeypatch.context() as patch:
            patch.setattr(store, "record_worktree_ready", interrupted)
            with pytest.raises(InterruptedError):
                effective_task(store, store.read_run_requests()[0], provision=True)
    assert control(admitted, "stop")["state"] == "stop_requested"
    with process(root, "dispatch"):
        paused = wait_state(admitted, "paused")
        assert bool(paused["worktree"]) == checkout_created
        assert paused["pause_checkpoint"]["active_time_boundary"] is None
        assert not store.history(run_id, kind="session_intent")
        assert control(admitted, "continue", paused)["request_outcome"] == "accepted"
        wait_state(admitted, "running")
        assert len(store.history(run_id, kind="session_intent")) == 1
        finish_and_reject(admitted)


def test_stop_before_real_launch_reconciles_interrupted_worker(admitted):
    root, _, run_id, store = admitted
    write_control(root, {"pause_at": {"point": "session.before", "step": "specify"},
                         "interrupt": {"point": "session.before", "step": "specify", "input_kind": None}})
    with process(root, "_worker", "--run", run_id) as worker:
        release = boundary(root, "session.before")
        assert control(admitted, "stop")["request_outcome"] == "accepted"
        observed = progress(admitted)
        request_id = uuid4()
        blocked = control(admitted, "continue", observed, request_id)
        assert (blocked["request_outcome"], blocked["reason"], blocked["state"]) == (
            "blocked", "stop_in_progress", "stop_requested",
        )
        assert len(store.read_held_slots(run_id)) == 1
        release.touch()
        assert worker.wait(timeout=20) == 73
    write_control(root, {})
    with process(root, "dispatch"):
        paused = wait_state(admitted, "paused")
        assert not store.read_held_slots(run_id)
        assert paused["pause_checkpoint"]["usage"]["retries_used"] == 0
        replay = control(admitted, "continue", observed, request_id)
        assert replay.pop("current_observation") == {key: paused[key] for key in ("state", "observation_revision")}
        assert replay == blocked
        assert control(admitted, "continue", paused)["request_outcome"] == "accepted"
        wait_state(admitted, "running")
        assert len(store.history(run_id, kind="session_intent")) == 1
        finish_and_reject(admitted)


def test_stop_queued_run_preserves_other_spec_and_same_queue_entry(admitted):
    root, context, run_id, store = admitted
    with process(root, "dispatch", stdout=None) as dispatcher:
        wait_state(admitted, "running")
        spec = catalog_entry(root, context, "add_spec", display_name="Mẫu chờ slot",
                             source_kind="planned", source_path=f"{FEATURE}/spec.md")
        other_id = enqueue_plan(root, context, confirm(root, context, preview(root, context, spec)))
        other = root, context, other_id, store
        queued = wait_state(other, "waiting_for_slot")
        order = {item["run_id"]: item["accepted_order"] for item in store.read_run_requests()}
        assert control(other, "stop", queued)["request_outcome"] == "accepted"
        assert dispatcher.poll() is None
        paused = wait_state(other, "paused")
        assert progress(admitted)["state"] == "running"
        assert control(other, "continue", paused)["state"] == "waiting_for_slot"
        assert not store.history(other_id, kind="session_intent")
        assert {item["run_id"]: item["accepted_order"] for item in store.read_run_requests()} == order
        assert run_id != other_id
        finish_and_reject(admitted)
        wait_state(other, "running")
        finish_and_reject(other)


@pytest.mark.parametrize("point", ["session.finish", "gate.worker"])
def test_stop_near_completion_reuses_evidence(admitted, point):
    root, _, run_id, store = admitted
    write_control(root, {"pause_at": {"point": point, "step": "specify"}})
    with process(root, "dispatch"):
        finish_session_clock(store, run_id)
        release = boundary(root, point)
        observed = progress(admitted)
        assert observed["state"] in ("running", "gate_pending")
        assert control(admitted, "stop", observed)["state"] == "stop_requested"
        release.touch()
        paused = wait_state(admitted, "paused", step="specify")
        assert paused["target"] is None and paused["pause_checkpoint"]["operation_refs"]
        assert cli(root, "progress", "--run", run_id)["state"] == "unknown"
        assert control(admitted, "continue", paused)["request_outcome"] == "accepted"
        review = wait_state(admitted, "awaiting_review", step="review-spec")
        assert len(store.history(run_id, kind="session_intent")) == len(store.history(run_id, kind="gate_intent")) == 1
        stale = control(admitted, "stop", observed)
        assert stale["request_outcome"] == stale["reason"] == "stale_revision"
        assert stale["state"] == review["state"]
        assert control(admitted, "stop", review)["state"] == "stop_requested"
        paused = wait_state(admitted, "paused", step="review-spec")
        assert paused["pause_checkpoint"]["review_refs"] == [review["target"]["target_id"]]
        assert control(admitted, "continue", paused)["request_outcome"] == "accepted"
        assert wait_state(admitted, "awaiting_review")["target"] == review["target"]
        decide(root, run_id, review["target"], "approve")
        wait_state(admitted, "running", step="plan")
        stale = control(admitted, "stop", review)
        assert stale["request_outcome"] == "stale_revision" and stale["state"] == "running"
        assert len(store.history(run_id, kind="review_decision")) == 1
        finish_and_reject(admitted)


def test_revision_at_same_step_invalidates_other_windows_observation(admitted):
    root, context, _, store = admitted
    run_id = enqueue(root)["run_id"]
    legacy = root, context, run_id, store
    spec = catalog_entry(root, context, "add_spec", display_name="Lượt đã có",
                         source_kind="planned", source_path=f"{FEATURE}/spec.md")
    catalog_entry(root, context, "link_run", spec_id=spec["spec_id"], expected_revision=spec["revision"], run_id=run_id)
    with process(root, "_worker", "--run", run_id) as worker:
        finish_session_clock(store, run_id)
        first = wait_state(legacy, "awaiting_review", step="review-spec")
        assert progress(legacy)["observation_revision"] == first["observation_revision"]
        current = store.read_run(run_id, include_review=True)
        decide(root, run_id, first["target"], "revise", evidence=revision(root, current))
        updated = wait_for(lambda: (view := progress(legacy))["target"] and
                           view["target"]["target_id"] != first["target"]["target_id"] and view)
        assert updated["state"] == "awaiting_review" and updated["current_step_id"] == first["current_step_id"]
        receipt = control(legacy, "stop", first)
        assert receipt["request_outcome"] == receipt["reason"] == "stale_revision"
        assert receipt["observation_revision"] == updated["observation_revision"]
        assert progress(legacy)["target"] == updated["target"]
        assert len(store.history(run_id, kind="session_intent")) == 1
        reject_review(root, run_id)
        assert worker.wait(timeout=20) == 0


@pytest.mark.parametrize("limit", ["time_limit", "cost_limit"])
def test_stop_budget_handoff_holds_slot_until_verified(admitted, limit):
    root, _, run_id, store = admitted
    point = "session.observe" if limit == "time_limit" else "session.after"
    settings = {"unverified_stop": True}
    if limit == "time_limit":
        write_control(root, {"pause_at": {"point": point, "step": "specify"}, **settings})
    else:
        write_control(root, {"interrupt": {"point": point, "step": "specify", "input_kind": None}, **settings})
    with process(root, "_worker", "--run", run_id) as worker:
        if limit == "time_limit":
            release = boundary(root, point)
            assert control(admitted, "stop")["state"] == "stop_requested"
            write_control(root, {"clock_offset_ns": 301_000_000_000, **settings})
            release.touch()
            assert worker.wait(timeout=20) == 0
        else:
            assert worker.wait(timeout=20) == 73
            assert control(admitted, "stop")["state"] == "stop_requested"
            write_control(root, {"interruption_cost": 1000, **settings})
            with process(root, "_worker", "--run", run_id) as recovery:
                assert recovery.wait(timeout=20) == 0
    view = wait_state(admitted, "handed_off")
    assert view["handoff"]["reason"] == limit and view["pause_checkpoint"] is None, view["handoff"]
    assert len(store.read_held_slots(run_id)) == 1
    with process(root, "dispatch"):
        wait_for(lambda: cli(root, "scheduler-status")["dispatch_ready"])
        assert len(store.read_held_slots(run_id)) == 1
    write_control(root, {"session_cost": 1000 if limit == "cost_limit" else 2})
    finish_session_clock(store, run_id)
    with process(root, "dispatch"):
        wait_for(lambda: not store.read_held_slots(run_id))
    assert progress(admitted)["handoff"]["reason"] == limit
