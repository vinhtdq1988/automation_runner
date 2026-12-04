"""Nghiệm thu SC-002 với đồng hồ và biên nhận điều khiển được."""

from dataclasses import replace
from hashlib import sha256
import json
import sqlite3

import pytest

from tests.fixtures.wsx_demo import Demo, create_demo, load_runner
from wsx.gates.execution import GateResult
from wsx.handoff import read_handoff, record_stop_evidence
from wsx.state import StateStore
from wsx.supervisor import Operation, Supervisor


RUN = "limits"


class LimitsDemo(Demo):
    def __init__(self, store, task, *, stall, mode, cost):
        super().__init__(store, RUN, task, "happy-path")
        self.stall = stall
        self.mode = mode
        self.cost = cost
        self.starts = []
        self.sequence = 1

    def __call__(self, raw, timeout):
        result = json.loads(super().__call__(raw, timeout))
        if result["method"] == "capabilities" and self.mode != "metered":
            operation = self.store.history(RUN, kind="session_intent")[-1]["details"]
            result["cost"] = {"mode": self.mode}
            if self.mode == "bounded":
                result["cost"].update(source="fixture-cost", currency="USD", ceiling_microunits=10,
                                      operation_id=operation["operation_id"], evidence_ids=result["evidence_ids"])
        return json.dumps(result).encode()

    def session(self, request):
        method = request["method"]
        if method == "start":
            self.starts.append(request["request"])
            if len(self.starts) == 2 and self.stall == "absent-retry":
                receipt = {"state": "not_started", "sequence": 1, "receipt_id": "absent"}
                return {**receipt, "evidence_ids": [self.evidence({**request, **receipt})]}
        if len(self.starts) != 1 or method == "start" or self.stall in (None, "absent-retry"):
            return super().session(request)

        identity = {key: request[key] for key in ("run_id", "step_id", "attempt_id", "operation_id")}
        stored = self.store.read_operation(request["operation_id"])
        self.sequence += 1
        stopping = method == "stop"
        safe = stopping and self.stall != "unconfirmed"
        state = "stopped_safe" if safe else "running"
        result = {**identity, "state": state, "sequence": self.sequence, "progress_sequence": 1,
                  "receipt_id": f"watch-{self.sequence}", "job_id": stored["job_id"],
                  "session_id": stored["session_id"]}
        proof = self.evidence(result)
        result.update(evidence_ids=[proof], cost_receipt={
            **{key: result[key] for key in ("operation_id", "attempt_id", "sequence", "receipt_id")},
            "total_microunits": self.cost, "final": safe,
            "source": "fixture-cost", "currency": "USD", "evidence_ids": [proof],
        })
        if safe:
            result.update(process_evidence_id=proof, pending_effects_evidence_id=proof, pending_effects=False)
            if self.stall == "missing":
                result["output_evidence_id"] = self.evidence({
                    **identity, "job_id": stored["job_id"], "session_id": stored["session_id"],
                    "status": "missing", "manifest": [],
                })
        return result


def exercise(tmp_path, *, errors=(), stall=None, mode="metered", retries=2,
             cost=0, expire_in_gate=False):
    task_path = create_demo(tmp_path)
    task = json.loads(task_path.read_bytes())
    task["limits"].update(max_retries=retries, max_active_seconds=4, max_cost_microunits=10)
    task_path.write_text(json.dumps(task), encoding="utf-8")
    store = StateStore(tmp_path / "state")
    runner = load_runner(store, task_path, RUN)
    first, *following = runner.workflow.steps
    runner.workflow = replace(runner.workflow, steps=(replace(first, silence_timeout_seconds=2), *following))
    demo = LimitsDemo(store, runner.task, stall=stall, mode=mode, cost=cost)
    runner.supervisor = Supervisor(runner.task, demo)
    elapsed = 0
    gate_timeouts = []

    def wait(seconds):
        nonlocal elapsed
        elapsed += round(seconds * 1_000_000_000)

    def gate(inputs, timeout):
        gate_timeouts.append(timeout)
        if expire_in_gate:
            wait(4 - elapsed / 1e9)
            raise TimeoutError
        ordinal = store.read_attempt(RUN, inputs.operation.attempt_id)["ordinal"]
        if ordinal <= len(errors):
            error = errors[ordinal - 1]
            return GateResult("fail", ("fixture failure",), b"prefix:" + error + b":suffix",
                              error_range=(7, 7 + len(error)))
        return GateResult("pass", ("fixture pass",))

    runner.clock = lambda: elapsed
    runner.wait = wait
    runner.poll_seconds = 1
    runner.gates.gates[(first.gate_id, first.gate_version)] = gate
    result = runner.start(RUN, lambda _: None)
    receipts = []
    for event in store.history(RUN, kind="gate_receipt"):
        operation = store.read_operation(event["details"]["operation_id"])
        receipts.extend(operation["receipts"])
    return result, demo, receipts, gate_timeouts


def assert_handoff(result, demo, reason, retries):
    handoff = result["handoff"]
    assert handoff["reason"] == reason
    assert result["usage"]["retries"] == handoff["usage"]["retries"] == retries
    assert handoff["run_id"] == RUN
    assert handoff["step_id"] == result["step_id"]
    assert handoff["recipient"] == "demo-owner"
    for name in ("handoff_id", "attempt_id", "explanation", "last_state", "open_items", "rerun_risks"):
        assert handoff[name]
    assert bool(handoff["supplemental_requirements"]) == (reason == "missing_evidence")
    if demo.starts:
        assert handoff["job_id"] == result["attempt"]["job_id"]
        assert handoff["session_id"] == result["attempt"]["session_id"]
        assert handoff["last_job_state"] == result["attempt"]["observed_state"]
    for reference in handoff["evidence_ids"]:
        assert demo.store.read_evidence(RUN, reference)
    return handoff


@pytest.mark.parametrize(("errors", "max_retries", "conclusions", "reason", "starts"), [
    ([b"new failure"], 2, ["fail", "pass"], "time_limit", 2),
    ([b"same\r\n", b"same\r\n"], 2, ["fail", "fail"], "repeated_failure", 2),
    ([b"same 12:01", b"same 12:02"], 2, ["fail", "fail", "pass"], "time_limit", 3),
    ([b"first", b"second"], 1, ["fail", "fail"], "retry_limit", 2),
    ([b"last chance"], 1, ["fail", "pass"], "time_limit", 2),
], ids=["new-failure", "identical-bytes", "different-timestamp", "retry-exhausted", "last-retry-passes"])
def test_gate_failures(tmp_path, errors, max_retries, conclusions, reason, starts):
    result, demo, receipts, _ = exercise(tmp_path, errors=errors, retries=max_retries)
    assert len(demo.starts) == starts
    assert {call["operation"]["step_id"] for call in demo.starts} == {"specify"}
    assert len({call["operation"]["attempt_id"] for call in demo.starts}) == starts
    assert [receipt["conclusion"] for receipt in receipts] == conclusions
    handoff = assert_handoff(result, demo, reason, starts - 1)
    assert [item["summary"] for item in handoff["verified_results"]] == conclusions
    comparisons = demo.store.history(RUN, kind="failure_comparison")
    for index, event in enumerate(comparisons):
        details = event["details"]
        segment = details["segment"]
        assert segment["sha256"] == sha256(errors[index]).hexdigest()
        assert segment["log_evidence_id"] == receipts[index]["log_evidence_id"]
        assert [item["matches"] for item in details["comparisons"]] == [
            prior == errors[index] for prior in errors[:index]
        ]
        if index + 1 < starts:
            diagnostic, = demo.starts[index + 1]["diagnostics"]
            assert errors[index].decode() in diagnostic
            assert segment["log_evidence_id"] in diagnostic
            assert segment["attempt_id"] in diagnostic


@pytest.mark.parametrize(("stall", "conclusions", "reason", "starts"), [
    ("unconfirmed", [], "missing_evidence", 1),
    ("missing", ["fail", "pass"], "time_limit", 2),
    ("unknown-output", ["unverified"], "missing_evidence", 1),
])
def test_stalled_sessions(tmp_path, stall, conclusions, reason, starts):
    result, demo, receipts, _ = exercise(tmp_path, stall=stall)
    assert [receipt["conclusion"] for receipt in receipts] == conclusions
    assert len(demo.starts) == starts
    handoff = assert_handoff(result, demo, reason, starts - 1)
    operation = demo.starts[0]["operation"]
    stops = demo.store.history(RUN, kind="stop_evidence")
    assert len(stops) == 1
    assert stops[0]["details"]["operation_id"] == operation["operation_id"]
    decisions = demo.store.history(RUN, kind="session_liveness")
    assert any(event["details"]["action"] == "stop"
               and event["details"]["operation_id"] == operation["operation_id"] for event in decisions)
    if stall == "unconfirmed":
        assert handoff["last_job_state"] == "running"
        assert stops[0]["details"]["evidence_id"] in handoff["evidence_ids"]
        late_ref = record_stop_evidence(demo.store, Operation(**operation),
                                        response={"state": "unverified"}, late=True)
        assert late_ref in read_handoff(demo.store, RUN)["evidence_ids"]
    else:
        assert receipts[0]["attempt_id"] == operation["attempt_id"]
        assert receipts[0]["input_kind"] == "attempt_output"
        assert receipts[0]["output_status"] == ("missing" if stall == "missing" else "unverified")
        assert demo.store.read_evidence(RUN, receipts[0]["output_evidence_id"])
        attempt = demo.store.read_attempt(RUN, operation["attempt_id"])
        assert attempt["state"] == "stopped_safe"
        if starts == 2:
            assert receipts[0]["log_evidence_id"] in demo.starts[1]["diagnostics"][0]


@pytest.mark.parametrize("where", ["review", "gate"])
def test_time_limit_applies_while_waiting(tmp_path, where):
    result, demo, receipts, timeouts = exercise(tmp_path, expire_in_gate=where == "gate")
    handoff = assert_handoff(result, demo, "time_limit", 0)
    assert result["usage"]["active_ns"] == 4_000_000_000
    timeout, = timeouts
    assert 0 < timeout <= 3
    if where == "gate":
        assert handoff["last_state"] == "gate_pending"
        assert receipts[0]["conclusion"] == "unverified"
        assert receipts[0]["stopped"] is False
    else:
        assert handoff["last_state"] == "awaiting_review"
        assert receipts[0]["conclusion"] == "pass"


def test_cost_limit_stops_running_job(tmp_path):
    result, demo, receipts, _ = exercise(tmp_path, stall="cost", cost=10)
    handoff = assert_handoff(result, demo, "cost_limit", 0)
    assert not receipts
    assert len(demo.starts) == 1
    assert handoff["usage"]["cost_microunits"] == 10
    stop, = demo.store.history(RUN, kind="stop_evidence")
    assert stop["details"]["late"] is True
    assert stop["details"]["evidence_id"] in handoff["evidence_ids"]
    assert handoff["last_job_state"] == "stopped_safe"


@pytest.mark.parametrize("mode", ["metered", "bounded", "unverified"])
def test_admit_only_verified_cost_capabilities(tmp_path, mode):
    result, demo, receipts, _ = exercise(tmp_path, mode=mode)
    admissions = demo.store.history(RUN, kind="cost_admission")
    if mode == "unverified":
        assert_handoff(result, demo, "missing_evidence", 0)
        assert demo.starts == receipts == admissions == []
    else:
        assert_handoff(result, demo, "time_limit", 0)
        admission, = admissions
        assert len(demo.starts) == 1
        assert admission["details"]["mode"] == mode
        assert admission["checkpoint"]["reserved_microunits"] == (10 if mode == "bounded" else 0)
        assert result["usage"]["reserved_microunits"] == 0
        assert result["usage"]["cost_microunits"] == 2


def test_verified_absence_releases_retry_slot_without_charging_it(tmp_path):
    result, demo, receipts, _ = exercise(tmp_path, errors=[b"new error"], stall="absent-retry", retries=1)
    assert len(demo.starts) == 2
    assert [receipt["conclusion"] for receipt in receipts] == ["fail"]
    assert result["handoff"]["reason"] == "missing_evidence"
    assert result["handoff"]["last_job_state"] == "not_started"
    assert result["usage"]["retries"] == 0
    operation = demo.starts[-1]["operation"]["operation_id"]
    with sqlite3.connect(demo.store.path) as conn:
        assert conn.execute("SELECT * FROM retry_reservations WHERE operation_id=?", (operation,)).fetchone() is None
