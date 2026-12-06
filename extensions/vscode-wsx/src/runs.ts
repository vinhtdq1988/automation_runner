import { randomUUID } from 'node:crypto';
import { realpath } from 'node:fs/promises';
import { basename } from 'node:path';
import * as vscode from 'vscode';
import {
    Connection, decodeAccepted, decodeProgress, decodeSchedulerStatus, Observation, ProgressStage, ProgressState,
    RecentRun, RunRef, SchedulerStatus,
    Status, observe, pathKey, probeNavigation, readObservation, readWsx, runKey, sameRun, wsxArgs,
} from './protocol';

const legacyStages = new Map([
    ['specify', 'specification'], ['review-spec', 'specification'], ['plan', 'planning'],
    ['review-plan', 'planning'], ['tasks', 'implementation'], ['implement', 'implementation'],
]);

function legacyProgress(status: Status): ProgressStage[] {
    const stepId = status.step_id;
    if (!stepId) { return []; }
    const states: Record<string, ProgressState> = {
        completed: 'completed', rejected: 'rejected', handed_off: 'handed_off', launch_pending: 'launch_pending',
        running: status.attempt?.observed_state === 'running' ? 'running' : 'unknown',
        awaiting_review: status.target ? 'awaiting_review' : 'unknown',
    };
    return [{ stage_id: legacyStages.get(stepId) ?? 'unknown', steps: [{
        step_id: stepId, state: states[status.state] ?? 'unknown', attempts: [], reviews: [],
    }] }];
}

async function sameStore(connection: Connection, actual: string): Promise<boolean> {
    if (pathKey(connection.stateDir) === pathKey(actual)) { return true; }
    const [expected, returned] = await Promise.all([realpath(connection.stateDir), realpath(actual)]);
    return pathKey(expected) === pathKey(returned);
}

export interface Selection {
    connection: Connection;
    ref: RunRef;
    taskFile?: string;
}

interface RecentSelection extends Selection {
    ref: RecentRun;
}

interface NavigationState {
    selected?: Selection;
    recent: RecentSelection[];
}

export class Runs implements vscode.Disposable {
    selection?: Selection;
    observation: Observation = {};
    notice?: string;
    scheduler: { status?: SchedulerStatus; error?: string } = {};
    private connection?: Connection;
    private navigation: NavigationState;
    private opening?: object;
    private restoreError?: string;
    private readonly change = new vscode.EventEmitter<void>();
    readonly onChange = this.change.event;
    private readonly timer = setInterval(() => { void this.refresh(); }, 2000);
    private readonly pending = new Set<string>();
    private reading?: { selection: Selection; settled: Promise<void> };
    private schedulerReading?: { connection: Connection; settled: Promise<void> };
    private visible = false;

    constructor(private readonly state: vscode.Memento, private readonly host: string, private readonly log: vscode.OutputChannel) {
        this.navigation = state.get<NavigationState>('navigation', { selected: state.get<Selection>('selection'), recent: [] })
            ?? { recent: [] };
    }

    get recent(): readonly RecentSelection[] {
        return this.navigation.recent.filter(item => this.matchesContext(item));
    }

    dispose(): void {
        this.opening = undefined;
        this.reading = undefined;
        this.schedulerReading = undefined;
        clearInterval(this.timer);
        this.change.dispose();
    }

    setVisible(visible: boolean): void {
        this.visible = visible;
        if (visible) { void this.refresh(); }
    }

    setConnection(connection?: Connection): void {
        this.opening = undefined;
        this.connection = connection;
        const selected = this.selection;
        if (connection && selected && selected.ref.host === connection.host &&
            pathKey(selected.connection.workspace) === pathKey(connection.workspace) &&
            pathKey(selected.connection.executable) === pathKey(connection.executable)) {
            this.selection = { ...selected, connection: { ...connection, stateDir: selected.ref.stateDir } };
        }
        this.scheduler = {};
        this.schedulerReading = undefined;
        this.change.fire();
        void this.refresh(true);
    }

    async select(connection?: Connection, runId?: string, label?: string, taskFile?: string): Promise<void> {
        const opening = this.opening = {};
        if (!connection || !runId) {
            this.show();
            await this.save({ ...this.navigation, selected: undefined });
            if (this.opening === opening) { this.opening = undefined; }
            void this.refresh(true);
            return;
        }
        this.requireConnection(connection);
        const stateDir = await realpath(connection.stateDir);
        if (this.opening !== opening) { return; }
        const ref = { workspace: connection.workspace, host: connection.host, stateDir, runId, label, created: !!label };
        const previous = this.recent.find(item => sameRun(item.ref, ref));
        const selection = {
            connection: connection.stateDir === stateDir ? connection : { ...connection, stateDir },
            ref: { ...ref, label: label ?? previous?.ref.label },
            taskFile: taskFile ?? previous?.ref.taskFile,
        };
        this.show(selection);
        if (selection.ref.created) { await this.remember(selection, label, true); }
        void this.refresh(true);
    }

    async openRecent(key: string): Promise<void> {
        const saved = this.recent.find(item => runKey(item.ref) === key);
        if (!saved) { throw new Error('Lượt gần đây không thuộc workspace và host hiện tại.'); }
        await this.openSaved(saved);
    }

    private async openSaved(saved: Selection): Promise<void> {
        this.requireConnection(saved.connection);
        if (!this.matchesContext(saved)) { throw new Error('Kết nối đã lưu thuộc ngữ cảnh khác.'); }
        const opening = this.opening = {};
        try {
            const stateDir = await realpath(saved.connection.stateDir);
            if (saved.ref.workspace !== undefined && pathKey(stateDir) !== pathKey(saved.ref.stateDir)) {
                throw new Error('Đường dẫn kho trạng thái đã đổi.');
            }
            const connection = await probeNavigation({ ...saved.connection, stateDir });
            const selection = { ...saved, connection,
                ref: { ...saved.ref, workspace: connection.workspace, stateDir, created: true } };
            const observation = await this.loadObservation(selection);
            if (this.opening !== opening) { return; }
            this.requireConnection(connection);
            this.show(selection, observation);
            await this.remember(selection, observation.progress?.display_name, true);
            void this.refreshScheduler(connection);
        } finally {
            if (this.opening === opening) { this.opening = undefined; }
        }
    }

    private matchesContext({ connection, ref }: Selection): boolean {
        return connection.host === this.host && ref.host === this.host && this.inCurrentWorkspace(connection) &&
            (ref.workspace === undefined || pathKey(ref.workspace) === pathKey(connection.workspace)) &&
            pathKey(ref.stateDir) === pathKey(connection.stateDir);
    }

    private show(selection?: Selection, observation: Observation = {}): void {
        this.selection = selection;
        this.restoreError = undefined;
        this.observation = observation;
        this.notice = undefined;
        this.scheduler = {};
        this.schedulerReading = undefined;
        this.change.fire();
    }

    private save(navigation: NavigationState): Thenable<void> {
        this.navigation = navigation;
        return this.state.update('navigation', navigation);
    }

    private async remember(selection: Selection, name: string | null | undefined, touch: boolean): Promise<void> {
        const previous = this.navigation.recent.find(item => sameRun(item.ref, selection.ref));
        const label = name?.trim() || selection.ref.label;
        if (!touch && previous && label === previous.ref.label &&
            sameRun(this.navigation.selected?.ref, selection.ref)) { return; }
        selection.ref.label = label;
        const entry = { ...selection, ref: { ...selection.ref, workspace: selection.connection.workspace,
            lastOpened: touch ? new Date().toISOString() : previous?.ref.lastOpened ?? new Date().toISOString(),
            taskFile: selection.taskFile } };
        const recent = touch || !previous
            ? [entry, ...this.navigation.recent.filter(item => item !== previous)]
            : this.navigation.recent.map(item => item === previous ? entry : item);
        await this.save({ selected: selection, recent });
    }

    refresh(force = false): Promise<void> {
        if (!vscode.workspace.isTrusted || (!force && !this.visible)) { return Promise.resolve(); }
        const selection = this.selection;
        const connection = selection?.connection ?? this.connection;
        if (!connection || !this.inCurrentWorkspace(connection)) { return Promise.resolve(); }
        const scheduler = this.refreshScheduler(connection);
        const run = selection ? this.refreshRun(selection, force) : this.restoreSelection();
        return Promise.all([run, scheduler]).then(() => undefined);
    }

    private async restoreSelection(): Promise<void> {
        const saved = this.navigation.selected;
        if (this.opening || !saved || !this.matchesContext(saved)) { return; }
        try {
            await this.openSaved(saved);
        } catch (error) {
            const message = (error as Error).message;
            if (message !== this.restoreError) {
                this.restoreError = message;
                this.log.appendLine(`Không khôi phục được lượt ${saved.ref.runId}: ${message}`);
            }
        }
    }

    private refreshRun(selection: Selection, force: boolean): Promise<void> {
        if (!force && this.reading?.selection === selection) { return this.reading.settled; }
        const read = { selection, settled: Promise.resolve() };
        this.reading = read;
        read.settled = this.read(selection, () => this.reading === read && this.selection === selection)
            .finally(() => { if (this.reading === read) { this.reading = undefined; } });
        return read.settled;
    }

    private refreshScheduler(connection: Connection): Promise<void> {
        if (this.schedulerReading?.connection === connection) { return this.schedulerReading.settled; }
        const read = { connection, settled: Promise.resolve() };
        this.schedulerReading = read;
        const current = () => this.schedulerReading === read && (this.selection?.connection ?? this.connection) === connection;
        read.settled = (async () => {
            try {
                const capability = connection.enqueue === undefined ? await probeNavigation(connection) : connection;
                if (!capability.enqueue) { return; }
                const status = decodeSchedulerStatus(await readObservation(capability, 'scheduler-status'));
                if (!await sameStore(capability, status.state_dir)) { throw new Error('Phản hồi thuộc kho trạng thái khác.'); }
                if (current()) { this.scheduler = { status }; }
            } catch (error) {
                if (current()) { this.scheduler = { error: (error as Error).message }; }
            } finally {
                if (current()) {
                    this.schedulerReading = undefined;
                    this.change.fire();
                }
            }
        })();
        return read.settled;
    }

    private inCurrentWorkspace(connection: Connection): boolean {
        return !!vscode.workspace.workspaceFolders?.some(folder => pathKey(folder.uri.fsPath) === pathKey(connection.workspace));
    }

    private async loadObservation(selection: Selection): Promise<Observation> {
        const { ref, connection } = selection;
        const capability = connection.progress === undefined ? await probeNavigation(connection) : connection;
        if (capability.progress) {
            const progress = decodeProgress(await readObservation(capability, 'progress', '--run', ref.runId));
            if (progress.run_id !== ref.runId || !await sameStore(connection, progress.state_dir)) {
                throw new Error('Bản đọc tiến trình thuộc lượt hoặc kho khác.');
            }
            return { progress, stages: progress.stages, readAt: new Date() };
        }
        const status = await readObservation(capability, 'status', '--run', ref.runId) as Status;
        if (status.run_id !== ref.runId || !Number.isSafeInteger(status.checkpoint?.sequence)) {
            throw new Error('Phản hồi status thiếu mã lượt hoặc checkpoint hợp lệ.');
        }
        return { ...observe({}, status), stages: legacyProgress(status) };
    }

    private async read(selection: Selection, current: () => boolean): Promise<void> {
        try {
            const observation = await this.loadObservation(selection);
            if (!current()) { return; }
            const { progress, status } = observation;
            if (progress) {
                if ((this.observation.progress?.observation_revision ?? -1) > progress.observation_revision) {
                    throw new Error('CLI trả phiên bản quan sát cũ hơn.');
                }
            } else if (status && observe(this.observation, status) === this.observation) {
                return;
            }
            this.observation = observation;
            const firstRead = !selection.ref.created;
            selection.ref.created = true;
            await this.remember(selection, progress?.display_name, firstRead);
        } catch (error) {
            if (!current()) { return; }
            const message = (error as Error).message;
            if (this.observation.error !== message) { this.log.appendLine(`[${new Date().toISOString()}] Đọc lượt: ${message}`); }
            this.observation = { ...this.observation, error: message };
        } finally {
            this.change.fire();
        }
    }

    async start(connection: Connection, task: string): Promise<void> {
        this.requireConnection(connection);
        connection = connection.enqueue === undefined ? await probeNavigation(connection) : connection;
        if (!connection.enqueue) {
            throw new Error('Cập nhật CLI wsx có lệnh enqueue để gửi lượt qua hàng chờ.');
        }
        const stateDir = await realpath(connection.stateDir);
        const key = JSON.stringify([connection.host, connection.workspace, pathKey(stateDir), pathKey(task)]);
        const pending = this.state.get<Record<string, string>>('launchRequests', {});
        const requestId = pending[key] ?? randomUUID();
        await this.state.update('launchRequests', { ...pending, [key]: requestId });
        const result = decodeAccepted(await readWsx<unknown>(
            { ...connection, stateDir }, 'enqueue', '--task', task, '--request-id', requestId));
        if (!await sameStore({ ...connection, stateDir }, result.state_dir)) {
            throw new Error('Lượt được tiếp nhận ở thư mục trạng thái khác.');
        }
        this.requireConnection(connection);
        await this.select({ ...connection, stateDir }, result.run_id, result.display_name, basename(task));
        const updated = { ...this.state.get<Record<string, string>>('launchRequests', {}) };
        delete updated[key];
        await this.state.update('launchRequests', updated);
    }

    async resume(): Promise<void> {
        const selection = this.selection;
        if (!selection) { throw new Error('Chọn lượt trước khi tiếp tục.'); }
        await this.launch(selection, 'resume', '--run', selection.ref.runId);
    }

    private async launch(selection: Selection, operation: string, ...args: string[]): Promise<void> {
        const { connection, ref } = selection;
        this.requireConnection(connection);
        const key = runKey(ref);
        if (this.pending.has(key)) {
            throw new Error('Lượt có tiến trình trong cửa sổ này. Kiểm tra trạng thái trước.');
        }
        this.pending.add(key);
        const token = randomUUID();
        const task = new vscode.Task({ type: 'wsx', token }, vscode.TaskScope.Workspace,
            `${operation} ${ref.runId}`, 'wsx',
            new vscode.ProcessExecution(connection.executable, wsxArgs(connection, operation, ...args), {
                cwd: connection.workspace,
            }), []);
        task.presentationOptions = { reveal: vscode.TaskRevealKind.Always, panel: vscode.TaskPanelKind.Dedicated };
        const listener = vscode.tasks.onDidEndTaskProcess(event => {
            if (event.execution.task.definition.token !== token) { return; }
            listener.dispose();
            this.pending.delete(key);
            const labels: Record<number, string> = { 0: 'Hoàn tất', 2: 'Lỗi đầu vào hoặc cấu hình',
                3: 'Đã từ chối', 4: 'Đã bàn giao', 5: 'Lượt đang bận, tiếp tục theo dõi' };
            const detail = event.exitCode === undefined ? 'Tiến trình bị gián đoạn' :
                `${labels[event.exitCode] ?? 'Lỗi tiến trình'} (mã ${event.exitCode})`;
            this.log.appendLine(`[${new Date().toISOString()}] ${operation} ${ref.runId}: ${detail}`);
            if (sameRun(this.selection?.ref, ref)) {
                this.notice = detail;
                this.change.fire();
                void this.refresh(true);
            }
        });
        try {
            this.notice = `Đang chạy ${operation}. Mở terminal wsx để xem đầu ra.`;
            await vscode.tasks.executeTask(task);
            this.change.fire();
        } catch (error) {
            listener.dispose();
            this.pending.delete(key);
            throw error;
        }
    }

    private requireConnection(connection: Connection): void {
        if (!vscode.workspace.isTrusted || connection.host !== this.host || !this.inCurrentWorkspace(connection)) {
            throw new Error('Cần workspace tin cậy trên đúng host.');
        }
    }
}
