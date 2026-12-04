import pytest

from tests.integration.test_workflow import workflow


@pytest.mark.parametrize(("scenario", "failed_step", "reviews", "conclusion"), [
    ("bad-spec", "specify", (), "fail"),
    ("bad-plan", "plan", ("review-spec",), "fail"),
    ("bad-tasks", "tasks", ("review-spec", "review-plan"), "fail"),
    ("bad-dependency", "tasks", ("review-spec", "review-plan"), "fail"),
    ("unknown-dependency", "tasks", ("review-spec", "review-plan"), "fail"),
    ("bad-implementation", "implement", ("review-spec", "review-plan"), "unverified"),
])
def test_bad_outputs_do_not_advance(tmp_path, scenario, failed_step, reviews, conclusion):
    with workflow(tmp_path, scenario) as demo:
        demo.start()
        for step in reviews:
            demo.wait_for(step=step)
            demo.decide()
        final = demo.finish(4)
        assert final["step_id"] == failed_step
        event = demo.events("gate_receipt")[-1]
        operation = demo.store.read_operation(event["details"]["operation_id"])
        receipt = operation["receipts"][0]
        assert receipt["conclusion"] == conclusion
        log = demo.store.read_evidence("demo", receipt["log_evidence_id"])["content"]
        assert log
        if conclusion == "fail":
            start, end = receipt["error_range"]
            assert log[start:end]
