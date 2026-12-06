"""Kiểm tra các căn cứ mà CLI dùng để báo trạng thái từng bước."""

from dataclasses import asdict, replace
import json

import pytest

from tests.fixtures.wsx_demo import load_runner, revision
from tests.integration.test_limits_and_retry import RUN as LIMITS_RUN, exercise
from tests.integration.test_recovery import control, interrupt, interrupted, resume
from tests.integration.test_workflow import workflow
from wsx.progress import read_progress
from wsx.state import Checkpoint


def progress(demo):
    result = demo.cli("progress", "--run", "demo")
    assert result.returncode == 0, result.stdout
    data = json.loads(result.stdout)
    assert data["schema_version"] == 1
    assert [stage["stage_id"] for stage in data["stages"]] == ["specification", "planning", "implementation"]
    return data


def states(view):
    return {step["step_id"]: step["state"] for stage in view["stages"] for step in stage["steps"]}


def step_history(view, step_id):
    return next(step for stage in view["stages"] for step in stage["steps"] if step["step_id"] == step_id)


def opened_attempts(store, run_id):
    opened = []
    for event in store.history(run_id, kind="session_intent"):
        operation = store.read_operation(event["details"]["operation_id"])
        if any(receipt["state"] in ("running", "finished", "stopped_safe") for receipt in operation["receipts"]):
            opened.append(operation["attempt_id"])
    return opened


def create_run(demo, store):
    runner = load_runner(store, demo.task, "demo")
    steps = [step for step in runner.workflow.steps if step.role == "agent"]
    store.create_run(runner.task, runner.workflow, run_id="demo",
                     allowed_invocations=[step.invocation for step in steps],
                     gate_versions={step.gate_id: (step.gate_version,) for step in steps})


@pytest.mark.parametrize("action", ["approve", "reject"])
def test_progress_uses_verified_session_gate_and_decision(tmp_path, action):
    with workflow(tmp_path) as demo:
        store = demo.store
        create_run(demo, store)
        initial = progress(demo)
        assert list(states(initial)) == ["specify", "review-spec", "plan", "review-plan", "tasks", "implement"]
        assert set(states(initial).values()) == {"not_started"}

        evidence = (store.register_evidence("demo", b"fixture"),)
        session = store.reserve_session("demo", 0, "specify", {})
        assert states(progress(demo))["specify"] == "launch_pending"
        started = {**asdict(session), "receipt_id": "start", "sequence": 1, "state": "running", "job_id": "job",
                   "evidence_ids": list(evidence)}
        sequence = store.attach_receipt(session.operation_id, 1, started)
        assert states(progress(demo))["specify"] == "running"
        finished = {**started, "receipt_id": "finish", "sequence": 2, "state": "finished"}
        sequence = store.attach_receipt(session.operation_id, sequence, finished)
        assert states(progress(demo))["specify"] == "unknown"

        gate, gate_id = store.reserve_gate("demo", sequence, session.attempt_id, {}, evidence_ids=evidence)
        assert states(progress(demo))["specify"] == "gate_pending"
        sequence = store.attach_receipt(gate.operation_id, sequence + 1, {
            **asdict(gate), "receipt_id": "gate", "sequence": 1, "gate_execution_id": gate_id,
            "gate_id": "speckit-specify", "gate_version": "1", "input_kind": "attempt_output",
            "conclusion": "pass", "evidence_ids": list(evidence),
        })
        assert states(progress(demo))["specify"] == "completed"

        store.open_review("demo", sequence, {
            "step_id": "review-spec", "target_id": "target", "version_digest": "0" * 64, "owner_id": "demo-owner",
            "actions": ["approve", "reject"],
        }, evidence)
        before = progress(demo)
        assert states(before)["review-spec"] == "awaiting_review"
        request, _ = demo.decide(action, reason="Kết thúc ca kiểm thử")
        pending = progress(demo)
        assert pending["observation_revision"] > before["observation_revision"]
        assert pending["state"] == states(pending)["review-spec"] == "decision_pending"
        assert pending["target"] == before["target"]

        store.apply_review("demo", sequence + 1, json.loads(request.read_bytes()),
                           next_step_id="plan", evidence_ids=evidence)
        final = progress(demo)
        assert final["observation_revision"] > pending["observation_revision"]
        assert final["target"] is None
        assert states(final)["specify"] == "completed"
        assert states(final)["review-spec"] == ("completed" if action == "approve" else "rejected")
        assert states(final)["plan"] == "not_started"
        assert states(final)["review-plan"] == states(final)["implement"] == "not_started"


def test_progress_keeps_unknown_when_old_history_is_incomplete(tmp_path):
    with workflow(tmp_path) as demo:
        store = demo.store
        create_run(demo, store)
        checkpoint = Checkpoint(step_id="plan")
        sequence = store.record("demo", 0, checkpoint, "legacy_checkpoint")
        store.record("demo", sequence, replace(checkpoint, state="handed_off"), "legacy_checkpoint")
        with store._transaction() as conn:
            conn.execute("DELETE FROM events WHERE run_id='demo' AND sequence=0")
            conn.execute("DELETE FROM run_navigation WHERE run_id='demo'")
        result = states(progress(demo))
        assert result.pop("plan") == "handed_off"
        assert set(result.values()) == {"unknown"}


@pytest.mark.parametrize("stall", [None, "absent-retry"])
def test_history_counts_opened_sessions_not_retry_intents(tmp_path, stall):
    _, demo, receipts, _ = exercise(tmp_path, errors=[b"first failure"], stall=stall)
    attempts = step_history(read_progress(demo.store, LIMITS_RUN), "specify")["attempts"]
    expected = opened_attempts(demo.store, LIMITS_RUN)
    assert len(demo.store.history(LIMITS_RUN, kind="session_intent")) == 2
    assert len(expected) == (1 if stall else 2)
    assert [attempt["attempt_id"] for attempt in attempts] == expected
    assert [attempt["ordinal"] for attempt in attempts] == list(range(1, len(expected) + 1))
    assert "first failure" in attempts[0]["retry_reason"]
    assert [attempt["is_current"] for attempt in attempts] == ([False] if stall else [False, True])
    assert [check["gate_execution_id"] for attempt in attempts for check in attempt["checks"]] == [
        receipt["gate_execution_id"] for receipt in receipts
    ]
    assert [check["conclusion"] for attempt in attempts for check in attempt["checks"]] == [
        receipt["conclusion"] for receipt in receipts
    ]


def test_history_keeps_attempt_when_recovery_reruns_gate(tmp_path):
    with workflow(tmp_path) as demo:
        interrupt(demo, "gate.before")
        demo.start()
        interrupted(demo)
        first, = step_history(progress(demo), "specify")["attempts"]
        original, = first["checks"]
        assert original["conclusion"] is None

        resume(demo)
        demo.wait_for(step="review-spec")
        recovered, = step_history(progress(demo), "specify")["attempts"]
        assert opened_attempts(demo.store, "demo") == [first["attempt_id"]] == [recovered["attempt_id"]]
        assert first["ordinal"] == recovered["ordinal"] == 1
        old, new = recovered["checks"]
        assert old == original
        assert old["gate_execution_id"] != new["gate_execution_id"]
        assert new["source_step_id"] == "specify"
        assert new["review_step_id"] is None
        assert new["conclusion"] == "pass"
        assert new["evidence_ids"]


@pytest.mark.parametrize("conclusion", ["pass", "fail", "unverified"])
def test_history_links_review_revision_and_preserves_opened_attempts(tmp_path, conclusion):
    with workflow(tmp_path) as demo:
        control(demo, revision_result=conclusion)
        demo.start()
        initial = demo.wait_for(step="review-spec")
        old_target = initial["target"]
        before = progress(demo)
        before_attempts = opened_attempts(demo.store, "demo")
        request, _ = demo.decide("revise", evidence=revision(tmp_path, initial))
        request_id = json.loads(request.read_bytes())["request_id"]
        if conclusion == "unverified":
            demo.finish(4)
        else:
            demo.wait_for(step="review-spec", new_target=old_target["target_id"])

        view = progress(demo)
        assert view["current_step_id"] == "review-spec"
        assert states(view)["specify"] == "completed"
        assert states(view)["review-spec"] == ("handed_off" if conclusion == "unverified" else "awaiting_review")
        attempt, = step_history(view, "specify")["attempts"]
        assert before_attempts == opened_attempts(demo.store, "demo") == [attempt["attempt_id"]]
        original_check, revision_check = attempt["checks"]
        assert [original_check["conclusion"], revision_check["conclusion"]] == ["pass", conclusion]
        assert revision_check["input_kind"] == "review_revision"
        assert revision_check["source_step_id"] == "specify"
        assert revision_check["review_step_id"] == "review-spec"
        assert revision_check["evidence_ids"]

        old, *versions = step_history(view, "review-spec")["reviews"]
        assert step_history(view, "specify")["reviews"] == []
        assert old["target_id"] == old_target["target_id"]
        assert old["gate_execution_id"] == original_check["gate_execution_id"]
        assert old["can_open_snapshot"] and old["validity"] == "superseded"
        assert old["decision"] == {"request_id": request_id, "target_id": old_target["target_id"],
                                   "version_digest": old_target["version_digest"], "action": "revise",
                                   "status": "applied", "gate_execution_id": revision_check["gate_execution_id"]}
        assert step_history(before, "review-spec")["reviews"][0]["validity"] == "current"
        if conclusion == "unverified":
            assert versions == [] and view["target"] is None
            assert view["handoff"]["reason"] == "missing_evidence"
            assert view["handoff"]["supplemental_requirements"] and "resume" not in view["allowed_actions"]
        else:
            new, = versions
            assert new["ordinal"] == 2 and new["validity"] == "current" and new["can_open_snapshot"]
            assert new["target_id"] == view["target"]["target_id"]
            assert new["version_digest"] == view["target"]["version_digest"] != old["version_digest"]
            assert new["gate_execution_id"] == revision_check["gate_execution_id"]
            assert view["target"]["actions"] == (["approve", "reject", "revise"] if conclusion == "pass" else ["revise"])
