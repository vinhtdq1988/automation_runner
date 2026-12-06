import assert = require('node:assert/strict');
import { resolve } from 'node:path';
import { test } from 'node:test';
import { Connection, Status, observe, sameRun, wsxArgs } from '../src/protocol';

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
