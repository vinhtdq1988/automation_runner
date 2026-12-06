import { randomUUID } from 'node:crypto';
import { lstat, mkdir, mkdtemp, realpath, rmdir, unlink, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import * as vscode from 'vscode';
import { CatalogFilter, CatalogItem, CatalogTask, confirmPlan, LinkStatus, readCatalog, readPlan, repoPath,
    runStates, supportsCatalog } from './catalog';
import { Connection, ExecutionPlan, LoopProgress, Observation, pathKey, probeNavigation, Progress, ProgressCheck, readWsx,
    RunRef, runKey, WsxCommandError } from './protocol';
import { reviewLabel, Reviews, reviewValidity } from './reviews';
import { openLoopView } from './loopView';
import { Runs } from './runs';
import { checkConnection, configure, hostId, pickFile, prepareDemo, previewTask } from './setup';

const labels: Record<string, string> = {
    not_started: 'Chưa chạy', waiting_for_slot: 'Chờ khởi chạy', launch_pending: 'Chờ khởi chạy',
    running: 'Đang chạy', gate_pending: 'Đang kiểm tra', awaiting_review: 'Chờ duyệt',
    decision_pending: 'Chờ áp dụng quyết định', completed: 'Đã hoàn thành',
    rejected: 'Bị từ chối', handed_off: 'Đã bàn giao', unknown: 'Chưa xác định',
    stop_requested: 'Đang dừng', paused: 'Đã dừng',
};

const linkLabels: Record<LinkStatus, string> = {
    verified: 'Đã xác minh', planned: 'Vị trí dự kiến', missing: 'Thiếu tệp · cần đổi liên kết',
    access_denied: 'Không có quyền đọc · cần kiểm tra liên kết', unknown: 'Chưa xác minh · cần kiểm tra liên kết',
};

type CatalogRow = { item: CatalogItem; task?: CatalogTask };
type CatalogView = {
    key: string;
    filter: CatalogFilter;
    items?: CatalogItem[];
    error?: string;
    unsupported?: boolean;
};

function catalogKey(connection?: Connection): string {
    return connection ? JSON.stringify([connection.host, connection.workspace, connection.stateDir,
        connection.executable, connection.mode, connection.context?.context_id]) : '';
}

function catalogAction(title: string, action: string, key: string, target?: string): RunTreeItem {
    const node = row(title, 'catalogAction');
    node.command!.arguments = [action, key, target];
    return node;
}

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
    if (error) { items.push(row(status || progress || readAt ? 'Dữ liệu cũ' : 'Chưa xác định', undefined, error)); }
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

export function progressRows(progress: Progress | LoopProgress, connection: Connection, error?: string): RunTreeItem[] {
    const items: RunTreeItem[] = [];
    if (!error && progress.stages?.length) {
        const diagram = row('Mở sơ đồ vòng lặp', 'details');
        diagram.command!.arguments = ['loop'];
        items.push(diagram);
    }
    const step = progress.current_step_id;
    const state = labels[progress.state] ?? labels.unknown;
    items.push(row(state, 'details', step ? (steps[step] ?? step) : undefined));
    if (progress.schema_version === 2 && progress.pause_checkpoint) {
        const checkpoint = progress.pause_checkpoint;
        items.push(row('Mốc dừng đã xác minh', 'details', String(checkpoint.active_time_boundary ?? 'Trước khi tính giờ')));
        if (Array.isArray(checkpoint.review_refs) && checkpoint.review_refs.length) {
            items.push(row('Bản duyệt sẽ mở lại khi tiếp tục', 'details'));
        }
    }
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
                progress.target.actions.some(action => action === 'approve' || action === 'reject' ||
                    (action === 'revise' && connection.executionPlan))) {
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
    let catalog: CatalogView | undefined;
    const catalogTargets = new Map<string, CatalogRow>();

    async function refreshCatalog(filter?: CatalogFilter): Promise<void> {
        const connection = getConnection();
        if (!connection || !vscode.workspace.isTrusted) { return; }
        const key = catalogKey(connection);
        const previous = catalog?.key === key ? catalog : undefined;
        const snapshot: CatalogView = { key, filter: filter ?? previous?.filter ?? {} };
        catalog = snapshot;
        catalogTargets.clear();
        changes.fire();
        try {
            snapshot.unsupported = previous?.unsupported === false ? false : !await supportsCatalog(connection);
            if (!snapshot.unsupported) { snapshot.items = await readCatalog(connection, snapshot.filter); }
        } catch (error) {
            snapshot.error = (error as Error).message;
        } finally {
            if (catalog === snapshot && catalogKey(getConnection()) === key) { changes.fire(); }
        }
    }

    function catalogTree(connection: Connection): RunTreeItem {
        const key = catalogKey(connection);
        const root = row('Danh mục spec và tác vụ');
        root.id = `catalog:${key}`;
        root.collapsibleState = vscode.TreeItemCollapsibleState.Expanded;
        const current = catalog?.key === key ? catalog : undefined;
        const action = (label: string, name: string, target?: string) => catalogAction(label, name, key, target);
        root.children = [action('Làm mới danh mục', 'refresh')];
        if (current?.unsupported) {
            root.children.push(row('CLI cần hỗ trợ danh mục 006. Mở lượt trong Lịch sử vận hành.'));
            return root;
        }
        if (!current?.items) {
            root.children.push(current?.error ? row('Chưa xác minh được danh mục', undefined, current.error) :
                row('Đang đọc danh mục'));
            return root;
        }
        const { filter } = current;
        root.children.push(
            action(filter.query ? `Tìm · ${filter.query}` : 'Tìm theo tên hoặc mã', 'search'),
            action(filter.runState ? `Lọc lượt · ${labels[filter.runState]}` : 'Lọc theo trạng thái lượt', 'filter'),
            action(filter.archived ? 'Xem danh sách làm việc' : 'Xem mục đã lưu trữ', 'toggleArchived'),
        );
        if (!filter.archived) { root.children.push(action('Thêm spec', 'addSpec')); }
        for (const item of current.items) {
            const { spec } = item;
            const specId = `spec:${spec.spec_id}:${spec.revision}`;
            catalogTargets.set(specId, { item });
            const specNode = action(spec.display_name, 'entry', specId);
            specNode.id = JSON.stringify([key, specId]);
            specNode.description = [connection.workspace, connection.mode, spec.spec_id,
                spec.archived_at && 'Đã lưu trữ', linkLabels[item.source_status]].filter(Boolean).join(' · ');
            specNode.tooltip = [specNode.description, connection.host, connection.stateDir, spec.source_path].join('\n');
            const taskNodes = new Map<string, RunTreeItem>();
            specNode.children = item.tasks.map(task => {
                const taskId = `task:${task.task_ref_id}:${task.revision}`;
                catalogTargets.set(taskId, { item, task });
                const taskNode = action(task.display_name, 'entry', taskId);
                taskNode.id = JSON.stringify([key, taskId]);
                taskNode.description = [task.task_ref_id, task.archived_at && 'Đã lưu trữ',
                    linkLabels[task.link_status]].filter(Boolean).join(' · ');
                taskNode.tooltip = [taskNode.description, task.task_path].join('\n');
                taskNodes.set(task.task_ref_id, taskNode);
                return taskNode;
            });
            const matched = new Set(item.matched_run_ids);
            for (const run of item.run_links) {
                if (filter.runState && !matched.has(run.run_id)) { continue; }
                const id = `run:${run.run_id}`;
                catalogTargets.set(id, { item });
                const runNode = action(run.run_id, 'openRun', id);
                runNode.id = JSON.stringify([key, id]);
                runNode.description = [labels[run.state], filter.runState && 'Khớp bộ lọc'].filter(Boolean).join(' · ');
                const { source_path, base_commit, config_sha256 } = run.input_identity;
                runNode.tooltip = [run.run_id, runNode.description,
                    typeof source_path === 'string' && `Vị trí spec lúc tiếp nhận · ${source_path}`,
                    typeof base_commit === 'string' && `Commit cơ sở · ${base_commit}`,
                    typeof config_sha256 === 'string' && `Hash cấu hình gốc · ${config_sha256}`,
                ].filter(Boolean).join('\n');
                (taskNodes.get(run.task_ref_id ?? '') ?? specNode).children.push(runNode);
            }
            for (const node of [specNode, ...taskNodes.values()]) {
                if (node.children.length) { node.collapsibleState = vscode.TreeItemCollapsibleState.Expanded; }
            }
            root.children.push(specNode);
        }
        if (!current.items.length) { root.children.push(row('Không có mục khớp')); }
        return root;
    }

    function createView(id: string, roots: () => RunTreeItem[]): vscode.TreeView<RunTreeItem> {
        return vscode.window.createTreeView<RunTreeItem>(id, {
            treeDataProvider: {
                onDidChangeTreeData: changes.event,
                getTreeItem: item => item,
                getChildren: item => item ? item.children : roots(),
            },
        });
    }
    const settings = createView('wsx.settings', () => {
        const help = row('Mở hướng dẫn', 'help');
        if (!vscode.workspace.isTrusted) { return [row('Cấp Workspace Trust để dùng wsx', 'trust'), help]; }
        const connection = getConnection();
        if (!connection) {
            return [row('Thiết lập wsx', 'setup', 'Chọn wsx và kho trạng thái cho workspace này.'), help];
        }
        return [row(`Kết nối ${connection.mode}`, undefined, `${connection.workspace} · ${connection.stateDir}`),
            row(connectionError ? 'Kiểm tra lại kết nối' : 'Kiểm tra kết nối', 'check', connectionError),
            row('Đổi thiết lập wsx', 'reconfigure'), help];
    });
    const history = createView('wsx.history', () => {
        if (!vscode.workspace.isTrusted) { return []; }
        const items = recentRunRows(runs);
        if (!items.length) { items.push(row('Chưa có lượt đã mở trong workspace này')); }
        if (getConnection()) { items.unshift(row('Mở lượt theo mã', 'open')); }
        return items;
    });
    const view = createView('wsx.runs', () => {
        if (!vscode.workspace.isTrusted) { return []; }
        const connection = getConnection();
        const selection = runs.selection;
        const items: RunTreeItem[] = [];
        if (!connection && !selection) {
            return [row('Mở Cài đặt để kết nối wsx', 'showSettings')];
        }
        if (connection) {
            if (connectionError) { items.push(row('Kiểm tra kết nối trong Cài đặt', 'showSettings', connectionError)); }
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
                        ? row(connection.preparedTask ? 'Chạy mẫu' : 'Chọn fixture mẫu trong Cài đặt',
                            connection.preparedTask ? 'demo' : 'showSettings')
                        : row('Khởi chạy tác vụ', 'start'));
                }
            }
        }
        catalogTargets.clear();
        if (connection) { items.push(catalogTree(connection)); }
        if (!selection) { return items; }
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
        children.push(copy, row('Làm mới', 'refresh'), row('Chẩn đoán', 'log'));
        if (runs.notice) { children.push(row(runs.notice)); }
        children.push(...observationRows(runs.observation, context, selection.connection.reviewSnapshot));
        if (progress) { children.push(...progressRows(progress, selection.connection, error)); }
        for (const action of ['stop', 'continue'] as const) {
            if (runs.canControl(action)) {
                const item = row(`${action === 'stop' ? 'Dừng' : 'Tiếp tục'} ${ref.runId}`, action);
                item.command!.arguments = [context];
                children.push(item);
            }
        }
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
    });
    context.subscriptions.push(output, runs, changes, settings, view, history, runs.onChange(() => changes.fire()),
        vscode.workspace.onDidGrantWorkspaceTrust(() => {
            runs.setConnection(getConnection());
            void refreshCatalog();
        }),
        vscode.workspace.onDidChangeWorkspaceFolders(() => {
            const selected = runs.selection;
            if (selected && !vscode.workspace.workspaceFolders?.some(folder =>
                pathKey(folder.uri.fsPath) === pathKey(selected.connection.workspace))) {
                void runs.select();
            }
            runs.setConnection(getConnection());
            void refreshCatalog();
            changes.fire();
        }),
        view.onDidChangeVisibility(event => {
            runs.setVisible(event.visible);
            if (event.visible) { void refreshCatalog(); }
        }));
    runs.setVisible(view.visible);
    runs.setConnection(getConnection());
    if (view.visible) { void refreshCatalog(); }

    function activeConnection(): Connection {
        const connection = getConnection();
        if (!connection) { throw new Error('Thiết lập lại kết nối cho host và workspace hiện tại.'); }
        return connection;
    }

    function catalogInput(prompt: string, value?: string, path = false): Thenable<string | undefined> {
        return vscode.window.showInputBox({ prompt, value, validateInput: input =>
            (path ? repoPath(input) : !!input.trim() && !input.includes('\0')) ? undefined :
                path ? 'Nhập đường dẫn tương đối theo gốc repo, dùng dấu /.' : 'Nhập giá trị có nội dung.',
        });
    }

    function chooseSourceKind() {
        return vscode.window.showQuickPick([
            { label: 'Spec có sẵn', sourceKind: 'existing' },
            { label: 'Khai báo vị trí dự kiến', sourceKind: 'planned' },
        ], { placeHolder: 'Chọn loại nguồn spec' });
    }

    async function writeCatalog(connection: Connection, data: Record<string, unknown>): Promise<void> {
        const key = catalogKey(connection);
        const directory = await mkdtemp(join(tmpdir(), 'wsx-catalog-'));
        const input = join(directory, 'request.json');
        const requestId = randomUUID();
        try {
            await writeFile(input, JSON.stringify({ ...data, request_id: requestId }), { flag: 'wx', mode: 0o600 });
            const send = () => {
                if (!vscode.workspace.isTrusted || catalogKey(getConnection()) !== key) {
                    throw new Error('Kết nối đã đổi. Chọn lại mục danh mục.');
                }
                return readWsx<Record<string, unknown>>(connection, 'catalog-update',
                    '--context', connection.context!.context_id, '--input', input);
            };
            let result;
            try {
                result = await send();
            } catch (error) {
                if (!(error instanceof WsxCommandError) || error.kind !== 'no_response') { throw error; }
                result = await send();
            }
            if (result?.schema_version !== 2 || result.context_id !== connection.context!.context_id ||
                result.request_id !== requestId) {
                throw new Error('Biên nhận danh mục khác yêu cầu hoặc ngữ cảnh.');
            }
        } catch (error) {
            if (error instanceof WsxCommandError && Array.isArray(error.response?.blocking_run_ids)) {
                throw new Error(`${error.message} · Lượt đang chặn ${error.response.blocking_run_ids.join(', ')}`);
            }
            throw error;
        } finally {
            try { await unlink(input); } catch (error) {
                if ((error as NodeJS.ErrnoException).code !== 'ENOENT') { output.appendLine(String(error)); }
            }
            await rmdir(directory).catch(error => output.appendLine(String(error)));
            if (catalogKey(getConnection()) === key) { await refreshCatalog(); }
        }
    }

    async function showPlan(connection: Connection, selected: CatalogRow): Promise<void> {
        const { item: { spec }, task } = selected;
        if (!task) { throw new Error('Chọn một tác vụ để mở kế hoạch.'); }
        const key = catalogKey(connection);
        const current = () => vscode.workspace.isTrusted && catalogKey(getConnection()) === key;
        if (!(await probeNavigation(connection)).executionPlan) {
            throw new Error('Cần CLI hỗ trợ kế hoạch 006.');
        }
        const storageKey = JSON.stringify(['executionPlan', key, spec.spec_id, task.task_ref_id]);
        const saved = context.workspaceState.get<string>(storageKey);
        const read = (planId?: string) => readPlan(connection, spec.spec_id, task.task_ref_id, planId);
        let plan: ExecutionPlan;
        try {
            plan = await read(saved);
        } catch (error) {
            if (!(error instanceof WsxCommandError) || error.response?.error !== 'plan_not_found') { throw error; }
            plan = await read();
        }
        while (current()) {
            await context.workspaceState.update(storageKey, plan.plan_id);
            const source = plan.source;
            const limits = plan.limits;
            const state = { draft: 'Bản xem trước đã lưu', confirmed: 'Đã xác nhận', outdated: 'Đầu vào đã đổi' }[plan.state];
            const items: Array<vscode.QuickPickItem & { action?: 'confirm' | 'replan' | 'run' }> = [];
            if (plan.state === 'outdated' || plan.blockers.length) {
                items.push({ label: 'Lập lại kế hoạch', action: 'replan' });
            } else if (!plan.confirmed_at) {
                items.push({ label: 'Xác nhận kế hoạch', description: plan.input_digest, action: 'confirm' });
            } else if (plan.ready_to_run) {
                items.push({ label: 'Chạy theo kế hoạch đã xác nhận', description: plan.plan_id, action: 'run' });
            }
            items.push({ label: source.kind === 'existing' ? 'Nguồn spec đã chốt' : 'Vị trí spec dự kiến',
                description: source.path, detail: [source.commit, source.sha256].filter(Boolean).join(' · ') },
            { label: 'Đích trong worktree của lượt', description: plan.destination.feature_dir,
                detail: plan.destination.paths.join(', ') },
            { label: 'Giới hạn', detail: `${limits.max_retries} lần thử lại · ${limits.max_active_seconds} giây · ` +
                `${limits.max_cost_microunits} phần triệu ${limits.currency}` });
            for (const step of plan.steps) {
                const branches = step.branches.map(branch =>
                    `${branch.condition} → ${branch.next_step_id ?? branch.decision}`).join(' · ');
                items.push({ label: steps[step.step_id] ?? step.step_id,
                    description: step.approval_required ? 'Cần duyệt' : step.input_mode === 'import' ? 'Nhập spec' : step.gate?.id,
                    detail: [...step.outputs, ...(step.gate?.criteria ?? []), branches].filter(Boolean).join(' · ') });
            }
            items.push(...plan.blockers.map(blocker => ({ label: blocker.detail, description: blocker.path ?? undefined })));
            const action = await vscode.window.showQuickPick(items,
                { title: `${state} · ${task.display_name}`, placeHolder: plan.plan_id, matchOnDetail: true });
            if (!action || !current()) { return; }
            if (action.action === 'run') {
                await runs.startPlan(connection, plan);
                await vscode.commands.executeCommand('wsx.runs.focus');
                return;
            } else if (action.action === 'replan') {
                const updated = await read();
                if (updated.plan_id === plan.plan_id && updated.blockers.length) {
                    plan = updated;
                    void vscode.window.showInformationMessage(updated.blockers[0].detail);
                } else { plan = updated; }
            } else if (action.action === 'confirm') {
                try {
                    plan = await confirmPlan(connection, plan, randomUUID());
                } catch (error) {
                    if (!(error instanceof WsxCommandError) || error.kind !== 'response') { throw error; }
                    void vscode.window.showWarningMessage(error.message);
                    plan = await read(plan.plan_id);
                }
            }
        }
    }

    async function catalogEntry(connection: Connection, selected: CatalogRow, archived: boolean): Promise<void> {
        const { item, task } = selected;
        const { spec } = item;
        const entry = task ?? spec;
        const status = task ? task.link_status : item.source_status;
        const choices = [
            ...(task && !task.archived_at && !spec.archived_at ? [{ label: 'Mở kế hoạch thực thi', action: 'plan' }] : []),
            ...(status === 'verified' ? [{ label: task ? 'Mở tệp tác vụ' : 'Mở tệp spec', action: 'open' }] : []),
            { label: 'Đổi tên hiển thị', action: 'rename' },
            { label: 'Cập nhật liên kết tệp', action: 'changePath' },
            { label: entry.archived_at ? 'Khôi phục' : 'Lưu trữ', action: entry.archived_at ? 'restore' : 'archive' },
        ];
        if (!task && !spec.archived_at) { choices.push({ label: 'Thêm tác vụ', action: 'addTask' }); }
        if (!entry.archived_at && !spec.archived_at) {
            choices.push({ label: 'Liên kết lượt cũ theo mã', action: 'linkRun' });
        }
        const choice = await vscode.window.showQuickPick(choices, { placeHolder: entry.display_name });
        if (!choice) { return; }
        const target = task ? { task_ref_id: task.task_ref_id } : { spec_id: spec.spec_id };
        const action = task ? 'update_task' : 'update_spec';
        const expected_revision = entry.revision;
        switch (choice.action) {
            case 'plan':
                await showPlan(connection, selected);
                break;
            case 'open': {
                const key = catalogKey(connection);
                const fresh = (await readCatalog(connection, { query: spec.spec_id, archived }))
                    .find(result => result.spec.spec_id === spec.spec_id);
                const currentTask = fresh?.tasks.find(result => result.task_ref_id === task?.task_ref_id);
                const current = task ? currentTask : fresh?.spec;
                if (current?.revision !== expected_revision ||
                    (task ? currentTask?.link_status : fresh?.source_status) !== 'verified') {
                    throw new Error('Liên kết đã đổi hoặc chưa xác minh. Làm mới danh mục để xử lý.');
                }
                const location = join(connection.context!.repo, task ? task.task_path : spec.source_path);
                if (pathKey(await realpath(location)) !== pathKey(location) || !(await lstat(location)).isFile() ||
                    catalogKey(getConnection()) !== key) {
                    throw new Error('Đường dẫn hoặc ngữ cảnh đã đổi.');
                }
                const folder = vscode.workspace.workspaceFolders?.find(candidate =>
                    pathKey(candidate.uri.fsPath) === pathKey(connection.workspace));
                if (!folder || !vscode.workspace.isTrusted) { throw new Error('Cần workspace tin cậy.'); }
                const uri = folder.uri.with({ path: vscode.Uri.file(location).path });
                await vscode.window.showTextDocument(await vscode.workspace.openTextDocument(uri));
                break;
            }
            case 'rename': {
                const name = await catalogInput('Tên hiển thị', entry.display_name);
                if (name !== undefined) {
                    await writeCatalog(connection, { action, ...target, expected_revision, display_name: name.trim() });
                }
                break;
            }
            case 'changePath': {
                const kind = task ? undefined : await chooseSourceKind();
                if (!task && !kind) { return; }
                const path = await catalogInput('Đường dẫn tương đối theo repo', task?.task_path ?? spec.source_path, true);
                if (path !== undefined) {
                    const link = task ? { task_path: path } : { source_kind: kind?.sourceKind, source_path: path };
                    await writeCatalog(connection, { action, ...target, expected_revision, ...link });
                }
                break;
            }
            case 'addTask': {
                const display_name = await catalogInput('Tên hiển thị của tác vụ');
                if (display_name === undefined) { return; }
                const task_path = await catalogInput('Đường dẫn tác vụ JSON tương đối theo repo', undefined, true);
                if (task_path !== undefined) {
                    await writeCatalog(connection, { action: 'add_task', spec_id: spec.spec_id,
                        display_name: display_name.trim(), task_path });
                }
                break;
            }
            case 'linkRun': {
                const runId = await catalogInput('Mã lượt gốc trong kho đang kết nối');
                if (runId !== undefined) {
                    await writeCatalog(connection, { action: 'link_run', spec_id: spec.spec_id,
                        expected_revision: spec.revision, task_ref_id: task?.task_ref_id, run_id: runId.trim() });
                }
                break;
            }
            case 'archive':
            case 'restore':
                await writeCatalog(connection, { action: choice.action, ...target, expected_revision });
                break;
        }
    }

    async function manageCatalog(action?: string, key?: string, target?: string): Promise<void> {
        const connection = activeConnection();
        if (key !== undefined && key !== catalogKey(connection)) {
            throw new Error('Kết nối danh mục đã đổi.');
        }
        if (!action || action === 'refresh') { await refreshCatalog(); return; }
        if (!catalog?.items || catalog.key !== key) { throw new Error('Cần tải lại danh mục.'); }
        const filter = catalog.filter;
        switch (action) {
            case 'search': {
                const query = await vscode.window.showInputBox({ prompt: 'Tên hoặc mã spec, tác vụ hoặc lượt',
                    value: filter.query });
                if (query !== undefined && catalogKey(getConnection()) === key) {
                    await refreshCatalog({ ...filter, query: query.trim() });
                }
                break;
            }
            case 'filter': {
                const state = await vscode.window.showQuickPick([
                    { label: 'Mọi trạng thái', value: undefined },
                    ...runStates.map(value => ({ label: labels[value], value })),
                ], { placeHolder: 'Trạng thái lượt' });
                if (state && catalogKey(getConnection()) === key) {
                    await refreshCatalog({ ...filter, runState: state.value });
                }
                break;
            }
            case 'toggleArchived':
                await refreshCatalog({ archived: !filter.archived });
                break;
            case 'addSpec': {
                const name = await catalogInput('Tên hiển thị của spec');
                if (name === undefined) { return; }
                const kind = await chooseSourceKind();
                if (!kind) { return; }
                const path = await catalogInput('Đường dẫn spec tương đối theo repo', undefined, true);
                if (path !== undefined) {
                    await writeCatalog(connection, { action: 'add_spec', display_name: name.trim(),
                        source_kind: kind.sourceKind, source_path: path });
                }
                break;
            }
            case 'entry':
            case 'openRun': {
                const selected = target && catalogTargets.get(target);
                if (!selected) { throw new Error('Danh mục đã đổi. Chọn lại mục cần mở.'); }
                if (action === 'entry') {
                    await catalogEntry(connection, selected, !!filter.archived);
                } else {
                    const runId = target.slice('run:'.length);
                    const fresh = await readCatalog(connection, { ...filter, query: runId });
                    if (catalogKey(getConnection()) !== key || !fresh.some(item =>
                        item.spec.spec_id === selected.item.spec.spec_id && item.matched_run_ids.includes(runId))) {
                        throw new Error('Liên kết lượt hoặc trạng thái bộ lọc đã đổi. Làm mới danh mục.');
                    }
                    await runs.openById(connection, runId);
                    await vscode.commands.executeCommand('wsx.runs.focus');
                }
                break;
            }
        }
    }
    const readHelp = async () => {
        const path = vscode.Uri.joinPath(context.extensionUri, 'README.md');
        await vscode.window.showTextDocument(await vscode.workspace.openTextDocument(path));
    };
    const actions: Record<string, (id?: string, context?: string, version?: string) => unknown> = {
        catalogAction: manageCatalog,
        help: readHelp,
        trust: () => vscode.commands.executeCommand('workbench.trust.manage'),
        schedulerHelp: async () => {
            const connection = getConnection() ?? runs.selection?.connection ?? activeConnection();
            const prefix = `wsx --state-dir "${connection.stateDir}"`;
            const content = 'Điều phối wsx trên host thực thi\n\n' +
                'Dùng bản CLI hỗ trợ hàng chờ và cấu hình kho bằng configure-scheduler.\n' +
                `Kiểm tra: ${prefix} scheduler-status\n` +
                `Khởi động hoặc khôi phục: ${prefix} dispatch\n\n` +
                'Giữ tiến trình điều phối chạy trên host để lượt đã lưu tự mở phiên khi có chỗ.';
            await vscode.window.showTextDocument(await vscode.workspace.openTextDocument({ content }));
        },
        log: () => output.show(),
        showSettings: () => vscode.commands.executeCommand('wsx.settings.focus'),
        setup: async () => {
            if (getConnection()) {
                await vscode.commands.executeCommand('wsx.settings.focus');
                return;
            }
            await configureConnection();
        },
        reconfigure: configureConnection,
        check: async () => {
            try {
                const connection = await checkConnection(activeConnection());
                await context.workspaceState.update('connection', connection);
                runs.setConnection(connection);
                await refreshCatalog();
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
            await runs.openById(connection, runId);
            await vscode.commands.executeCommand('wsx.runs.focus');
        },
        recent: async () => {
            await runs.select();
            await vscode.commands.executeCommand('wsx.history.focus');
        },
        openRecent: async key => {
            if (!key) { return; }
            await runs.openRecent(key);
            await vscode.commands.executeCommand('wsx.runs.focus');
        },
        copyRunId: key => copyRunId(runs, key),
        refresh: () => runs.refresh(true),
        stop: key => controlSelected('stop', key),
        continue: key => controlSelected('continue', key),
        details: async (stepId, context) => {
            const selection = runs.selection;
            const { progress, status, error, stages } = runs.observation;
            if (!selection || (!progress && !status)) { throw new Error('Làm mới để đọc thông tin lượt.'); }
            if (stepId === 'loop' && progress && !error) {
                const capabilities = await probeNavigation(selection.connection);
                await openLoopView(selection, progress, !!capabilities.loopProgress,
                    () => runs.selection === selection, async reference => {
                        await runs.refresh(true);
                        if (runs.selection !== selection) { throw new Error('Lượt đã đổi.'); }
                        const target = runs.observation.progress?.target;
                        if (target?.target_id === reference.id && target.version_digest === reference.digest) {
                            await reviews.snapshot();
                        } else { await reviews.historicalSnapshot(reference.id, reference.digest); }
                    }, labels, steps);
                return;
            }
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
                progress?.schema_version === 2 && progress.pause_checkpoint &&
                    `Mốc dừng\n${JSON.stringify(progress.pause_checkpoint, null, 2)}`,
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
    async function controlSelected(action: 'stop' | 'continue', key?: string): Promise<void> {
        const selection = runs.selection;
        if (!selection || (key !== undefined && key !== runKey(selection.ref))) {
            throw new Error('Lượt đã đổi. Mở lại chi tiết lượt.');
        }
        await runs.control(action, selection);
    }
    const running = new Set<string>();
    for (const [name, action] of Object.entries(actions)) {
        context.subscriptions.push(vscode.commands.registerCommand(`wsx.${name}`, async (id?: string, context?: string,
            version?: string) => {
            if (!['help', 'trust'].includes(name) && !vscode.workspace.isTrusted) {
                void vscode.window.showWarningMessage('Cấp Workspace Trust trước khi chạy lệnh wsx.');
                return;
            }
            const lock = ['start', 'demo', 'setup', 'reconfigure', 'check', 'open', 'recent', 'openRecent',
                'catalogAction'].includes(name)
                ? 'selection' : name;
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

    async function configureConnection(): Promise<void> {
        await mkdir(storage, { recursive: true });
        const connection = await configure(storage);
        if (!connection) { return; }
        await context.workspaceState.update('connection', connection);
        connectionError = undefined;
        await runs.select();
        runs.setConnection(connection);
        await refreshCatalog();
        void vscode.window.showInformationMessage('Đã xác minh Python, Git, OpenSSH và wsx.');
    }
}
