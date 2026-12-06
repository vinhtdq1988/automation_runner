from dataclasses import asdict, replace
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
import stat
from subprocess import CompletedProcess

from tests.fixtures.wsx_demo import load_runner
from tests.integration.test_workflow import workflow
from wsx.cli import main
from wsx.config import canonical_json, config_digest
from wsx.snapshots import load


def snapshot(demo, target, path=None, *, historical=False, run_id="demo"):
    args = ["--state-dir", str(demo.state), "review-snapshot", "--run", run_id, "--target", target["target_id"],
            "--version", target["version_digest"]]
    if historical:
        args.append("--historical")
    if path is not None:
        args.extend(("--path", path))
    output = StringIO()
    with redirect_stdout(output):
        code = main(args)
    return CompletedProcess(args, code, stdout=output.getvalue())


def test_uses_verified_snapshot_and_rejects_old_target(tmp_path):
    with workflow(tmp_path / "Thử nghiệm") as demo:
        demo.start()
        target = demo.wait_for(step="review-spec")["target"]
        checkpoint = demo.store.read_run("demo")["checkpoint"]
        result = snapshot(demo, target)
        assert result.returncode == 0, result.stdout
        manifest = json.loads(result.stdout)
        assert manifest["schema_version"] == 1
        assert manifest["target_id"] == target["target_id"]
        assert manifest["version_digest"] == target["version_digest"]
        item, = manifest["files"]
        worktree_path = demo.root / "repo" / item["path"]
        previous = worktree_path.read_bytes()
        try:
            worktree_path.write_text("Bản đã chỉnh sửa", encoding="utf-8")
            result = snapshot(demo, target, item["path"])
            assert result.returncode == 0, result.stdout
            file = json.loads(result.stdout)["file"]
            assert file["text"].encode("utf-8") == previous
            assert item == {key: value for key, value in file.items() if key != "text"}
            assert item["sha256"] == sha256(previous).hexdigest()
            assert snapshot(demo, target, "../owner_key").returncode == 2
            assert demo.store.read_run("demo")["checkpoint"]["decision_ids"] == checkpoint["decision_ids"]
            assert demo.store.current_review("demo") == target
        finally:
            worktree_path.write_bytes(previous)
        demo.decide()
        demo.wait_for(step="review-plan")
        assert snapshot(demo, target).returncode == 2
        demo.decide()
        assert demo.finish(0)["state"] == "completed"
        assert len(demo.events("gate_receipt")) == 4
        assert len(demo.events("review_decision")) == 2


def test_corrupt_snapshot_is_rejected(tmp_path):
    with workflow(tmp_path) as demo:
        demo.start()
        target = demo.wait_for(step="review-spec")["target"]
        original = load(demo.store, "demo", target["snapshot_evidence_id"])
        entry, = original.manifest
        path = original.directory / entry.path
        path.chmod(stat.S_IREAD | stat.S_IWRITE)
        path.write_bytes(b"broken")
        assert snapshot(demo, target, entry.path).returncode == 2
        assert snapshot(demo, target).returncode == 2
        assert snapshot(demo, target, entry.path, historical=True).returncode == 2
        assert snapshot(demo, target, historical=True).returncode == 2


def test_historical_snapshot_is_bound_to_saved_run_target_and_hash(tmp_path):
    with workflow(tmp_path) as demo:
        demo.start()
        old = demo.wait_for(step="review-spec")["target"]
        original = json.loads(snapshot(demo, old).stdout)
        item, = original["files"]
        demo.decide()
        current = demo.wait_for(step="review-plan")["target"]
        assert snapshot(demo, old).returncode == 2
        assert snapshot(demo, current).returncode == 0
        history = snapshot(demo, old, historical=True)
        assert history.returncode == 0, history.stdout
        assert json.loads(history.stdout) == original
        preview = snapshot(demo, old, item["path"], historical=True)
        assert preview.returncode == 0, preview.stdout
        assert sha256(json.loads(preview.stdout)["file"]["text"].encode()).hexdigest() == item["sha256"]
        assert snapshot(demo, old, "../owner_key", historical=True).returncode == 2
        assert snapshot(demo, {**old, "version_digest": current["version_digest"]}, historical=True).returncode == 2
        assert snapshot(demo, {**old, "target_id": current["target_id"]}, historical=True).returncode == 2

        store = demo.store
        runner = load_runner(store, demo.task, "other")
        agent_steps = [step for step in runner.workflow.steps if step.role == "agent"]
        store.create_run(runner.task, runner.workflow, run_id="other",
                         allowed_invocations=[step.invocation for step in agent_steps],
                         gate_versions={step.gate_id: (step.gate_version,) for step in agent_steps})
        wrong_run = snapshot(demo, old, historical=True, run_id="other")
        assert wrong_run.returncode == 2
        assert "bản duyệt lịch sử" in json.loads(wrong_run.stdout)["error"]
        assert demo.store.current_review("demo") == current


def test_preview_limits_verified_file(tmp_path):
    with workflow(tmp_path) as demo:
        demo.start()
        target = demo.wait_for(step="review-spec")["target"]
        original = load(demo.store, "demo", target["snapshot_evidence_id"])
        entry, = original.manifest
        oversized = b"x" * (1024 * 1024 + 1)
        path = original.directory / entry.path
        path.chmod(stat.S_IREAD | stat.S_IWRITE)
        path.write_bytes(oversized)
        record = json.loads(demo.store.read_evidence("demo", original.evidence_id)["content"])
        record["manifest"] = [asdict(replace(entry, sha256=sha256(oversized).hexdigest()))]
        record["sha256"] = config_digest(record["manifest"])
        target["version_digest"] = record["sha256"]
        target["snapshot_evidence_id"] = demo.store.register_evidence("demo", canonical_json(record).encode())
        with demo.store._transaction() as conn:
            conn.execute("UPDATE review_targets SET target=? WHERE run_id=?", (canonical_json(target), "demo"))
        manifest = snapshot(demo, target)
        assert manifest.returncode == 0
        assert json.loads(manifest.stdout)["files"][0]["size_bytes"] == len(oversized)
        result = snapshot(demo, target, entry.path)
        assert result.returncode == 2
        assert "1048576" in json.loads(result.stdout)["error"]


def test_read_only_command_does_not_initialize_missing_store(tmp_path):
    missing = tmp_path / "missing"
    code = main(["--state-dir", str(missing), "review-snapshot", "--run", "demo",
                 "--target", "target", "--version", "version"])
    assert code == 2
    assert not missing.exists()
