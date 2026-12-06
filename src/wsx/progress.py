"""Bản đọc tiến trình nhất quán cho bảng wsx."""

from collections import defaultdict
from contextlib import nullcontext
from hashlib import sha256
import json

from wsx.adapters.speckit import STAGES
from wsx.config import canonical_json
from wsx.reviews import ReviewInbox, match_target, parse_request
from wsx.state import StateStore


def _has_decision(conn, run_id: str, target: dict) -> bool:
    rows = conn.execute("SELECT data FROM review_requests WHERE run_id=? AND target_id=? AND result IS NULL",
                        (run_id, target["target_id"]))
    for row in rows:
        try:
            match_target(parse_request(row["data"]), target)
        except (ValueError, KeyError, TypeError):
            continue
        return True
    return False


def _import_gate(conn, run_id: str) -> dict | None:
    if StateStore._table_exists(conn, "spec_imports"):
        row = conn.execute("SELECT document FROM spec_imports WHERE run_id=?", (run_id,)).fetchone()
        if row:
            return json.loads(row["document"])
    return None


def _read_decisions(conn, run_id: str, current_sequence: int) -> tuple[list[dict], str]:
    transitions = {
        "retry_ready": ("retry", "Gate chưa đạt và còn ngân sách thử lại"),
        "review_opened": ("await_review", "Đã mở bản duyệt"),
        "step_ready": ("advance", "Gate đã đạt"),
        "completed": ("complete", "Đã hoàn tất workflow"),
        "handoff": ("hand_off", "Lượt cần người phụ trách xử lý"),
    }
    events = []
    gates = {}
    intents = {}
    latest = None
    complete = True
    last_sequence = -1
    imported = _import_gate(conn, run_id)
    for row in conn.execute("SELECT * FROM events WHERE run_id=? ORDER BY sequence", (run_id,)):
        sequence, kind = row["sequence"], row["kind"]
        complete &= sequence == last_sequence + 1 and (sequence != 0 or kind == "run_created")
        last_sequence = sequence
        details = json.loads(row["details"])
        at = json.loads(row["checkpoint"])
        gate = None
        attempt = at["attempt_id"]
        step = at["step_id"]
        if kind == "gate_intent":
            intents[details["operation_id"]] = details
            if details["input_kind"] != "review_revision":
                continue
            decision, reason = "recheck_review", "Kiểm tra bản sửa có chữ ký"
            gate = {**details, "conclusion": None}
        elif kind == "gate_receipt":
            intent = intents.get(details["operation_id"])
            record = (imported["receipts"][0] if imported and imported["receipts"]
                      and imported["operation_id"] == details["operation_id"] else None)
            if record is None:
                saved = conn.execute("SELECT response FROM receipts WHERE run_id=? AND operation_id=? AND receipt_id=?",
                                     (run_id, details["operation_id"], details["receipt_id"])).fetchone()
                record = json.loads(saved["response"]) if saved else None
            if intent is None or record is None:
                complete = False
                continue
            latest = {**record, "attempt_id": intent.get("attempt_id"), "event_sequence": sequence}
            gates[sha256(canonical_json(record).encode("utf-8")).hexdigest()] = latest
            continue
        elif kind == "review_decision":
            decision = details.get("action")
            if decision not in ("approve", "reject"):
                complete = False
                continue
            reason = "Đã duyệt phiên bản" if decision == "approve" else "Đã từ chối phiên bản"
            step = details["step_id"]
            gate = gates.get(details.get("gate_evidence_id"))
        elif kind in transitions:
            decision, reason = transitions[kind]
            gate = gates.get(details.get("gate_evidence_id"))
            if gate is None and kind in ("retry_ready", "handoff") and latest and latest["step_id"] == step:
                gate = latest
            if kind == "retry_ready":
                reason = details.get("diagnostic") or reason
            elif kind == "handoff":
                reason = details.get("explanation") or reason
            if kind in ("step_ready", "completed") and gate is None:
                complete = False
        else:
            continue
        evidence = set(StateStore._evidence_ids(conn, run_id, sequence))
        if gate:
            attempt = gate["attempt_id"]
            step = gate["step_id"] if kind in ("step_ready", "completed", "retry_ready") else step
            if "event_sequence" in gate:
                evidence.update(StateStore._evidence_ids(conn, run_id, gate["event_sequence"]))
        events.append({"run_id": run_id, "step_id": step, "attempt_id": attempt,
                       "gate_execution_id": gate["gate_execution_id"] if gate else None, "event_id": str(sequence),
                       "result": gate.get("conclusion") if gate else None, "decision": decision,
                       "reason": reason, "evidence_ids": sorted(evidence)})
    completeness = "complete" if complete and last_sequence == current_sequence else "partial" if events else "unknown"
    return events, completeness


def _read_attempts(conn, run_id: str, checkpoint: dict) -> tuple[dict, dict]:
    retry_reasons = {}
    gate_intents = {}
    for event in conn.execute(
        "SELECT sequence, kind, checkpoint, details FROM events WHERE run_id=? "
        "AND kind IN ('retry_ready', 'gate_intent') ORDER BY sequence", (run_id,),
    ):
        at = json.loads(event["checkpoint"])
        details = json.loads(event["details"])
        if event["kind"] == "retry_ready":
            retry_reasons[at["attempt_id"]] = details.get("diagnostic")
        else:
            gate_intents[details["gate_execution_id"]] = (at["step_id"], event["sequence"])

    attempts = defaultdict(list)
    by_id = {}
    for row in conn.execute(
        "SELECT attempts.*, (SELECT response FROM receipts WHERE operation_id=operations.operation_id "
        "AND run_id=attempts.run_id ORDER BY ordinal DESC LIMIT 1) AS receipt "
        "FROM attempts JOIN operations USING(attempt_id, run_id) "
        "WHERE attempts.run_id=? AND operations.kind='session' AND EXISTS ("
        "SELECT 1 FROM receipts WHERE operation_id=operations.operation_id AND run_id=attempts.run_id "
        "AND json_extract(response, '$.state') IN ('running', 'finished', 'stopped_safe')) "
        "ORDER BY attempts.step_id, attempts.ordinal", (run_id,),
    ):
        step_attempts = attempts[row["step_id"]]
        attempt = {
            "attempt_id": row["attempt_id"], "ordinal": len(step_attempts) + 1,
            "state": json.loads(row["receipt"])["state"],
            "retry_reason": retry_reasons.get(row["attempt_id"]),
            "is_current": row["attempt_id"] == checkpoint["attempt_id"], "checks": [],
        }
        step_attempts.append(attempt)
        by_id[row["attempt_id"]] = attempt

    gate_by_evidence = {}
    for gate in conn.execute(
        "SELECT operations.*, attempts.step_id, r.response, r.event_sequence FROM operations "
        "JOIN attempts USING(attempt_id, run_id) LEFT JOIN receipts r ON r.operation_id=operations.operation_id "
        "AND r.run_id=operations.run_id AND r.ordinal=(SELECT MAX(ordinal) FROM receipts "
        "WHERE operation_id=operations.operation_id AND run_id=operations.run_id) "
        "WHERE operations.run_id=? AND operations.kind='gate' ORDER BY operations.rowid", (run_id,),
    ):
        gate_id = gate["gate_execution_id"]
        receipt = json.loads(gate["response"]) if gate["response"] else {}
        if receipt:
            gate_by_evidence[sha256(gate["response"].encode("utf-8")).hexdigest()] = gate_id
        attempt = by_id.get(gate["attempt_id"])
        if attempt is None:
            continue
        input_kind = json.loads(gate["request"])["input_kind"]
        step, intent_sequence = gate_intents.get(gate_id, (None, None))
        evidence = sorted({ref for sequence in (intent_sequence, gate["event_sequence"]) if sequence is not None
                           for ref in StateStore._evidence_ids(conn, run_id, sequence)})
        attempt["checks"].append({
            "gate_execution_id": gate_id, "source_step_id": gate["step_id"],
            "review_step_id": step if input_kind == "review_revision" else None,
            "input_kind": input_kind, "conclusion": receipt.get("conclusion"), "evidence_ids": evidence,
        })
    if imported := _import_gate(conn, run_id):
        for reference in imported.get("receipts", []):
            gate_by_evidence[sha256(canonical_json(reference).encode("utf-8")).hexdigest()] = imported["gate_execution_id"]
    return attempts, gate_by_evidence


def _decision_history(conn, run_id: str, current: dict | None) -> dict:
    decisions = {}
    priority = {"invalid": 0, "pending": 1, "applied": 2}
    for row in conn.execute("SELECT * FROM review_requests WHERE run_id=? ORDER BY rowid", (run_id,)):
        try:
            request = parse_request(row["data"])
            if (request["run_id"], request["target_id"], request["request_id"]) != (
                run_id, row["target_id"], row["request_id"],
            ) or request["action"] not in ("approve", "reject", "revise"):
                continue
            if row["result"] is None:
                if not current:
                    continue
                match_target(request, current)
                result = {"status": "pending"}
            else:
                result = json.loads(row["result"])
        except (ValueError, KeyError, TypeError):
            continue
        key = request["target_id"], request["version_digest"]
        status = result.get("status")
        if status in priority and (key not in decisions or priority[status] >= priority[decisions[key]["status"]]):
            decisions[key] = {field: request[field] for field in ("request_id", "target_id", "version_digest", "action")}
            decisions[key].update(status=status, gate_execution_id=result.get("gate_execution_id"))
    return decisions


def _read_reviews(conn, run_id: str, current: dict | None, gate_by_evidence: dict) -> dict:
    decisions = _decision_history(conn, run_id, current)
    reviews = defaultdict(list)
    previous = {}
    current_key = (current["target_id"], current["version_digest"]) if current else None
    for event in conn.execute(
        "SELECT sequence, kind, details FROM events WHERE run_id=? "
        "AND kind IN ('review_opened', 'review_decision') ORDER BY sequence", (run_id,),
    ):
        target = json.loads(event["details"])
        key = target.get("target_id"), target.get("version_digest")
        if not all(key) or not target.get("step_id"):
            continue
        step_reviews = reviews[target["step_id"]]
        if event["kind"] == "review_decision":
            review = previous.get(key)
            action = target.get("action")
            if review and action in ("approve", "reject"):
                review["validity"] = "approved" if action == "approve" else "rejected"
                if target.get("request_id"):
                    review["decision"] = {
                        "request_id": target["request_id"], "target_id": key[0], "version_digest": key[1],
                        "action": action, "status": "applied", "gate_execution_id": None,
                    }
            continue
        if step_reviews and step_reviews[-1]["validity"] == "unknown":
            step_reviews[-1]["validity"] = "superseded"
        decision = decisions.get(key)
        validity = "current" if key == current_key else "unknown"
        if decision and decision["status"] == "applied":
            validity = {"approve": "approved", "reject": "rejected", "revise": "superseded"}[decision["action"]]
        review = {
            "target_id": key[0], "version_digest": key[1], "ordinal": len(step_reviews) + 1,
            "validity": validity, "decision": decision,
            "gate_execution_id": gate_by_evidence.get(target.get("gate_evidence_id")),
            "can_open_snapshot": (
                (bool(target.get("attempt_id")) or target.get("gate_evidence_id") in gate_by_evidence)
                and isinstance(target.get("paths"), list)
                and target.get("snapshot_evidence_id") in StateStore._evidence_ids(conn, run_id, event["sequence"])
            ),
        }
        step_reviews.append(review)
        previous[key] = review
    return reviews


def _read_stages(conn, run_id: str, checkpoint: dict, sequence: int, state: str, target: dict | None) -> list[dict]:
    row = conn.execute("SELECT declaration FROM workflows WHERE run_id=?", (run_id,)).fetchone()
    if not row:
        return []
    workflow = json.loads(row["declaration"])
    if workflow["adapter_id"] != "speckit":
        return []
    steps = sorted(workflow["steps"], key=lambda step: step["order"])
    step_orders = {step["step_id"]: step["order"] for step in steps}
    current = checkpoint["step_id"]
    completed = set()
    touched = {row["step_id"] for row in conn.execute("SELECT step_id FROM attempts WHERE run_id=?", (run_id,))}
    previous_step = None
    previous_sequence = -1
    uninterrupted = True
    for index, event in enumerate(conn.execute(
        "SELECT sequence, kind, checkpoint, details FROM events WHERE run_id=? ORDER BY sequence", (run_id,),
    )):
        kind = event["kind"]
        step = json.loads(event["checkpoint"])["step_id"]
        uninterrupted &= event["sequence"] == index and (index != 0 or kind == "run_created")
        if kind != "run_created":
            touched.add(step)
        if kind not in ("review_decision", "step_ready", "review_opened", "completed"):
            previous_step, previous_sequence = step, event["sequence"]
            continue
        details = json.loads(event["details"])
        if kind == "review_decision" and details.get("action") == "approve":
            completed.add(details.get("step_id"))
        elif kind in ("step_ready", "review_opened") and details.get("gate_evidence_id"):
            if (previous_step is not None and event["sequence"] == previous_sequence + 1
                    and step_orders.get(step, 0) == step_orders.get(previous_step, 0) + 1):
                completed.add(previous_step)
        elif kind == "completed" and details.get("gate_evidence_id"):
            completed.add(step)
        previous_step, previous_sequence = step, event["sequence"]
    uninterrupted &= previous_step is not None and previous_sequence == sequence

    completed.update(row["step_id"] for row in conn.execute(
        "SELECT DISTINCT attempts.step_id FROM receipts JOIN operations USING(operation_id) "
        "JOIN attempts USING(attempt_id) WHERE receipts.run_id=? AND operations.kind='gate' "
        "AND json_extract(receipts.response, '$.input_kind')='attempt_output' "
        "AND json_extract(receipts.response, '$.conclusion')='pass'", (run_id,),
    ))

    def step_state(step: dict) -> str:
        step_id = step["step_id"]
        if step_id == current and state in ("rejected", "handed_off"):
            return state
        if step_id in completed:
            return "completed"
        if step_id == current and state not in ("unknown", "completed"):
            return state
        if (uninterrupted and step_id == current and checkpoint["state"] == "ready"
                and checkpoint["attempt_id"] is None):
            return "not_started"
        if uninterrupted and step["order"] > step_orders.get(current, len(steps)) and step_id not in touched:
            return "not_started"
        return "unknown"

    stage_by_step = {step_id: stage for stage, members in STAGES.items() for step_id in members}
    attempts, gate_by_evidence = _read_attempts(conn, run_id, checkpoint)
    reviews = _read_reviews(conn, run_id, target, gate_by_evidence)
    stages: dict[str, list[dict]] = {}
    for step in steps:
        step_id = step["step_id"]
        stage = stage_by_step.get(step_id)
        if stage:
            stages.setdefault(stage, []).append({
                "step_id": step_id, "state": step_state(step), "attempts": attempts.get(step_id, []),
                "reviews": reviews.get(step_id, []),
            })
    return [{"stage_id": stage, "steps": members} for stage, members in stages.items()]


def read_progress(store: StateStore, run_id: str, *, format_version: int = 1, _connection=None) -> dict:
    with (store._transaction(write=False) if _connection is None else nullcontext(_connection)) as conn:
        view = store._current(conn, run_id)
        checkpoint = json.loads(view["checkpoint"])
        task = json.loads(view["task"])
        state = checkpoint["state"]
        step = checkpoint["step_id"]
        nav = {}
        request = None
        allocation = None
        if store._schema_version(conn):
            row = conn.execute("SELECT * FROM run_navigation WHERE run_id=?", (run_id,)).fetchone()
            nav = dict(row) if row else {}
            request = conn.execute("SELECT state FROM run_requests WHERE run_id=?", (run_id,)).fetchone()
            allocation = conn.execute("SELECT state FROM worktree_allocations WHERE run_id=?", (run_id,)).fetchone()

        reason = nav.get("waiting_reason") if state in ("ready", "launch_pending") else None
        if reason == "max_sessions":
            state = "waiting_for_slot"
        elif state == "ready":
            if request and request["state"] == "launch_pending":
                state = "launch_pending"
            else:
                state = "unknown"
        target = store._current_review(conn, run_id)
        if target and _has_decision(conn, run_id, target):
            state = "decision_pending"
        source_step = None
        if state == "gate_pending":
            gate = conn.execute("SELECT request, attempts.step_id, is_open, "
                                "(SELECT response FROM receipts WHERE operation_id=operations.operation_id "
                                "ORDER BY ordinal DESC LIMIT 1) AS receipt FROM operations "
                                "JOIN attempts USING(attempt_id) WHERE operations.run_id=? AND operations.attempt_id=? "
                                "AND kind='gate' ORDER BY operations.rowid DESC LIMIT 1",
                                (run_id, checkpoint["attempt_id"])).fetchone()
            imported = _import_gate(conn, run_id) if checkpoint["attempt_id"] is None else None
            if (not gate or not gate["is_open"] or gate["receipt"]) and not (imported and imported["is_open"]):
                state = "unknown"
            elif gate and json.loads(gate["request"]).get("input_kind") == "review_revision":
                source_step = gate["step_id"]
        if state == "running":
            receipt = conn.execute("SELECT response FROM receipts JOIN operations USING(operation_id) "
                                   "WHERE receipts.run_id=? AND attempt_id=? AND kind='session' "
                                   "ORDER BY ordinal DESC LIMIT 1", (run_id, checkpoint["attempt_id"])).fetchone()
            if not receipt or json.loads(receipt["response"])["state"] != "running":
                state = "unknown"
        handoff = None
        actions = []
        if state == "handed_off":
            event = conn.execute("SELECT sequence, details FROM events WHERE run_id=? AND kind='handoff' "
                                 "ORDER BY sequence DESC LIMIT 1", (run_id,)).fetchone()
            if event:
                handoff = json.loads(event["details"])
                evidence = set(store._evidence_ids(conn, run_id, event["sequence"]))
                for stop in conn.execute("SELECT sequence, details FROM events WHERE run_id=? AND kind='stop_evidence' "
                                         "AND sequence>?", (run_id, event["sequence"])):
                    if json.loads(stop["details"])["attempt_id"] == handoff["attempt_id"]:
                        evidence.update(store._evidence_ids(conn, run_id, stop["sequence"]))
                handoff.update(sequence=event["sequence"], evidence_ids=sorted(evidence))
            resume = ReviewInbox(store)._resume_target(conn, run_id)
            if resume:
                actions.append("resume_evidence")
                if handoff and handoff["reason"] == "missing_evidence" and _has_decision(conn, run_id, resume):
                    actions.append("resume")
        result = {
            "schema_version": 1, "observation_revision": nav.get("observation_revision", view["sequence"]),
            "run_id": run_id, "state_dir": str(store.path.parent), "display_name": nav.get("display_name"),
            "mode": nav.get("mode"), "created_at": nav.get("created_at"),
            "worktree": task["worktree"] if allocation is None or allocation["state"] == "ready" else None,
            "state": state, "waiting_reason": reason, "current_step_id": step, "source_step_id": source_step,
            "target": {key: target[key] for key in ("step_id", "target_id", "version_digest", "actions")}
            if target else None,
            "handoff": handoff, "allowed_actions": actions,
            "stages": _read_stages(conn, run_id, checkpoint, view["sequence"],
                                   "unknown" if state == "awaiting_review" and not target else state, target),
        }
        control = store._run_control(conn, run_id)
        stop_state = control["stop_state"] if control else None
        if stop_state:
            result.update(state="unknown", allowed_actions=[], target=None)
        if format_version == 2:
            link = store._run_catalog_context(conn, run_id)
            decisions, completeness = _read_decisions(conn, run_id, view["sequence"])
            next_action = ("review" if target else "resume_evidence" if "resume_evidence" in actions
                           else "wait" if state in ("waiting_for_slot", "launch_pending", "running", "gate_pending")
                           else None)
            if stop_state:
                result.update(state=stop_state, target=None)
                next_action = "wait" if stop_state == "stop_requested" else "continue"
                if stop_state == "paused" and link:
                    result["allowed_actions"] = ["continue"]
            elif link and state not in ("completed", "rejected", "handed_off"):
                actions.append("stop")
            result.update(schema_version=2, context_id=link["context_id"] if link else None,
                          plan_id=link["plan_id"] if link else None, decision_events=decisions,
                          history_completeness=completeness, pause_checkpoint=control["pause_checkpoint"] if control else None,
                          control={"stop_state": stop_state, "stop_request_id": control["stop_request_id"] if control else None,
                                   "reason": handoff["reason"] if handoff else reason,
                                   "next_action": next_action})
        return result
