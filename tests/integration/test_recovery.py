import json
import subprocess
from time import monotonic, sleep

import pytest

from tests.fixtures.wsx_demo import _write_json, recovery_evidence, revision
from tests.integration.test_workflow import workflow


RUN = "demo"


def control(demo, **options):
    _write_json(demo.state / "fixture-control.json", options)


def interrupt(demo, point, *, step="specify", input_kind=None):
    if point.startswith("gate.") and input_kind is None:
        input_kind = "attempt_output"
    control(demo, interrupt={"point": point, "step": step, "input_kind": input_kind})


def interrupted(demo):
    output, error = demo.process.communicate(timeout=10)
    assert demo.process.returncode == 73, (output, error)
    return json.loads((demo.state / "fixture" / f"{RUN}-interruption.json").read_bytes())


def resume(demo):
    demo.process = subprocess.Popen([*demo.command, "resume", "--run", RUN],
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def reopened_review(demo):
    deadline = monotonic() + 10
    while monotonic() < deadline and demo.process.poll() is None:
        view = demo.status()
        if view["state"] == "awaiting_review":
            return view
        sleep(0.04)
    if demo.process.poll() is not None:
        raise AssertionError(demo.process.communicate(timeout=1))
    raise AssertionError(demo.status())


def rejected(demo):
    demo.decide("reject")
    output, error = demo.process.communicate(timeout=10)
    assert demo.process.returncode == 3, (output, error)
    view = json.loads(output)
    assert view["run_id"] == RUN
    return view


def jobs(demo):
    return list((demo.state / "fixture").glob("*/start.json"))


@pytest.mark.parametrize(("point", "action", "initial_jobs", "initial_gates"), [
    ("session.before", "start", 0, 0),
    ("session.after", "follow", 1, 0),
    ("gate.before", "rerun_gate", 1, 0),
    ("gate.after", "reuse_gate", 1, 1),
    ("gate.worker", "rerun_gate", 1, 1),
])
def test_resume_external_boundaries(tmp_path, point, action, initial_jobs, initial_gates):
    with workflow(tmp_path) as demo:
        interrupt(demo, point)
        demo.start()
        marker = interrupted(demo)
        original = demo.status()
        calls = demo.state / "fixture" / "gate-calls"
        assert len(jobs(demo)) == initial_jobs
        assert len(list(calls.glob("*.json"))) == initial_gates
        if point == "gate.worker":
            control(demo, gate_rerun_safe=True)
        resume(demo)
        review = demo.wait_for(step="review-spec")
        assert review["run_id"] == original["run_id"] == RUN
        assert review["attempt"]["attempt_id"] == original["attempt"]["attempt_id"]
        assert review["usage"]["active_ns"] >= original["usage"]["active_ns"]
        assert review["usage"]["cost_microunits"] == 2
        assert review["usage"]["retries"] == 0
        assert len(demo.events("session_intent")) == len(jobs(demo)) == 1
        assert len(demo.events("gate_receipt")) == 1
        assert len(list(calls.glob("*.json"))) == (2 if point == "gate.worker" else 1)
        decision = demo.events("recovery_decision")[-1]
        assert decision["details"]["action"] == action
        assert decision["details"]["operation_id"] == marker["identity"]["operation_id"]
        assert decision["evidence_ids"]
        assert len(demo.events("gate_intent")) == (2 if action == "rerun_gate" else 1)
        rejected(demo)


def test_only_one_resume_coordinates_and_counts_interruption_usage(tmp_path):
    with workflow(tmp_path) as demo:
        interrupt(demo, "session.after")
        demo.start()
        marker = interrupted(demo)
        prior = demo.status()
        gap = 600 * 10**9
        control(demo, clock_offset_ns=gap, interruption_cost=17, reconcile_delay_seconds=0.1)
        resume(demo)
        demo.wait_for(step="review-spec")
        loser = demo.cli("resume", "--run", RUN)
        assert loser.returncode == 5, loser.stdout
        assert json.loads(loser.stdout)["run_id"] == RUN
        final = rejected(demo)
        assert len(jobs(demo)) == 1
        assert final["attempt"]["attempt_id"] == prior["attempt"]["attempt_id"]
        assert final["usage"]["cost_microunits"] == 17
        assert final["usage"]["reserved_microunits"] == 0
        assert prior["usage"]["active_ns"] <= final["usage"]["active_ns"] < gap
        boundary = marker["boundary"]
        old = [event["details"] for event in demo.events("active_usage")
               if event["details"]["segment_id"] == boundary["segment_id"]]
        assert old[-1]["end_ns"] == boundary["end_ns"] and old[-1]["final"]
        assert sum(item["added_ns"] for item in old) == boundary["end_ns"] - boundary["start_ns"]
        assert [event["details"]["total_microunits"] for event in demo.events("cost_usage")] == [17, 17]
        assert sum(event["details"]["added_ns"] for event in demo.events("active_usage")) == final["usage"]["active_ns"]


@pytest.mark.parametrize("case", ["verified", "missing", "over-budget", "wrong-signer"])
def test_signed_resume_after_handoff(tmp_path, case):
    with workflow(tmp_path) as demo:
        interrupt(demo, "session.after")
        demo.start()
        marker = interrupted(demo)
        control(demo, hide_boundary=True, interruption_cost=9)
        result = demo.cli("resume", "--run", RUN)
        assert result.returncode == 4, result.stdout
        handed_off = json.loads(result.stdout)
        assert handed_off["handoff"]["reason"] == "missing_evidence"
        handoff_id = handed_off["handoff"]["handoff_id"]
        assert not demo.events("recovery_decision")
        proof = recovery_evidence(tmp_path, handed_off, marker["boundary"]["evidence_ids"])
        request = demo.request("resume-evidence", evidence=proof)
        signer = None
        if case == "wrong-signer":
            signer = tmp_path / "other-key"
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(signer)],
                           check=True, capture_output=True)
        signature = demo.sign(request, key=signer)
        code, submitted = demo.submit(request, signature, evidence=proof)
        assert code == (2 if signer else 0), submitted
        control(demo, hide_boundary=case == "missing", interruption_cost=1000 if case == "over-budget" else 9,
                interruption_cost_sequence=3 if case == "over-budget" else 2)
        if case == "verified":
            assert demo.submit(request, signature, evidence=proof) == (0, submitted)
            resume(demo)
            review = reopened_review(demo)
            assert review["handoff"]["handoff_id"] == handoff_id
            assert review["attempt"]["attempt_id"] == handed_off["attempt"]["attempt_id"]
            assert review["usage"]["cost_microunits"] == 9
            assert review["usage"]["active_ns"] >= handed_off["usage"]["active_ns"]
            rejected(demo)
            code, applied = demo.submit(request, signature, evidence=proof)
            assert code == 0 and applied["status"] == "applied"
            assert len(demo.events("handoff_resumed")) == 1
        else:
            result = demo.cli("resume", "--run", RUN)
            assert result.returncode == 4, result.stdout
            final = json.loads(result.stdout)
            assert final["handoff"]["handoff_id"] == handoff_id
            assert final["attempt"]["attempt_id"] == handed_off["attempt"]["attempt_id"]
            assert not demo.events("handoff_resumed")
            if case == "over-budget":
                assert final["usage"]["cost_microunits"] == 1000
        assert len(jobs(demo)) == 1


@pytest.mark.parametrize("point", ["gate.before", "gate.after"])
def test_resumes_revision_gate_without_duplicate_review_or_job(tmp_path, point):
    with workflow(tmp_path) as demo:
        interrupt(demo, point, input_kind="review_revision")
        demo.start()
        original = demo.wait_for(step="review-spec")
        candidate = revision(tmp_path, original)
        demo.decide("revise", evidence=candidate)
        interrupted(demo)
        resume(demo)
        new = demo.wait_for(step="review-spec", new_target=original["target"]["target_id"])
        assert new["target"]["version_digest"] != original["target"]["version_digest"]
        assert new["attempt"]["attempt_id"] == original["attempt"]["attempt_id"]
        assert len(demo.events("review_opened")) == 2
        assert len(jobs(demo)) == len(demo.events("session_intent")) == 1
        assert len(demo.events("gate_receipt")) == 2
        rejected(demo)


def test_resume_prepared_step_uses_frozen_task_and_approved_snapshot(tmp_path):
    with workflow(tmp_path) as demo:
        interrupt(demo, "session.after", step="plan")
        demo.start()
        review = demo.wait_for(step="review-spec")
        approved = review["target"]["version_digest"]
        demo.decide()
        interrupted(demo)
        checkpoint = demo.status()
        demo.task.rename(demo.task.with_suffix(".moved"))
        control(demo, interruption_cost=4)
        resume(demo)
        plan = demo.wait_for(step="review-plan")
        assert plan["attempt"]["attempt_id"] == checkpoint["attempt"]["attempt_id"]
        assert plan["usage"]["cost_microunits"] == 6
        assert len(jobs(demo)) == 2
        prepared = demo.events("approved_inputs_prepared")
        assert len(prepared) == 1 and prepared[0]["details"]["versions"][0]["snapshot_sha256"] == approved
        rejected(demo)
