import contextlib
import json
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic, sleep
from uuid import uuid4

import pytest

from tests.fixtures.wsx_demo import create_demo
from wsx.snapshots import load
from wsx.state import StateStore


class Workflow:
    def __init__(self, root: Path, scenario: str):
        self.root = root
        self.task = create_demo(root, scenario)
        self.state = root / "state"
        entry = Path(sys.executable).with_name("wsx.exe" if os.name == "nt" else "wsx")
        command = [str(entry)] if entry.is_file() else [sys.executable, "-m", "wsx.cli"]
        self.command = [*command, "--state-dir", str(self.state)]
        self.process = None

    def cli(self, *args):
        return subprocess.run([*self.command, *map(str, args)], capture_output=True, text=True, timeout=10)

    def start(self):
        self.process = subprocess.Popen(
            [*self.command, "start", "--task", str(self.task), "--run-id", "demo"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )

    def status(self):
        result = self.cli("status", "--run", "demo")
        return json.loads(result.stdout) if result.stdout else {"error": result.stderr}

    def wait_for(self, *, step=None, state="awaiting_review", new_target=None):
        end = monotonic() + 12
        while monotonic() < end:
            view = self.status()
            if (view.get("state") == state and (step is None or view["step_id"] == step)
                    and (new_target is None or view["target"]["target_id"] != new_target)):
                return view
            if view.get("state") in ("handed_off", "rejected", "completed"):
                break
            if self.process.poll() is not None:
                raise AssertionError(self.process.communicate(timeout=5))
            sleep(0.04)
        raise AssertionError(view)

    def request(self, action="approve", *, evidence=None, reason=None):
        path = self.root / f"request-{uuid4().hex}.json"
        args = ["request", "--run", "demo", "--action", action, "--out", path]
        if evidence is not None:
            args += ["--evidence", evidence]
        if reason:
            args += ["--reason", reason]
        result = self.cli(*args)
        assert result.returncode == 0, result.stdout
        return path

    def sign(self, request, key=None):
        result = subprocess.run(["ssh-keygen", "-Y", "sign", "-f", str(key or self.root / "owner_key"),
                                 "-n", "wsx-control", str(request)], capture_output=True, timeout=5)
        assert result.returncode == 0, result.stderr
        return request.with_suffix(".json.sig")

    def submit(self, request, signature, *, evidence=None):
        args = ["submit", "--request", request, "--signature", signature]
        if evidence:
            args += ["--evidence", evidence]
        result = self.cli(*args)
        return result.returncode, json.loads(result.stdout)

    def decide(self, action="approve", *, evidence=None, reason=None):
        request = self.request(action, evidence=evidence, reason=reason)
        signature = self.sign(request)
        code, result = self.submit(request, signature, evidence=evidence)
        assert code == 0, result
        return request, signature

    def finish(self, code):
        output, error = self.process.communicate(timeout=10)
        assert self.process.returncode == code, (output, error)
        created, final = map(json.loads, output.splitlines())
        assert created == {"run_id": "demo"}
        return final

    @property
    def store(self):
        return StateStore(self.state)

    def events(self, kind):
        return self.store.history("demo", kind=kind)


@contextlib.contextmanager
def workflow(root, scenario="happy-path"):
    demo = Workflow(root, scenario)
    try:
        yield demo
    finally:
        if demo.process is not None and demo.process.poll() is None:
            demo.process.kill()
            demo.process.communicate(timeout=5)


@pytest.mark.parametrize("scenario", ["happy-path", "english-spec"])
def test_six_steps_and_durable_evidence(tmp_path, scenario):
    with workflow(tmp_path, scenario) as demo:
        demo.start()
        for step in ("review-spec", "review-plan"):
            demo.wait_for(step=step)
            demo.decide()
        final = demo.finish(0)
        assert final["state"] == "completed"
        intents = demo.events("session_intent")
        assert [event["details"]["step_id"] for event in intents] == ["specify", "plan", "tasks", "implement"]
        assert len(demo.events("session_receipt")) == 8
        assert [event["details"]["step_id"] for event in demo.events("review_decision")] == [
            "review-spec", "review-plan",
        ]
        gates = demo.events("gate_receipt")
        assert len(gates) == 4
        for event in gates:
            evidence = demo.store.read_operation(event["details"]["operation_id"])["receipts"][0]
            assert evidence["conclusion"] == "pass"
            assert load(demo.store, "demo", evidence["output_evidence_id"]).sha256 == evidence["snapshot_sha256"]
        for event in demo.events("review_decision"):
            details = event["details"]
            snapshot = load(demo.store, "demo", details["snapshot_evidence_id"])
            assert snapshot.sha256 == details["version_digest"]
            result = json.loads(demo.store.read_evidence("demo", details["gate_evidence_id"])["content"])
            assert result["snapshot_sha256"] == snapshot.sha256
            assert len(event["evidence_ids"]) == 4


def test_depends_on_rejected_before_launch(tmp_path):
    with workflow(tmp_path) as demo:
        task = json.loads(demo.task.read_bytes())
        task["depends_on"] = ["earlier"]
        demo.task.write_text(json.dumps(task), encoding="utf-8")
        result = demo.cli("start", "--task", demo.task)
        assert result.returncode == 2
        assert "depends_on" in json.loads(result.stdout)["error"]
        assert not (demo.state / "fixture").exists()


def test_sample_handoff_has_recipient_and_evidence(tmp_path):
    with workflow(tmp_path, "bad-implementation") as demo:
        demo.start()
        for step in ("review-spec", "review-plan"):
            demo.wait_for(step=step)
            demo.decide()
        handoff = demo.finish(4)["handoff"]
        assert handoff["recipient"] == "demo-owner"
        assert handoff["supplemental_requirements"]
        assert handoff["job_id"]
        for result in handoff["verified_results"]:
            for evidence_id in result["evidence_ids"]:
                assert demo.store.read_evidence("demo", evidence_id)
