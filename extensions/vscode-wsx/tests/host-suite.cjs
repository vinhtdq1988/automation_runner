const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { createHash, randomUUID } = require('node:crypto');
const { once } = require('node:events');
const { existsSync, mkdtempSync, readFileSync, writeFileSync } = require('node:fs');
const { tmpdir } = require('node:os');
const { join } = require('node:path');
const { performance } = require('node:perf_hooks');
const { setTimeout: delay } = require('node:timers/promises');
const vscode = require('vscode');

async function waitFor(read, label, timeout = 25000) {
    const end = performance.now() + timeout;
    while (performance.now() < end) {
        const value = await read();
        if (value) { return value; }
        await delay(100);
    }
    throw new Error(`Hết thời gian chờ ${label}`);
}

async function checkStaleProgress(Runs, protocol, observationRows, progressRows, connection, reference, log) {
    const read = protocol.readObservation;
    const observer = new Runs({ get: () => undefined, update: async () => {} }, connection.host, log);
    const legacy = { ...connection, progress: false, enqueue: false };
    let offline = false;
    try {
        protocol.readObservation = (current, command, ...args) => {
            if (current === legacy && command === 'status') {
                return Promise.resolve({ run_id: reference.run_id, state: 'running', step_id: 'specify',
                    attempt: { observed_state: 'finished' }, checkpoint: { sequence: 1 } });
            }
            if (current !== connection || command !== 'progress') { return read(current, command, ...args); }
            return offline ? Promise.reject(new Error('Mất kết nối thử nghiệm')) : Promise.resolve(reference);
        };
        await observer.select(connection, reference.run_id);
        await observer.refresh(true);
        const confirmed = observer.observation;
        assert.ok(confirmed.readAt);
        const rows = observationRows(confirmed, 'kiểm thử');
        const [confirmedAt, ...stages] = rows;
        assert.match(confirmedAt.label, /Xác nhận lần cuối/);
        assert.deepEqual(stages.map(item => item.label), ['Đặc tả', 'Kế hoạch', 'Thực hiện']);
        assert.equal(stages.flatMap(item => item.children).length, 6);
        assert.equal(stages[0].children[1].description, 'Chờ duyệt · Bước hiện hành');
        assert.ok(progressRows(reference, connection).some(item => item.command?.command === 'wsx.submit'));
        const pendingRows = progressRows({ ...reference, state: 'decision_pending' }, connection);
        assert.ok(pendingRows.some(item => item.label === 'Đã nhận chữ ký, chờ áp dụng'));

        offline = true;
        await observer.refresh(true);
        const stale = observer.observation;
        assert.equal(stale.stages, confirmed.stages);
        assert.equal(stale.progress, confirmed.progress);
        assert.equal(stale.readAt, confirmed.readAt);
        const [warning, staleAt, ...staleStages] = observationRows(stale, 'kiểm thử');
        assert.equal(warning.label, 'Dữ liệu cũ');
        assert.equal(staleAt.tooltip, confirmedAt.tooltip);
        assert.deepEqual(staleStages, stages);
        assert.ok(progressRows(stale.progress, connection, stale.error).every(item =>
            !['wsx.snapshot', 'wsx.request', 'wsx.submit', 'wsx.resume'].includes(item.command?.command)));

        offline = false;
        await observer.refresh(true);
        assert.equal(observer.observation.error, undefined);
        assert.ok(progressRows(observer.observation.progress, connection)
            .some(item => item.command?.command === 'wsx.submit'));

        await observer.select(legacy, reference.run_id);
        await observer.refresh(true);
        assert.equal(observer.observation.error, undefined);
        assert.deepEqual(observer.observation.stages, [{ stage_id: 'specification', steps: [{
            step_id: 'specify', state: 'unknown', attempts: [], reviews: [],
        }] }]);
    } finally {
        observer.dispose();
        protocol.readObservation = read;
    }
}

async function checkLateProgress(Runs, protocol, progressRows, connection, reference, log) {
    const read = protocol.readObservation;
    const observer = new Runs({ get: () => undefined, update: async () => {} }, connection.host, log);
    const firstStore = { ...connection, enqueue: false };
    const secondStore = { ...firstStore, stateDir: mkdtempSync(join(connection.stateDir, 'kho-thu-hai-')) };
    const reply = (store, run, revision, step) => ({
        ...reference, state_dir: store.stateDir, run_id: run, observation_revision: revision,
        current_step_id: step, target: { ...reference.target, step_id: step, target_id: `${run}-${step}-${revision}` },
        stages: [{ stage_id: 'specification', steps: [{ step_id: step, state: 'awaiting_review', attempts: [], reviews: [] }] }],
    });
    const a = reply(firstStore, 'a', 1, 'review-spec');
    const newer = reply(firstStore, 'a', 2, 'review-plan');
    const b = reply(firstStore, 'b', 1, 'review-spec');
    const other = reply(secondStore, 'b', 1, 'review-plan');
    let answer = a;
    let delayed;
    const holdRead = () => {
        let release;
        const response = new Promise(resolve => { release = resolve; });
        delayed = response;
        return { settled: observer.refresh(true), release };
    };
    const assertCurrent = expected => {
        assert.equal(observer.selection.ref.stateDir, expected.state_dir);
        assert.equal(observer.selection.ref.runId, expected.run_id);
        assert.deepEqual(observer.observation.progress, expected);
        assert.deepEqual(observer.observation.stages, expected.stages);
        assert.equal(observer.observation.error, undefined);
        assert.ok(progressRows(observer.observation.progress, connection)
            .some(item => item.command?.command === 'wsx.submit'));
    };
    try {
        protocol.readObservation = (current, command, ...args) => {
            if (![firstStore, secondStore].includes(current) || command !== 'progress') {
                return read(current, command, ...args);
            }
            const response = delayed ?? answer;
            delayed = undefined;
            return Promise.resolve(response);
        };
        await observer.select(firstStore, 'a');
        await observer.refresh(true);
        const older = holdRead();
        answer = newer;
        await observer.refresh(true);
        const confirmedAt = observer.observation.readAt;
        older.release(a);
        await older.settled;
        assertCurrent(newer);
        assert.equal(observer.observation.readAt, confirmedAt);

        answer = a;
        await observer.refresh(true);
        assert.match(observer.observation.error, /phiên bản quan sát cũ hơn/);
        assert.deepEqual(observer.observation.progress, newer);
        assert.deepEqual(observer.observation.stages, newer.stages);
        assert.equal(observer.observation.readAt, confirmedAt);

        const oldRun = holdRead();
        answer = b;
        await observer.select(firstStore, 'b');
        await observer.refresh(true);
        oldRun.release(newer);
        await oldRun.settled;
        assertCurrent(b);

        const oldStore = holdRead();
        answer = other;
        await observer.select(secondStore, 'b');
        await observer.refresh(true);
        oldStore.release(b);
        await oldStore.settled;
        assertCurrent(other);

        answer = b;
        await observer.refresh(true);
        assert.match(observer.observation.error, /thuộc lượt hoặc kho khác/);
        assert.deepEqual(observer.observation.progress, other);
        assert.deepEqual(observer.observation.stages, other.stages);
        answer = { ...other, stages: [{ ...other.stages[0], steps: [{ step_id: 'review-plan', state: 'invalid',
            attempts: [], reviews: [] }] }] };
        await observer.refresh(true);
        assert.match(observer.observation.error, /giai đoạn hoặc bước không hợp lệ/);
        assert.deepEqual(observer.observation.progress, other);
    } finally {
        observer.dispose();
        protocol.readObservation = read;
    }
}

async function checkReviewHistory({ Runs, Reviews, protocol, setup, observationRows, connection, current, log, root }) {
    const memory = new Map();
    const workspaceState = { get: (key, fallback) => memory.get(key) ?? fallback,
        update: async (key, value) => memory.set(key, value) };
    const observer = new Runs(workspaceState, connection.host, log);
    const context = { workspaceState, subscriptions: [] };
    const readObservation = protocol.readObservation;
    const readWsx = protocol.readWsx;
    const pickFile = setup.pickFile;
    let response = current;
    let title;
    let submissions = 0;
    const reviews = new Reviews(observer, context, async (items, options) => {
        title = options?.title;
        return (await items)[0];
    });
    try {
        protocol.readObservation = (store, command, ...args) => command === 'progress' && store === connection ?
            Promise.resolve(response) : readObservation(store, command, ...args);
        protocol.readWsx = (store, command, ...args) => {
            if (command === 'submit') { submissions += 1; }
            return readWsx(store, command, ...args);
        };
        await observer.select(connection, current.run_id);
        await observer.refresh(true);
        const rows = observationRows(observer.observation, 'lịch sử', true);
        const stage = rows.find(row => row.label === 'Đặc tả');
        const [sourceStep, reviewStep] = stage.children;
        assert.equal(sourceStep.children.filter(row => /^Lần thử /.test(row.label)).length, 1);
        const [old, fresh] = reviewStep.children;
        assert.equal(old.label, 'Bản duyệt 1');
        assert.equal(old.description, 'Hết hiệu lực');
        assert.equal(old.command.command, 'wsx.historicalSnapshot');
        assert.equal(fresh.label, 'Bản sửa 1');
        assert.equal(fresh.description, 'Hiện hành');
        assert.ok(fresh.children.some(item => /Đạt.*Nguồn Tạo đặc tả/.test(item.description)));
        await reviews.snapshot();
        await reviews.historicalSnapshot(old.command.arguments[0], old.command.arguments[2]);
        assert.match(title, /Bản duyệt 1.*Hết hiệu lực.*Chỉ xem/);
        const editor = vscode.window.activeTextEditor;
        assert.equal(editor.document.uri.scheme, 'wsx-review');
        assert.match(editor.document.fileName, /Lịch sử/);
        const contents = editor.document.getText();
        assert.ok(contents.trim());
        await vscode.commands.executeCommand('type', { text: 'sửa' });
        assert.equal(editor.document.getText(), contents);
        await assert.rejects(reviews.request(), /Mở bản duyệt hiện tại/);

        const payload = { ...current.target, run_id: current.run_id, request_id: 'race', action: 'approve' };
        const request = join(root, 'race.json');
        writeFileSync(request, JSON.stringify(payload));
        await workspaceState.update('requests', [{ ...payload, ref: observer.selection.ref, path: request }]);
        setup.pickFile = async () => {
            response = { ...current, observation_revision: current.observation_revision + 1,
                target: { ...current.target, target_id: 'lịch-sử-đích-đã-đổi' } };
            return join(root, 'race.json.sig');
        };
        await assert.rejects(reviews.submit(), /Đích duyệt đã đổi/);
        assert.equal(submissions, 0);
        await vscode.commands.executeCommand('workbench.action.closeActiveEditor');
    } finally {
        observer.dispose();
        for (const item of context.subscriptions) { item.dispose(); }
        protocol.readObservation = readObservation;
        protocol.readWsx = readWsx;
        setup.pickFile = pickFile;
    }
}

async function checkRecentRuns({ Runs, protocol, recentRunRows, copyRunId, connection, task, namedId, log }) {
    const id = randomUUID();
    const other = { ...connection, stateDir: mkdtempSync(join(connection.stateDir, '..', 'kho-uuid-')) };
    const createLegacyRun = [
        'import sys',
        'from pathlib import Path',
        'from tests.fixtures.wsx_demo import load_runner',
        'from wsx.state import StateStore',
        'source, other, task = map(Path, sys.argv[1:4])',
        'runner = load_runner(StateStore(source), task, sys.argv[4])',
        'steps = [step for step in runner.workflow.steps if step.role == "agent"]',
        'for directory in (source, other):',
        '    StateStore(directory).create_run(runner.task, runner.workflow, run_id=sys.argv[4],',
        '                                    allowed_invocations=[step.invocation for step in steps],',
        '                                    gate_versions={step.gate_id: (step.gate_version,) for step in steps})',
    ].join('\n');
    await protocol.execute(connection.python,
        ['-c', createLegacyRun, connection.stateDir, other.stateDir, task, id], connection.checkout);
    const memory = new Map();
    const state = { get: (key, fallback) => memory.get(key) ?? fallback,
        update: async (key, value) => memory.set(key, structuredClone(value)) };
    const observer = new Runs(state, connection.host, log);
    const read = protocol.readObservation;
    const clipboard = await vscode.env.clipboard.readText();
    let restored;
    let releaseRead;
    let firstRestore = true;
    try {
        observer.setVisible(true);
        const waitForRecent = () => waitFor(() => {
            const selected = observer.selection?.ref;
            const recent = observer.recent[0]?.ref;
            return selected && recent && protocol.sameRun(recent, selected) && observer.observation.progress;
        }, 'đọc tiến trình và lưu lượt gần đây');
        await observer.select(connection, namedId);
        await waitForRecent();
        assert.equal(observer.recent[0].ref.label, observer.observation.progress.display_name);
        assert.ok(observer.recent[0].ref.label);

        await observer.select(connection, id);
        await waitForRecent();
        assert.equal(observer.observation.progress.run_id, id);
        assert.equal(observer.observation.progress.display_name, null);
        const first = observer.recent[0].ref;
        const firstKey = protocol.runKey(first);
        assert.notEqual(firstKey, protocol.runKey({ ...first, workspace: join(first.workspace, 'khác') }));
        assert.equal(recentRunRows(observer)[0].label, 'Lượt wsx');

        await observer.select(other, id, undefined, 'Tác vụ mẫu.json');
        await waitForRecent();
        const second = observer.recent[0].ref;
        const secondKey = protocol.runKey(second);
        assert.notEqual(firstKey, secondKey);
        assert.equal(observer.observation.progress.state_dir, second.stateDir);
        const rows = recentRunRows(observer);
        assert.equal(rows[0].label, 'Tác vụ mẫu.json');
        assert.equal(rows[1].label, 'Lượt wsx');
        assert.ok(rows[0].tooltip.includes(second.stateDir));
        assert.ok(rows[1].tooltip.includes(first.stateDir));
        await assert.rejects(copyRunId(observer, firstKey), /Lượt đã đổi/);
        await copyRunId(observer, secondKey);
        assert.equal(await vscode.env.clipboard.readText(), id);

        observer.setVisible(false);
        restored = new Runs(state, connection.host, log);
        assert.equal(restored.selection, undefined);
        assert.deepEqual(restored.recent.map(({ ref }) => ref.runId), [id, id, namedId]);
        protocol.readObservation = (store, command, ...args) => {
            if (command === 'progress' && store.stateDir === second.stateDir && args[1] === id) {
                if (firstRestore) {
                    firstRestore = false;
                    return Promise.reject(new Error('Mất kết nối khi khôi phục lượt'));
                }
                return new Promise(resolve => { releaseRead = resolve; }).then(() => read(store, command, ...args));
            }
            return read(store, command, ...args);
        };
        restored.setVisible(true);
        restored.setConnection(connection);
        await waitFor(() => releaseRead, 'đọc kho đã lưu trước khi khôi phục');
        assert.equal(restored.selection, undefined);
        protocol.readObservation = read;
        releaseRead();
        await waitFor(() => restored.selection, 'khôi phục lượt đã xác minh');
        assert.equal(protocol.runKey(restored.selection.ref), secondKey);
        assert.equal(restored.observation.progress.state_dir, second.stateDir);
        assert.ok(restored.recent[0].ref.lastOpened > second.lastOpened);

        await restored.select();
        assert.equal(restored.selection, undefined);
        await restored.openRecent(recentRunRows(restored)[1].command.arguments[0]);
        assert.equal(protocol.runKey(restored.selection.ref), firstKey);
        assert.equal(restored.observation.progress.state_dir, first.stateDir);
        assert.equal(restored.recent[0].ref.runId, id);
        assert.equal(restored.recent[0].ref.stateDir, first.stateDir);
    } finally {
        restored?.dispose();
        observer.dispose();
        protocol.readObservation = read;
        releaseRead?.();
        await vscode.env.clipboard.writeText(clipboard);
    }
}

async function suite() {
    const ext = vscode.extensions.getExtension('wsx-internal.vscode-wsx');
    assert.ok(ext);
    await ext.activate();
    const { Runs } = require(join(ext.extensionPath, 'dist/src/runs'));
    const { observationRows, progressRows, recentRunRows, copyRunId } = require(join(ext.extensionPath, 'dist/src/extension'));
    const { Reviews } = require(join(ext.extensionPath, 'dist/src/reviews'));
    const protocol = require(join(ext.extensionPath, 'dist/src/protocol'));
    const { execute, readWsx } = protocol;
    const setup = require(join(ext.extensionPath, 'dist/src/setup'));
    const { checkConnection, hostId, prepareDemo } = setup;
    const commands = await vscode.commands.getCommands(true);
    for (const command of ['setup', 'reconfigure', 'demo', 'start', 'refresh', 'resume', 'snapshot', 'request', 'submit',
        'open', 'openRecent', 'recent', 'copyRunId']) {
        assert.ok(commands.includes(`wsx.${command}`));
    }
    assert.deepEqual(ext.packageJSON.contributes.views.wsx.map(({ id, name }) => [id, name]), [
        ['wsx.settings', 'Cài đặt'], ['wsx.runs', 'Vận hành'], ['wsx.history', 'Lịch sử vận hành'],
    ]);
    if (process.env.WSX_HOST_RESTRICTED === 'true') {
        assert.equal(vscode.workspace.isTrusted, false);
        const before = vscode.tasks.taskExecutions.length;
        await vscode.commands.executeCommand('wsx.start');
        await vscode.commands.executeCommand('wsx.demo');
        assert.equal(vscode.tasks.taskExecutions.length, before);
        return { restricted: true };
    }
    assert.equal(vscode.workspace.isTrusted, true);
    const initialTasks = vscode.tasks.taskExecutions.length;
    await vscode.commands.executeCommand('wsx.demo');
    assert.equal(vscode.tasks.taskExecutions.length, initialTasks);
    const started = performance.now();
    const workspace = vscode.workspace.workspaceFolders[0].uri.fsPath;
    const root = process.env.WSX_HOST_ROOT;
    const connection = await checkConnection({
        host: hostId(), workspace, source: process.env.WSX_TEST_CLI, executable: process.env.WSX_TEST_CLI,
        stateDir: mkdtempSync(join(tmpdir(), 'wsx-host-')), python: process.env.WSX_TEST_PYTHON,
        mode: 'mẫu', checkout: process.env.WSX_TEST_REPO, reviewSnapshot: false,
    });
    assert.equal(connection.reviewSnapshot, true);
    assert.equal(connection.enqueue, true);
    const prepared = await prepareDemo(connection);
    const [stateDir, worktreeRoot] = JSON.parse(await execute(connection.python, [
        '-c', 'import json,sys; from pathlib import Path; print(json.dumps([str(Path(p).resolve(strict=True)) for p in sys.argv[1:]]))',
        prepared.connection.stateDir, join(prepared.connection.stateDir, '..', 'worktrees'),
    ], workspace));
    const demo = { ...prepared, connection: { ...prepared.connection, stateDir } };
    const cli = (...args) => readWsx(demo.connection, ...args);
    await cli('configure-scheduler', '--max-sessions', '1', '--worktree-root', worktreeRoot);
    const configure = setup.configure;
    let configurationAttempts = 0;
    try {
        setup.configure = async () => ++configurationAttempts === 1
            ? { ...demo.connection, preparedTask: demo.task } : undefined;
        await vscode.commands.executeCommand('wsx.setup');
        await vscode.commands.executeCommand('wsx.setup');
        assert.equal(configurationAttempts, 1);
        await vscode.commands.executeCommand('wsx.reconfigure');
        await vscode.commands.executeCommand('wsx.setup');
        assert.equal(configurationAttempts, 2);
        await vscode.commands.executeCommand('wsx.history.focus');
        await vscode.commands.executeCommand('wsx.runs.focus');
    } finally {
        setup.configure = configure;
    }
    const control = join(demo.connection.stateDir, 'fixture-control.json');
    writeFileSync(control, JSON.stringify({ interrupt: { point: 'session.after', step: 'plan', input_kind: null } }));
    const memory = new Map();
    const state = { get: (key, fallback) => memory.get(key) ?? fallback,
        update: async (key, value) => memory.set(key, structuredClone(value)) };
    const log = vscode.window.createOutputChannel('wsx host test');
    const runs = new Runs(state, hostId(), log);
    let reopened;
    let dispatcher;
    let stopped;
    const observedMs = [];
    const expected = (observer, step) => observer.observation.progress?.current_step_id === step &&
        observer.observation.progress.state === 'awaiting_review' && observer.observation.progress;
    async function approve(observer, step) {
        const view = expected(observer, step);
        assert.ok(view);
        const target = view.target;
        const request = join(root, `${step}.json`);
        const options = ['--run', view.run_id, '--target', target.target_id, '--version', target.version_digest];
        const manifest = await cli('review-snapshot', ...options);
        assert.equal(manifest.schema_version, 1);
        for (const item of manifest.files) {
            const { file } = await cli('review-snapshot', ...options, '--path', item.path);
            assert.equal(createHash('sha256').update(file.text, 'utf8').digest('hex'), item.sha256);
        }
        await cli('request', ...options, '--action', 'approve', '--out', request);
        const signature = `${request}.sig`;
        writeFileSync(join(root, 'invalid.sig'), 'invalid');
        await assert.rejects(cli('submit', '--request', request, '--signature', join(root, 'invalid.sig')), /Mã 2/);
        assert.equal((await cli('status', '--run', view.run_id)).target.target_id, target.target_id);
        await execute('ssh-keygen', ['-Y', 'sign', '-f', join(demo.connection.stateDir, '..', 'owner_key'),
            '-n', 'wsx-control', request], workspace);
        assert.equal((await cli('submit', '--request', request, '--signature', signature)).status, 'received');
        return { id: JSON.parse(readFileSync(request)).request_id, options, request, signature };
    }
    try {
        runs.setVisible(true);
        const selectedConnection = { ...demo.connection, preparedTask: demo.task };
        assert.equal((await prepareDemo(selectedConnection)).task, demo.task);
        runs.setConnection(selectedConnection);
        await waitFor(() => runs.scheduler.status?.dispatch_ready === false, 'điều phối chưa sẵn sàng');
        await runs.start(selectedConnection, demo.task);
        const id = runs.selection.ref.runId;
        await waitFor(() => runs.observation.progress?.state === 'launch_pending', 'lượt đã lưu');
        runs.setVisible(false);
        await checkRecentRuns({ Runs, protocol, recentRunRows, copyRunId, connection: selectedConnection,
            task: demo.task, namedId: id, log });
        if (process.env.WSX_HOST_NAVIGATION_ONLY === 'true') { return { run: id, navigation: true }; }
        runs.setVisible(true);
        reopened = new Runs(state, hostId(), log);
        reopened.setVisible(true);
        reopened.setConnection(selectedConnection);
        await waitFor(() => reopened.selection?.ref.runId === id, 'khôi phục lượt sau khi đọc CLI');
        await waitFor(() => reopened.scheduler.status?.dispatch_ready === false, 'mở lại cùng lượt đã lưu');
        const stopOnEof = 'import signal,sys,threading; from wsx.cli import main; ' +
            'threading.Thread(target=lambda:(sys.stdin.read(),signal.raise_signal(signal.SIGTERM)),daemon=True).start(); ' +
            'sys.exit(main())';
        dispatcher = spawn(connection.python, ['-c', stopOnEof, '--state-dir', demo.connection.stateDir, 'dispatch'],
            { cwd: workspace, windowsHide: true, stdio: ['pipe', 'ignore', 'ignore'] });
        stopped = once(dispatcher, 'exit');
        await waitFor(() => reopened.scheduler.status?.dispatch_ready === true, 'điều phối phục hồi');
        assert.equal(reopened.selection.ref.runId, id);
        await waitFor(async () => (await cli('status', '--run', id).catch(() => undefined))?.step_id === 'review-spec',
            'runner chờ duyệt đặc tả');
        const availableAt = performance.now();
        const first = await waitFor(() => expected(runs, 'review-spec'), 'bảng chờ duyệt đặc tả');
        observedMs.push(Math.round(performance.now() - availableAt));
        const firstMs = Math.round(performance.now() - started);
        assert.equal(first.run_id, id);
        assert.ok(runs.selection.ref.created);
        await reopened.refresh(true);
        await waitFor(() => reopened.observation.progress?.observation_revision >= first.observation_revision,
            'lượt khôi phục đọc được phiên bản quan sát mới');
        assert.equal(reopened.observation.progress.target.target_id, first.target.target_id);
        assert.ok(progressRows(first, selectedConnection).some(item => item.command?.command === 'wsx.snapshot'));
        await checkStaleProgress(Runs, protocol, observationRows, progressRows, selectedConnection, first, log);
        await checkLateProgress(Runs, protocol, progressRows, selectedConnection, first, log);
        const oldReview = await cli('status', '--run', id);
        const evidence = JSON.parse(await execute(connection.python, ['-c', 'import json,sys; from pathlib import Path; ' +
            'from tests.fixtures.wsx_demo import revision; candidate = revision(Path(sys.argv[1]), json.loads(sys.argv[2])); ' +
            'print(json.dumps(str(candidate)))', join(demo.connection.stateDir, '..'), JSON.stringify(oldReview)], connection.checkout));
        const revisionRequest = join(root, 'revision.json');
        await cli('request', '--run', id, '--action', 'revise', '--out', revisionRequest, '--evidence', evidence);
        await execute('ssh-keygen', ['-Y', 'sign', '-f', join(demo.connection.stateDir, '..', 'owner_key'),
            '-n', 'wsx-control', revisionRequest], workspace);
        await cli('submit', '--request', revisionRequest, '--signature', `${revisionRequest}.sig`, '--evidence', evidence);
        const revised = await waitFor(() => {
            const view = expected(reopened, 'review-spec');
            return view && view.target.target_id !== first.target.target_id && view;
        }, 'bản sửa đã đạt');
        await checkReviewHistory({ Runs, Reviews, protocol, setup, observationRows, connection: selectedConnection,
            current: revised, log, root });
        const before = await cli('status', '--run', id);
        await assert.rejects(cli('resume', '--run', id), /Mã 5/);
        const firstReview = await approve(reopened, 'review-spec');
        await waitFor(() => existsSync(join(demo.connection.stateDir, 'fixture', `${id}-interruption.json`)),
            'fixture lưu bằng chứng gián đoạn');
        const interrupted = JSON.parse(readFileSync(join(demo.connection.stateDir, 'fixture', `${id}-interruption.json`)));
        await waitFor(async () => (await cli('status', '--run', id)).step_id === 'review-plan', 'runner chờ duyệt kế hoạch');
        const secondAvailableAt = performance.now();
        const second = await waitFor(() => expected(reopened, 'review-plan'), 'bảng chờ duyệt kế hoạch');
        observedMs.push(Math.round(performance.now() - secondAvailableAt));
        const after = await cli('status', '--run', id);
        assert.ok(after.usage.active_ns >= before.usage.active_ns);
        assert.ok(after.usage.cost_microunits >= before.usage.cost_microunits);
        assert.equal(after.attempt.attempt_id, interrupted.identity.attempt_id);
        assert.ok(second.observation_revision > first.observation_revision);
        await assert.rejects(cli('review-snapshot', ...firstReview.options), /Mã 2/);
        const secondReview = await approve(reopened, 'review-plan');
        await waitFor(() => reopened.observation.progress?.state === 'completed', 'bảng báo hoàn tất');
        assert.deepEqual(reopened.observation.stages.flatMap(stage => stage.steps.map(step =>
            [step.step_id, step.state])), ['specify', 'review-spec', 'plan', 'review-plan', 'tasks', 'implement']
            .map(step => [step, 'completed']));
        const final = await cli('status', '--run', id);
        assert.deepEqual(final.checkpoint.decision_ids, [firstReview.id, secondReview.id]);
        await cli('submit', '--request', secondReview.request, '--signature', secondReview.signature);
        assert.deepEqual((await cli('status', '--run', id)).checkpoint.decision_ids, final.checkpoint.decision_ids);
        assert.ok(observedMs.every(ms => ms <= 5000), JSON.stringify(observedMs));
        const badRoot = mkdtempSync(join(tmpdir(), 'wsx-handoff-'));
        await execute(connection.python, ['-m', 'tests.fixtures.wsx_demo', '--root', badRoot, '--scenario', 'bad-spec'],
            connection.checkout, 30000);
        const bad = { ...connection, stateDir: join(badRoot, 'state') };
        const handedOff = await readWsx(bad, 'start', '--task', join(badRoot, 'task.json'), '--run-id', 'handoff')
            .then(() => false, error => /Mã 4/.test(error.message));
        assert.ok(handedOff);
        await reopened.select(bad, 'handoff');
        await waitFor(() => reopened.observation.progress?.state === 'handed_off', 'chi tiết bàn giao');
        const detail = progressRows(reopened.observation.progress, bad)
            .find(item => item.label === 'Xem chi tiết bàn giao');
        assert.equal(detail.command.command, 'wsx.details');
        assert.ok(detail.tooltip);
        return { run: id, firstMs, observedMs, checkpoint: final.checkpoint.sequence, decisions: final.checkpoint.decision_ids };
    } finally {
        if (dispatcher) {
            dispatcher.stdin.end();
            await Promise.race([stopped, delay(5000)]);
        }
        reopened?.dispose();
        runs.dispose();
        log.dispose();
        for (const item of vscode.tasks.taskExecutions) {
            if (item.task.definition.type === 'wsx') { item.terminate(); }
        }
    }
}

exports.run = async () => {
    const path = process.env.WSX_HOST_RESULT;
    try {
        writeFileSync(path, JSON.stringify({ ok: true, ...await suite() }));
    } catch (error) {
        writeFileSync(path, JSON.stringify({ ok: false, error: error.stack }));
        throw error;
    }
};
