import json
import stat
import subprocess

import pytest

from tests.fixtures.wsx_demo import FEATURE, _write_json, revision
from tests.integration.test_workflow import workflow
from wsx.snapshots import load


def reach_review(demo, step):
    demo.start()
    if step == "review-plan":
        demo.wait_for(step="review-spec")
        demo.decide()
    return demo.wait_for(step=step)


@pytest.mark.parametrize("step", ["review-spec", "review-plan"])
def test_rejection_at_either_review(tmp_path, step):
    with workflow(tmp_path) as demo:
        reach_review(demo, step)
        demo.decide("reject", reason="Thiếu thông tin")
        final = demo.finish(3)
        assert final["state"] == "rejected"
        assert final["step_id"] == step
        details = demo.events("review_decision")[-1]["details"]
        assert details["action"] == "reject"
        assert details["reason"] == "Thiếu thông tin"
        assert len(demo.events("session_intent")) == (1 if step == "review-spec" else 2)


@pytest.mark.parametrize("step", ["review-spec", "review-plan"])
def test_wrong_signer_old_target_replay_and_permissions(tmp_path, step):
    with workflow(tmp_path) as demo:
        view = reach_review(demo, step)
        request = demo.request()
        wrong = tmp_path / "other"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(wrong)],
                       check=True, capture_output=True)
        wrong_signature = demo.sign(request, key=wrong)
        assert demo.submit(request, wrong_signature)[0] == 2
        wrong_signature.unlink()
        old_signature = demo.sign(request)
        signed_bytes = request.read_bytes()
        request.write_bytes(signed_bytes + b" ")
        assert demo.submit(request, old_signature)[0] == 2
        request.write_bytes(signed_bytes)
        before = len(demo.events("session_intent"))
        demo.decide("revise", evidence=revision(tmp_path, view))
        changed = demo.wait_for(step=step, new_target=view["target"]["target_id"])
        assert demo.submit(request, old_signature)[0] == 2
        assert len(demo.events("session_intent")) == before
        for action in ("merge", "deploy", "delete"):
            result = demo.cli("request", "--run", "demo", "--action", action, "--out", tmp_path / "forbidden")
            assert result.returncode == 2
        approved, signature = demo.decide()
        if step == "review-spec":
            demo.wait_for(step="review-plan")
            demo.decide()
        demo.finish(0)
        code, replay = demo.submit(approved, signature)
        assert code == 0 and replay["status"] == "applied"
        assert sum(event["details"]["target_id"] == changed["target"]["target_id"]
                   for event in demo.events("review_decision")) == 1
        for file in (demo.state / "fixture").glob("*/request.json"):
            permission = json.loads(file.read_bytes())["permission"]
            assert all(permission[f"allow_{action}"] is False for action in ("merge", "deploy", "delete", "elevation"))


@pytest.mark.parametrize(("review", "agent"), [("review-spec", "plan"), ("review-plan", "tasks")])
def test_read_exact_approved_manifest_after_worktree_changes(tmp_path, review, agent):
    with workflow(tmp_path) as demo:
        view = reach_review(demo, review)
        expected = {}
        decisions = [event["details"] for event in demo.events("review_decision")]
        for source in [*decisions, view["target"]]:
            snapshot = load(demo.store, "demo", source["snapshot_evidence_id"])
            expected.update({entry.path: snapshot.read(entry.path).decode() for entry in snapshot.manifest})
        _write_json(demo.state / "fixture-control.json", {"mutate_after_approval": agent})
        demo.decide()
        if review == "review-spec":
            demo.wait_for(step="review-plan")
            demo.decide()
        demo.finish(0)
        operation = next(event["details"]["operation_id"] for event in demo.events("session_intent")
                         if event["details"]["step_id"] == agent)
        reads = json.loads((demo.state / "fixture" / operation / "reads.json").read_bytes())
        assert reads == expected
        assert (tmp_path / "repo" / FEATURE / "spec.md").read_bytes() == b"changed after approval\n"


@pytest.mark.parametrize(("review", "agent"), [("review-spec", "plan"), ("review-plan", "tasks")])
def test_unverifiable_snapshot_hands_off_before_open(tmp_path, review, agent):
    with workflow(tmp_path) as demo:
        view = reach_review(demo, review)
        snapshot = load(demo.store, "demo", view["target"]["snapshot_evidence_id"])
        file = snapshot.directory / snapshot.manifest[0].path
        file.chmod(stat.S_IREAD | stat.S_IWRITE)
        file.write_bytes(b"modified snapshot")
        demo.decide()
        final = demo.finish(4)
        assert final["step_id"] == agent
        assert final["handoff"]["reason"] == "missing_evidence"
        assert agent not in [event["details"]["step_id"] for event in demo.events("session_intent")]


@pytest.mark.parametrize("step", ["review-spec", "review-plan"])
@pytest.mark.parametrize("conclusion", ["pass", "fail", "unverified"])
def test_revision_gate_results_do_not_start_agent(tmp_path, step, conclusion):
    with workflow(tmp_path) as demo:
        previous = reach_review(demo, step)
        before = len(demo.events("session_intent"))
        previous_id = previous["target"]["target_id"]
        stale = demo.request()
        stale_signature = demo.sign(stale)
        evidence = revision(tmp_path, previous)
        _write_json(demo.state / "fixture-control.json", {"revision_result": conclusion})
        demo.decide("revise", evidence=evidence)
        if conclusion == "unverified":
            view = demo.finish(4)
            assert view["target"] is None
            assert view["handoff"]["supplemental_requirements"]
        else:
            view = demo.wait_for(step=step, new_target=previous_id)
            assert view["target"]["version_digest"] != previous["target"]["version_digest"]
            expect = ["approve", "reject", "revise"] if conclusion == "pass" else ["revise"]
            assert view["target"]["actions"] == expect
        assert demo.submit(stale, stale_signature)[0] == 2
        assert len(demo.events("session_intent")) == before
        intent = demo.events("gate_intent")[-1]
        assert intent["details"]["input_kind"] == "review_revision"
        receipts = demo.store.read_operation(intent["details"]["operation_id"])["receipts"]
        assert receipts[0]["conclusion"] == conclusion
        assert receipts[0]["snapshot_sha256"]
        if conclusion == "fail":
            _write_json(demo.state / "fixture-control.json", {})
            demo.decide("revise", evidence=revision(tmp_path, view, label="Sửa lần hai"))
            view = demo.wait_for(step=step, new_target=view["target"]["target_id"])
            assert view["target"]["actions"] == ["approve", "reject", "revise"]
            assert len(demo.events("session_intent")) == before
        if conclusion != "unverified":
            demo.decide()
            if step == "review-spec":
                demo.wait_for(step="review-plan")
                demo.decide()
            demo.finish(0)
