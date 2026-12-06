"""Đối chiếu công bố tài liệu và phục hồi theo kế hoạch đã xác nhận."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile
from uuid import uuid4

import pytest

from tests.fixtures.wsx_demo import FEATURE, SOURCE_SPEC, create_demo
from tests.integration.test_scheduler import cli, configure, process, reject_review, wait_for
from wsx.handoff import read_handoff
from wsx.state import StateStore


@pytest.fixture
def demo():
    with tempfile.TemporaryDirectory(prefix="wsx-publication-") as directory:
        yield Path(directory).resolve() / "demo"


def catalog_entry(root, context, action, **fields):
    request = root / "catalog.json"
    request.write_text(json.dumps({"request_id": str(uuid4()), "action": action, **fields}), encoding="utf-8")
    return cli(root, "catalog-update", "--context", context, "--input", request)["entity"]


def setup_plan(root, scenario):
    create_demo(root, scenario)
    configure(root, 1)
    repo = root / "repo"
    context = cli(root, "catalog-list", "--workspace", repo, "--mode", "sample")["context_id"]
    spec = catalog_entry(root, context, "add_spec", display_name="Nguồn",
                         source_kind="existing", source_path=SOURCE_SPEC)
    return context, spec


def preview(root, context, spec, filename="task.json"):
    task = json.loads((root / filename).read_bytes())
    task.update(repo=".", worktree=".")
    (root / "repo" / filename).write_text(json.dumps(task), encoding="utf-8")
    entry = catalog_entry(root, context, "add_task", display_name="Tác vụ", spec_id=spec["spec_id"], task_path=filename)
    plan = cli(root, "execution-plan", "--context", context, "--spec", spec["spec_id"], "--task", entry["task_ref_id"])
    return plan


def confirm(root, context, plan, *, code=0):
    request = ("confirm-plan", "--context", context, "--plan", plan["plan_id"], "--digest", plan["input_digest"],
               "--request-id", uuid4())
    result = cli(root, *request, code=code)
    assert cli(root, *request, code=code) == result
    return result


def enqueue_plan(root, context, plan):
    request = ("enqueue", "--context", context, "--plan", plan["plan_id"], "--request-id", uuid4())
    receipt = cli(root, *request)
    assert receipt == cli(root, *request)
    return receipt["run_id"]


def approve(root, store, run_id, step):
    target = wait_for(lambda: store.current_review(run_id))
    assert target["step_id"] == step
    if step == "review-spec":
        result = cli(root, "review-snapshot", "--run", run_id, "--target", target["target_id"],
                     "--version", target["version_digest"])
        assert result["files"][0]["sha256"] == sha256((root / "repo" / SOURCE_SPEC).read_bytes()).hexdigest()
    request = root / (step + ".json")
    cli(root, "request", "--run", run_id, "--action", "approve", "--out", request,
        "--target", target["target_id"], "--version", target["version_digest"])
    subprocess.run(["ssh-keygen", "-Y", "sign", "-n", "wsx-control", "-f", str(root / "owner_key"), str(request)],
                   check=True, capture_output=True, timeout=15)
    cli(root, "submit", "--request", request, "--signature", request.with_suffix(".json.sig"))
    wait_for(lambda: (store.current_review(run_id) or {}).get("target_id") != target["target_id"])


def write_control(root, payload):
    (root / "state" / "fixture-control.json").write_text(json.dumps(payload), encoding="utf-8")


def plan_gates(store, run_id):
    return [event for event in store.history(run_id, kind="gate_intent") if event["details"]["step_id"] == "plan"]


@pytest.mark.parametrize("point", ["publication.before_validation", "publication.before_write"])
def test_conflict_at_publication_boundary_keeps_external_file(demo, point):
    context, spec = setup_plan(demo, "existing-spec")
    plan = preview(demo, context, spec)
    run_id = enqueue_plan(demo, context, confirm(demo, context, plan))
    store = StateStore(demo / "state")
    write_control(demo, {"pause_at": {"point": point, "step": "plan"}})
    with process(demo, "_worker", "--run", run_id):
        approve(demo, store, run_id, "review-spec")
        marker = wait_for(lambda: next((demo / "state" / "fixture" / "sync").glob(f"*/{point}.reached.json"), None))
        boundary = json.loads(marker.read_bytes())
        worktree = Path(store.read_worktree_allocation(run_id)["expected_path"])
        name = boundary["identity"]["path"] or f"{FEATURE}/plan.md"
        conflict = worktree / name
        conflict.parent.mkdir(parents=True, exist_ok=True)
        conflict.write_bytes(b"external content")
        before = sha256(conflict.read_bytes()).hexdigest(), conflict.stat().st_ino
        write_control(demo, {})
        Path(boundary["release_file"]).touch()
        wait_for(lambda: store.read_run(run_id)["checkpoint"]["state"] == "handed_off")
    after = sha256(conflict.read_bytes()).hexdigest(), conflict.stat().st_ino
    assert before == after
    progress = cli(demo, "progress", "--run", run_id, "--format-version", 2)
    assert progress["handoff"]["reason"] == "destination_conflict" and progress["handoff"]["path"] == name
    assert not plan_gates(store, run_id) and store.current_review(run_id) is None
    assert not any(item["outcome"] == "published" for item in store.read_publication(run_id) if item["step_id"] == "plan")


@pytest.mark.parametrize("conflicted", [False, True])
def test_dispatch_reconciles_partial_publication_before_opening_gate(demo, conflicted):
    context, spec = setup_plan(demo, "existing-spec")
    plan = preview(demo, context, spec)
    run_id = enqueue_plan(demo, context, confirm(demo, context, plan))
    store = StateStore(demo / "state")
    write_control(demo, {"interrupt": {"point": "publication.after_write", "step": "plan", "input_kind": None}})
    with process(demo, "_worker", "--run", run_id) as child:
        approve(demo, store, run_id, "review-spec")
        assert child.wait(timeout=30) == 73
    record, = [item for item in store.read_publication(run_id) if item["step_id"] == "plan"]
    assert record["outcome"] == "pending"
    worktree = Path(store.read_worktree_allocation(run_id)["expected_path"])
    present = [item for item in record["entries"] if (worktree / item["path"]).exists()]
    first, = present
    first_path = worktree / first["path"]
    before = first_path.stat().st_ino, first_path.stat().st_mtime_ns, sha256(first_path.read_bytes()).hexdigest()
    assert before[2] == first["next"]["sha256"]
    assert not plan_gates(store, run_id)
    conflict = worktree / f"{FEATURE}/plan.md"
    assert not conflict.exists()
    if conflicted:
        conflict.write_bytes(b"external content")
    write_control(demo, {})
    with process(demo, "dispatch"):
        if conflicted:
            wait_for(lambda: store.read_run(run_id)["checkpoint"]["state"] == "handed_off")
            assert cli(demo, "progress", "--run", run_id, "--format-version", 2)["handoff"]["path"] == f"{FEATURE}/plan.md"
            assert conflict.read_bytes() == b"external content"
            assert not plan_gates(store, run_id)
        else:
            assert wait_for(lambda: store.current_review(run_id))["step_id"] == "review-plan"
            gate, = plan_gates(store, run_id)
            assert gate["details"]["input_kind"] == "attempt_output"
            reject_review(demo, run_id)
            wait_for(lambda: store.read_run(run_id)["checkpoint"]["state"] == "rejected")
    after = first_path.stat().st_ino, first_path.stat().st_mtime_ns, sha256(first_path.read_bytes()).hexdigest()
    assert before == after
    publication, = store.read_publication(run_id, record["operation_id"])
    assert publication["outcome"] == ("handed_off" if conflicted else "published")
    if conflicted:
        assert publication["reason"] == "destination_conflict"
    assert len([event for event in store.history(run_id, kind="session_intent")
                if event["details"]["step_id"] == "plan"]) == 1


def test_conflicting_plan_is_replaced_by_new_confirmed_destination(demo):
    context, spec = setup_plan(demo, "destination-conflict")
    first = preview(demo, context, spec)
    conflict = demo / "repo" / FEATURE / "plan.md"
    before = sha256(conflict.read_bytes()).hexdigest()
    result = confirm(demo, context, first, code=2)
    assert result["error"] == "destination_conflict" and result["path"] == f"{FEATURE}/plan.md"
    alternative = preview(demo, context, spec, "task-alternate.json")
    assert alternative["plan_id"] != first["plan_id"] and alternative["source"] == first["source"]
    run_id = enqueue_plan(demo, context, confirm(demo, context, alternative))
    store = StateStore(demo / "state")
    with process(demo, "dispatch", stdout=None) as dispatcher:
        approve(demo, store, run_id, "review-spec")
        worktree = Path(store.read_worktree_allocation(run_id)["expected_path"])
        allocated_conflict = worktree / FEATURE / "plan.md"
        allocated_before = sha256(allocated_conflict.read_bytes()).hexdigest(), allocated_conflict.stat().st_ino
        approve(demo, store, run_id, "review-plan")
        def completed():
            state = store.read_run(run_id)["checkpoint"]["state"]
            assert dispatcher.poll() is None, "Dispatcher kết thúc trước lượt chạy theo kế hoạch thay thế"
            assert state not in ("handed_off", "rejected"), read_handoff(store, run_id)
            return state == "completed"
        wait_for(completed)
    assert sha256(conflict.read_bytes()).hexdigest() == before
    assert all((worktree / path).is_file() for path in alternative["destination"]["paths"])
    assert (sha256(allocated_conflict.read_bytes()).hexdigest(), allocated_conflict.stat().st_ino) == allocated_before
    progress = cli(demo, "progress", "--run", run_id, "--format-version", 2)
    assert progress["context_id"] == context and progress["plan_id"] == alternative["plan_id"]
    assert {entry["decision"] for entry in progress["decision_events"]} >= {"await_review", "approve", "advance", "complete"}
    imported = store.read_import_gate(run_id)
    receipt, = imported["receipts"]
    arguments = ("evidence", "--context", context, "--run", run_id, "--gate", imported["gate_execution_id"], "--evidence")
    log = cli(demo, *arguments, receipt["log_evidence_id"])
    assert log["kind"] == "gate_log" and sha256(log["text"].encode()).hexdigest() == log["sha256"]
    assert cli(demo, *arguments, "0" * 64, code=2)["error"] == "evidence_unavailable"


def test_saved_plan_ignores_display_name_and_requires_confirmation_after_input_change(demo):
    create_demo(demo)
    configure(demo, 1)
    repo = demo / "repo"
    context = cli(demo, "catalog-list", "--workspace", repo, "--mode", "sample")["context_id"]
    spec = catalog_entry(demo, context, "add_spec", display_name="Nguồn", source_kind="planned",
                         source_path=f"{FEATURE}/spec.md")
    plan = preview(demo, context, spec)
    confirmed = confirm(demo, context, plan)
    catalog_entry(demo, context, "update_spec", spec_id=spec["spec_id"],
                  expected_revision=spec["revision"], display_name="Tên khác")
    arguments = ("execution-plan", "--context", context, "--plan", plan["plan_id"])
    assert cli(demo, *arguments) == confirmed
    task_path = repo / "task.json"
    task = json.loads(task_path.read_bytes())
    task["description"] += " Bổ sung phạm vi."
    task_path.write_text(json.dumps(task), encoding="utf-8")
    stale = cli(demo, *arguments)
    assert stale["state"] == "outdated" and not stale["ready_to_run"]
    assert stale["confirmed_at"] == confirmed["confirmed_at"]
    assert cli(demo, "enqueue", "--context", context, "--plan", plan["plan_id"], "--request-id", uuid4(),
               code=2)["error"] == "plan_outdated"
    new = cli(demo, "execution-plan", "--context", context, "--spec", spec["spec_id"], "--task", plan["task_ref_id"])
    assert new["plan_id"] != plan["plan_id"] and new["confirmed_at"] is None
