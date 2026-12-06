import assert = require('node:assert/strict');
import { resolve } from 'node:path';
import { test } from 'node:test';
import { Connection, Status, decodeEvidence, decodeExecutionPlan, decodeLoopProgress, decodePlanAccepted,
    decodeRunControlReceipt, observe, sameRun,
    wsxArgs } from '../src/protocol';

test('wsx nhận từng phần đường dẫn có khoảng trắng và tiếng Việt', () => {
    const stateDir = resolve('Trạng thái wsx');
    const file = resolve('Tác vụ mẫu.json');
    const connection = { executable: resolve('Bản wsx', 'wsx.exe'), stateDir } as Connection;
    assert.deepEqual(wsxArgs(connection, 'start', '--task', file), ['--state-dir', stateDir, 'start', '--task', file]);
    assert.throws(() => wsxArgs({ ...connection, stateDir: '.' }, 'status'), /tuyệt đối/);
});

test('giữ checkpoint mới nhất và thời điểm đọc khi có phản hồi đến trễ', () => {
    const status = { run_id: 'sample', checkpoint: { sequence: 8 } } as Status;
    const current = observe({}, status, new Date(1000));
    const old = { ...status, checkpoint: { sequence: 7, decision_ids: [] } };
    assert.equal(observe(current, old, new Date(2000)), current);
    assert.equal(observe({ ...current, error: 'mất kết nối' }, status).error, undefined);
});

test('định danh lượt cần cả host, state-dir và run-id', () => {
    const ref = { host: 'máy một', stateDir: 'trạng thái', runId: 'sample', created: true };
    assert.equal(sameRun(ref, { ...ref, created: false }), true);
    assert.equal(sameRun(ref, { ...ref, host: 'máy hai' }), false);
    assert.equal(sameRun(ref, { ...ref, stateDir: 'khác' }), false);
    assert.equal(sameRun(ref, { ...ref, runId: 'khác' }), false);
});

test('biên nhận điều khiển phát lại giữ cả kết quả gốc và quan sát mới', () => {
    const receipt = {
        schema_version: 2, context_id: 'context', run_id: 'sample-01',
        request_id: '686f149d-cffc-41c9-b647-2666fb5ef364', request_outcome: 'blocked',
        state: 'stop_requested', reason: 'stop_in_progress', observation_revision: 5,
        current_observation: { state: 'paused', observation_revision: 7 },
    };
    assert.deepEqual(decodeRunControlReceipt(receipt), receipt);
    assert.equal(decodeRunControlReceipt({ ...receipt, current_observation: null }).current_observation, null);
    assert.throws(() => decodeRunControlReceipt({ ...receipt, current_observation: { state: 'paused', observation_revision: -1 } }));
    const accepted = { schema_version: 2, context_id: 'context', run_id: 'sample-01',
        plan_id: 'plan', state: 'accepted', state_dir: resolve('state') };
    assert.deepEqual(decodePlanAccepted(accepted), accepted);
    assert.throws(() => decodePlanAccepted({ ...accepted, state_dir: 'state' }));
});

const legacyProgress = {
    schema_version: 1, state_dir: resolve('state'), run_id: 'sample-01', observation_revision: 0,
    display_name: null, mode: null, created_at: null, worktree: null, state: 'unknown', waiting_reason: null,
    current_step_id: null, source_step_id: null, target: null, handoff: null, allowed_actions: [],
};

test('đọc lượt cũ và tiến trình v2 có lịch sử chưa đầy đủ', () => {
    const partial = { ...legacyProgress, schema_version: 2, context_id: null, plan_id: null,
        history_completeness: 'partial', pause_checkpoint: null,
        control: { stop_state: null, stop_request_id: null, reason: null, next_action: null },
        decision_events: [{ run_id: 'sample-01', step_id: 'plan', attempt_id: null, gate_execution_id: null,
            event_id: '1', result: null, decision: 'await_review', reason: 'Chờ duyệt', evidence_ids: [] }] };
    assert.equal(decodeLoopProgress(legacyProgress).schema_version, 1);
    assert.deepEqual(decodeLoopProgress(partial), partial);
    assert.throws(() => decodeLoopProgress({ ...partial, decision_events: [{ ...partial.decision_events[0],
        run_id: 'other-01' }] }), /không hợp lệ/);
});

test('đọc kế hoạch chưa xác nhận và bằng chứng gắn với gate', () => {
    const sha = 'b'.repeat(64);
    const plan = { schema_version: 2, context_id: 'c', plan_id: 'p', spec_id: 's', task_ref_id: 't',
        input_digest: sha, created_at: '2026-12-06T00:00:00Z', confirmed_at: null,
        state: 'draft', ready_to_run: false, blockers: [],
        source: { kind: 'planned', path: 'specs/example/spec.md', commit: null, sha256: null },
        destination: { feature_dir: 'specs/example', paths: ['specs/example/spec.md'] },
        steps: [{ step_id: 'review-spec', outputs: [], gate: null, approval_required: true,
            branches: [{ condition: 'rejected', decision: 'rejected', next_step_id: null }] }],
        limits: { max_retries: 0, max_active_seconds: 60, max_cost_microunits: 100, currency: 'USD' } };
    assert.deepEqual(decodeExecutionPlan(plan), plan);
    assert.throws(() => decodeExecutionPlan({ ...plan, input_digest: 'wrong' }), /không hợp lệ/);
    const evidence = { schema_version: 2, context_id: 'c', run_id: 'sample-01', evidence_id: 'e',
        gate_execution_id: 'g', attempt_id: null, kind: 'gate_result', sha256: sha, text: 'Đạt', size_bytes: 6 };
    assert.deepEqual(decodeEvidence(evidence), evidence);
    assert.throws(() => decodeEvidence({ ...evidence, size_bytes: 3 }), /không hợp lệ/);
});
