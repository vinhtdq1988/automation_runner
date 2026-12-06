import { mkdir } from 'node:fs/promises';
import * as vscode from 'vscode';
import { Connection, Observation, pathKey, Progress, ProgressCheck, RunRef, runKey } from './protocol';
import { reviewLabel, Reviews, reviewValidity } from './reviews';
import { Runs } from './runs';
import { checkConnection, configure, hostId, pickFile, prepareDemo, previewTask } from './setup';

const labels: Record<string, string> = {
    not_started: 'Chưa chạy', waiting_for_slot: 'Chờ khởi chạy', launch_pending: 'Chờ khởi chạy',
    running: 'Đang chạy', gate_pending: 'Đang kiểm tra', awaiting_review: 'Chờ duyệt',
    decision_pending: 'Chờ áp dụng quyết định', completed: 'Đã hoàn thành',
    rejected: 'Bị từ chối', handed_off: 'Đã bàn giao', unknown: 'Chưa xác định',
};

const steps: Record<string, string> = {
    specify: 'Tạo đặc tả', 'review-spec': 'Duyệt đặc tả', plan: 'Lập kế hoạch',
    'review-plan': 'Duyệt kế hoạch', tasks: 'Tạo danh sách công việc', implement: 'Triển khai',
};

const stages: Record<string, string> = {
    specification: 'Đặc tả', planning: 'Kế hoạch', implementation: 'Thực hiện', unknown: 'Chưa xác định giai đoạn',
};

class RunTreeItem extends vscode.TreeItem {
    children: RunTreeItem[] = [];
}

function row(label: string, command?: string, detail?: string): RunTreeItem {
    const item = new RunTreeItem(label);
    if (command) { item.command = { command: `wsx.${command}`, title: label }; }
    if (detail) { item.tooltip = detail; item.description = detail; }
    return item;
}

function runLabel(ref: RunRef, taskFile?: string): string {
    return ref.label?.trim() || taskFile || 'Lượt wsx';
}

function runContext(ref: RunRef): string {
    return [ref.runId, ref.workspace, ref.host, ref.stateDir].filter(Boolean).join(' · ');
}

export function recentRunRows(runs: Runs): RunTreeItem[] {
    return runs.recent.map(({ ref }) => {
        const label = runLabel(ref, ref.taskFile);
        const item = row(label, 'openRecent', runContext(ref));
        item.id = runKey(ref);
        item.command!.arguments = [item.id];
        return item;
    });
}

export async function copyRunId(runs: Runs, key?: string): Promise<void> {
    const selection = runs.selection;
    if (!selection || key !== runKey(selection.ref)) { throw new Error('Lượt đã đổi. Mở lại chi tiết lượt.'); }
    await vscode.env.clipboard.writeText(selection.ref.runId);
}

const attemptStates = { running: 'Đang chạy', finished: 'Phiên đã kết thúc', stopped_safe: 'Đã dừng an toàn',
    unverified: 'Chưa xác định' };
const conclusions = { pass: 'Đạt', fail: 'Trượt', unverified: 'Chưa xác minh' };
const decisionActions = { approve: 'Duyệt', reject: 'Từ chối', revise: 'Gửi bản sửa' };
const decisionStates = { pending: 'Đã nhận, chờ áp dụng', applied: 'Đã áp dụng', invalid: 'Không hợp lệ' };

function checkRow(check: ProgressCheck, ordinal?: number): RunTreeItem {
    const kind = check.input_kind === 'review_revision' ? 'Kiểm tra bản sửa' : 'Kiểm tra đầu ra';
    const relation = check.input_kind === 'review_revision' ?
        ` · Nguồn ${steps[check.source_step_id] ?? check.source_step_id}` +
        (check.review_step_id ? ` · ${steps[check.review_step_id] ?? check.review_step_id}` : '') : '';
    const item = row(`${kind}${ordinal === undefined ? '' : ` ${ordinal}`}`, undefined,
        `${check.conclusion ? conclusions[check.conclusion] : 'Chưa có kết luận'}${relation}`);
    item.tooltip = [item.description, `Mã kiểm tra ${check.gate_execution_id}`,
        ...check.evidence_ids.map(id => `Bằng chứng ${id}`)].join('\n');
    return item;
}

export function observationRows(observation: Observation, context: string, reviewSnapshot = false): RunTreeItem[] {
    const { status, progress, error, readAt } = observation;
    const currentStep = progress?.current_step_id ?? status?.step_id;
    const items: RunTreeItem[] = [];
    if (error) { items.push(row(status || progress ? 'Dữ liệu cũ' : 'Chưa xác định', undefined, error)); }
    if (readAt) { items.push(row(`Xác nhận lần cuối ${readAt.toLocaleString('vi-VN')}`, undefined, readAt.toISOString())); }
    const allChecks = (observation.stages ?? []).flatMap(stage => stage.steps)
        .flatMap(step => step.attempts).flatMap(attempt => attempt.checks);
    const checks = new Map(allChecks.map(check => [check.gate_execution_id, check]));
    for (const stage of observation.stages ?? []) {
        const item = row(stages[stage.stage_id] ?? stage.stage_id);
        item.id = JSON.stringify([context, stage.stage_id]);
        item.collapsibleState = vscode.TreeItemCollapsibleState.Expanded;
        item.children = stage.steps.map(step => {
            const current = step.step_id === currentStep;
            const state = `${labels[step.state]}${current ? ' · Bước hiện hành' : ''}`;
            const child = row(steps[step.step_id] ?? step.step_id, 'details', state);
            child.id = JSON.stringify([context, stage.stage_id, step.step_id]);
            child.command!.arguments = [step.step_id, context];
            if (current) { child.iconPath = new vscode.ThemeIcon('arrow-right'); }
            child.children = step.attempts.map(attempt => {
                const entry = row(`Lần thử ${attempt.ordinal}`, undefined,
                    `${attemptStates[attempt.state]}${attempt.is_current ? ' · Lần hiện hành' : ''}`);
                entry.id = JSON.stringify([context, attempt.attempt_id]);
                entry.children = attempt.checks.map((check, index) => checkRow(check, index + 1));
                if (attempt.retry_reason) { entry.children.push(row('Lý do thử lại', undefined, attempt.retry_reason)); }
                if (entry.children.length) { entry.collapsibleState = vscode.TreeItemCollapsibleState.Collapsed; }
                return entry;
            });
            const linked = new Set<string>();
            for (const review of step.reviews) {
                const historical = review.validity !== 'current';
                const command = reviewSnapshot && review.can_open_snapshot && historical ? 'historicalSnapshot' : undefined;
                const entry = row(reviewLabel(review), command, reviewValidity(review));
                entry.id = JSON.stringify([context, review.target_id, review.version_digest]);
                if (entry.command) { entry.command.arguments = [review.target_id, context, review.version_digest]; }
                const gate = review.gate_execution_id && checks.get(review.gate_execution_id);
                if (gate) { entry.children.push(checkRow(gate)); linked.add(gate.gate_execution_id); }
                const decision = review.decision;
                if (decision) {
                    const decisionRow = row(decisionActions[decision.action], undefined, decisionStates[decision.status]);
                    decisionRow.tooltip = `${decisionStates[decision.status]} · ${decision.request_id}`;
                    const revision = decision.gate_execution_id && checks.get(decision.gate_execution_id);
                    if (revision && !step.reviews.some(version => version.gate_execution_id === revision.gate_execution_id)) {
                        decisionRow.children.push(checkRow(revision));
                        decisionRow.collapsibleState = vscode.TreeItemCollapsibleState.Collapsed;
                    }
                    if (revision) { linked.add(revision.gate_execution_id); }
                    entry.children.push(decisionRow);
                }
                if (entry.children.length) { entry.collapsibleState = vscode.TreeItemCollapsibleState.Collapsed; }
                child.children.push(entry);
            }
            for (const check of allChecks) {
                if (check.review_step_id === step.step_id && !linked.has(check.gate_execution_id)) {
                    child.children.push(checkRow(check));
                }
            }
            if (child.children.length) { child.collapsibleState = vscode.TreeItemCollapsibleState.Collapsed; }
            return child;
        });
        items.push(item);
    }
    return items;
}

export function progressRows(progress: Progress, connection: Connection, error?: string): RunTreeItem[] {
    const items: RunTreeItem[] = [];
    const step = progress.current_step_id;
    const state = labels[progress.state] ?? labels.unknown;
    items.push(row(state, 'details', step ? (steps[step] ?? step) : undefined));
    if (progress.waiting_reason === 'max_sessions') {
        items.push(row('Đã dùng hết số phiên AI cho phép', 'details'));
    }
    if (progress.source_step_id) {
        items.push(row(`Bước sinh đầu ra: ${steps[progress.source_step_id] ?? progress.source_step_id}`));
    }
    if (progress.handoff) {
        items.push(row('Xem chi tiết bàn giao', 'details', String(progress.handoff.explanation ?? '')));
    }
    if (!error && progress.allowed_actions.includes('resume')) {
        items.push(row('Tiếp tục lượt', 'resume'));
    }
    if (!error && progress.allowed_actions.includes('resume_evidence')) {
        items.push(row('Hướng dẫn nộp bằng chứng phục hồi', 'help'));
    }
    if (progress.target) {
        if (progress.state === 'decision_pending') { items.push(row('Đã nhận chữ ký, chờ áp dụng')); }
        if (!error && connection.reviewSnapshot) {
            items.push(row('Xem bản duyệt', 'snapshot'));
            if (progress.state === 'awaiting_review' &&
                progress.target.actions.some(action => action === 'approve' || action === 'reject')) {
                items.push(row('Xuất yêu cầu ký', 'request'), row('Nộp chữ ký', 'submit'));
            }
            if (progress.state === 'awaiting_review' && progress.target.actions.includes('revise')) {
                items.push(row('Hướng dẫn gửi bản sửa', 'help'));
            }
        } else if (!connection.reviewSnapshot) {
            items.push(row('Duyệt qua CLI', 'help'));
        }
    }
    if (['completed', 'rejected'].includes(progress.state)) {
        items.push(row('Xem kết quả lượt', 'details'));
    }
    return items;
}

export function activate(context: vscode.ExtensionContext): void {
    const host = hostId();
    const output = vscode.window.createOutputChannel('wsx');
    const runs = new Runs(context.workspaceState, host, output);
    const reviews = new Reviews(runs, context);
    const storage = context.globalStorageUri.fsPath;
    const changes = new vscode.EventEmitter<void>();
    const getConnection = () => {
        const saved = context.workspaceState.get<Connection>('connection');
        return saved?.host === host &&
            vscode.workspace.workspaceFolders?.some(folder => pathKey(folder.uri.fsPath) === pathKey(saved.workspace))
            ? saved : undefined;
    };
    let connectionError: string | undefined;
    const selectedContext = () => runs.selection && runKey(runs.selection.ref);

    const view = vscode.window.createTreeView<RunTreeItem>('wsx.runs', {
        treeDataProvider: {
            onDidChangeTreeData: changes.event,
            getTreeItem: item => item,
            getChildren: item => {
                if (item) { return item.children; }
                if (!vscode.workspace.isTrusted) {
                    return [row('Cấp Workspace Trust để dùng wsx', 'trust'), row('Mở hướng dẫn', 'help')];
                }
                const connection = getConnection();
                const items = [row(connection ? 'Đổi thiết lập wsx' : 'Thiết lập wsx', 'setup',
                    connection ? undefined : 'Chọn wsx và kho trạng thái trên host hiện tại.'), row('Mở hướng dẫn', 'help')];
                if (connection) {
                    items.push(row(`Kết nối ${connection.mode}`, undefined, `${connection.host} · ${connection.executable}`),
                        row('Kiểm tra kết nối', 'check'), row('Mở lượt theo mã', 'open'));
                    if (connectionError) { items.push(row('Kiểm tra lại kết nối', 'check', connectionError)); }
                    if (connection.enqueue === false) {
                        items.push(row('Cập nhật CLI để gửi lượt qua hàng chờ', 'schedulerHelp'));
                    } else {
                        const { status, error } = runs.scheduler;
                        if (!status?.dispatch_ready) {
                            items.push(row(error ? 'Chưa xác định tình trạng điều phối' : 'Điều phối chưa sẵn sàng',
                                'schedulerHelp', error ?? 'Kiểm tra hoặc chạy dispatch trên host.'));
                        }
                        if (!connectionError) {
                            items.push(connection.mode === 'mẫu'
                                ? row(connection.preparedTask ? 'Chạy mẫu' : 'Chọn fixture mẫu', connection.preparedTask ? 'demo' : 'setup')
                                : row('Khởi chạy tác vụ', 'start'));
                        }
                    }
                }
                const selection = runs.selection;
                if (!selection) {
                    const recent = recentRunRows(runs);
                    if (recent.length) {
                        const list = row('Lượt mở gần đây');
                        list.collapsibleState = vscode.TreeItemCollapsibleState.Expanded;
                        list.children = recent;
                        items.push(list);
                    }
                    return items;
                }
                const ref = selection.ref;
                const { status, progress, error } = runs.observation;
                const run = row(runLabel(ref, selection.taskFile), undefined, runContext(ref));
                const context = selectedContext()!;
                run.id = context;
                run.collapsibleState = vscode.TreeItemCollapsibleState.Expanded;
                items.push(run);
                const children = run.children;
                const copy = row('Sao chép mã lượt', 'copyRunId', ref.runId);
                copy.command!.arguments = [context];
                children.push(row('Về danh sách lượt', 'recent'), copy, row('Làm mới', 'refresh'), row('Chẩn đoán', 'log'));
                if (runs.notice) { children.push(row(runs.notice)); }
                children.push(...observationRows(runs.observation, context, selection.connection.reviewSnapshot));
                if (progress) { children.push(...progressRows(progress, selection.connection, error)); }
                if (!status) { return items; }
                const { checkpoint, usage, limits, target, attempt, handoff } = status;
                if (!runs.observation.stages?.length) {
                    children.push(row(labels[status.state] ?? labels.unknown, 'details',
                        `Checkpoint ${checkpoint.sequence}`));
                }
                if (attempt) { children.push(row(`Lần thử ${attempt.ordinal ?? attempt.attempt_id ?? 'hiện tại'}`)); }
                children.push(row(`Thời gian ${(usage.active_ns / 1e9).toFixed(2)} / ${limits.max_active_seconds} giây`),
                    row(`Chi phí ${usage.cost_microunits} / ${limits.max_cost_microunits} µ${limits.currency}`,
                        undefined, `Đang giữ ${usage.reserved_microunits} µ${limits.currency}`),
                    row(`Thử lại ${usage.retries} / ${limits.max_retries}`));
                if (!error && !['completed', 'rejected'].includes(status.state)) { children.push(row('Tiếp tục lượt', 'resume')); }
                if (handoff) { children.push(row('Xem chi tiết bàn giao', 'details')); }
                if (target) {
                    children.push(row('Phiên bản duyệt', undefined, target.version_digest));
                    if (!error && selection.connection.reviewSnapshot) {
                        children.push(row('Xem bản duyệt', 'snapshot'), row('Ký qua CLI', 'help'));
                    } else if (!selection.connection.reviewSnapshot) {
                        children.push(row('Duyệt qua CLI', 'help'));
                    }
                }
                for (const request of reviews.getSaved(ref)) {
                    const applied = checkpoint.decision_ids.includes(request.request_id);
                    const current = target?.target_id === request.target_id && target.version_digest === request.version_digest;
                    const state = applied ? 'Đã áp dụng' : !current ? 'Hết hiệu lực với đích hiện tại' :
                        request.submitted ? 'Đã nhận, chờ áp dụng' : 'Đã xuất, chờ chữ ký';
                    children.push(row(`${state} · ${request.action}`, undefined, request.request_id));
                }
                return items;
            },
        },
    });
    context.subscriptions.push(output, runs, changes, view, runs.onChange(() => changes.fire()),
        vscode.workspace.onDidGrantWorkspaceTrust(() => { runs.setConnection(getConnection()); }),
        vscode.workspace.onDidChangeWorkspaceFolders(() => {
            const selected = runs.selection;
            if (selected && !vscode.workspace.workspaceFolders?.some(folder =>
                pathKey(folder.uri.fsPath) === pathKey(selected.connection.workspace))) {
                void runs.select();
            }
            runs.setConnection(getConnection());
            changes.fire();
        }),
        view.onDidChangeVisibility(event => runs.setVisible(event.visible)));
    runs.setVisible(view.visible);
    runs.setConnection(getConnection());

    function activeConnection(): Connection {
        const connection = getConnection();
        if (!connection) { throw new Error('Thiết lập lại kết nối cho host và workspace hiện tại.'); }
        return connection;
    }
    const readHelp = async () => {
        const path = vscode.Uri.joinPath(context.extensionUri, 'README.md');
        await vscode.window.showTextDocument(await vscode.workspace.openTextDocument(path));
    };
    const actions: Record<string, (id?: string, context?: string, version?: string) => unknown> = {
        help: readHelp,
        trust: () => vscode.commands.executeCommand('workbench.trust.manage'),
        schedulerHelp: async () => {
            const connection = runs.selection?.connection ?? activeConnection();
            const prefix = `wsx --state-dir "${connection.stateDir}"`;
            const content = 'Điều phối wsx trên host thực thi\n\n' +
                'Dùng bản CLI hỗ trợ hàng chờ và cấu hình kho bằng configure-scheduler.\n' +
                `Kiểm tra: ${prefix} scheduler-status\n` +
                `Khởi động hoặc khôi phục: ${prefix} dispatch\n\n` +
                'Giữ tiến trình điều phối chạy trên host để lượt đã lưu tự mở phiên khi có chỗ.';
            await vscode.window.showTextDocument(await vscode.workspace.openTextDocument({ content }));
        },
        log: () => output.show(),
        setup: async () => {
            await mkdir(storage, { recursive: true });
            const connection = await configure(storage);
            if (!connection) { return; }
            connectionError = undefined;
            await context.workspaceState.update('connection', connection);
            await runs.select();
            runs.setConnection(connection);
            void vscode.window.showInformationMessage('Đã xác minh Python, Git, OpenSSH và wsx.');
        },
        check: async () => {
            try {
                const connection = await checkConnection(activeConnection());
                await context.workspaceState.update('connection', connection);
                runs.setConnection(connection);
                connectionError = undefined;
            } catch (error) {
                connectionError = (error as Error).message;
                throw error;
            }
            void vscode.window.showInformationMessage('Python, Git, OpenSSH và wsx đã sẵn sàng.');
        },
        demo: async () => {
            const connection = activeConnection();
            if (!connection.preparedTask) { throw new Error('Chọn fixture mẫu đã chuẩn bị trong phần thiết lập wsx.'); }
            const demo = await prepareDemo(connection);
            if (await previewTask(demo.task, demo.connection)) { await runs.start(demo.connection, demo.task); }
        },
        start: async () => {
            const connection = activeConnection();
            if (connection.mode !== 'thật') { throw new Error('Chọn kết nối thật để chạy tệp tác vụ.'); }
            const task = await pickFile('Chọn tệp tác vụ JSON');
            if (task && await previewTask(task, connection)) { await runs.start(connection, task); }
        },
        open: async () => {
            const connection = activeConnection();
            const runId = (await vscode.window.showInputBox({ prompt: 'Nhập mã lượt wsx' }))?.trim();
            if (!runId) { return; }
            await runs.select(connection, runId);
            await runs.refresh(true);
        },
        recent: () => runs.select(),
        openRecent: key => {
            if (key) { return runs.openRecent(key); }
        },
        copyRunId: key => copyRunId(runs, key),
        refresh: () => runs.refresh(true),
        details: async (stepId, context) => {
            const selection = runs.selection;
            const { progress, status, error, stages } = runs.observation;
            if (!selection || (!progress && !status)) { throw new Error('Làm mới để đọc thông tin lượt.'); }
            const selectedStep = stages?.flatMap(stage => stage.steps).find(item => item.step_id === stepId);
            if (stepId) {
                if (context !== selectedContext() || !selectedStep) { throw new Error('Làm mới để đọc thông tin bước.'); }
                if (stepId !== (progress?.current_step_id ?? status?.step_id)) {
                    const content = [`Lượt ${selection.ref.runId}`, steps[stepId] ?? stepId, labels[selectedStep.state],
                        error && `Dữ liệu cũ: ${error}`].filter(Boolean).join('\n\n');
                    await vscode.window.showTextDocument(await vscode.workspace.openTextDocument({ content }));
                    return;
                }
            }
            const handoff = progress?.handoff ?? status?.handoff;
            const step = progress?.current_step_id ?? status?.step_id;
            const legacyStep = status && stages?.flatMap(stage => stage.steps).find(item => item.step_id === step);
            const state = selectedStep?.state ?? progress?.state ?? legacyStep?.state ?? status?.state ?? 'unknown';
            const requirements = handoff?.supplemental_requirements;
            const content = [`Lượt ${selection.ref.runId}`, selection.ref.stateDir, labels[state],
                step && `Bước hiện hành: ${steps[step] ?? step}`,
                progress?.waiting_reason === 'max_sessions' && 'Đang chờ một slot phiên AI.',
                error && `Dữ liệu cũ: ${error}`,
                handoff?.explanation && String(handoff.explanation),
                Array.isArray(requirements) && requirements.length > 0 && `Bằng chứng cần bổ sung\n${requirements.join('\n')}`,
                progress?.allowed_actions.includes('resume') && 'Chọn Tiếp tục lượt sau khi kiểm tra chi tiết bàn giao.',
                progress?.allowed_actions.includes('resume_evidence') && !progress.allowed_actions.includes('resume') &&
                    'Mở Hướng dẫn nộp bằng chứng phục hồi để chuẩn bị quyết định có chữ ký.',
                handoff && JSON.stringify(handoff, null, 2)].filter(Boolean).join('\n\n');
            await vscode.window.showTextDocument(await vscode.workspace.openTextDocument({ content }));
        },
        resume: async () => {
            await runs.refresh(true);
            if (runs.observation.error || (runs.observation.progress &&
                !runs.observation.progress.allowed_actions.includes('resume'))) {
                throw new Error('Chưa xác minh được điều kiện tiếp tục. Xem chi tiết lượt.');
            }
            await runs.resume();
        },
        snapshot: () => reviews.snapshot(),
        historicalSnapshot: (targetId, context, version) => {
            if (!targetId || !version || context !== selectedContext()) {
                throw new Error('Lượt đã đổi. Mở lại bản duyệt lịch sử.');
            }
            return reviews.historicalSnapshot(targetId, version);
        },
        request: () => reviews.request(),
        submit: () => reviews.submit(),
    };
    const running = new Set<string>();
    for (const [name, action] of Object.entries(actions)) {
        context.subscriptions.push(vscode.commands.registerCommand(`wsx.${name}`, async (id?: string, context?: string,
            version?: string) => {
            if (!['help', 'trust'].includes(name) && !vscode.workspace.isTrusted) {
                void vscode.window.showWarningMessage('Cấp Workspace Trust trước khi chạy lệnh wsx.');
                return;
            }
            const lock = ['start', 'demo', 'setup', 'check', 'open', 'recent', 'openRecent'].includes(name) ? 'selection' : name;
            if (running.has(lock)) { return; }
            running.add(lock);
            try {
                await action(id, context, version);
            } catch (error) {
                const message = (error as Error).message;
                output.appendLine(`[${new Date().toISOString()}] ${name}: ${message}`);
                void vscode.window.showErrorMessage(`wsx · ${message}`);
            } finally {
                running.delete(lock);
                changes.fire();
            }
        }));
    }
}
