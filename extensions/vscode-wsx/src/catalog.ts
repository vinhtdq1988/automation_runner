import { Connection, decodeExecutionPlan, execute, ExecutionPlan, ProgressState, readWsx } from './protocol';

export type LinkStatus = 'verified' | 'planned' | 'missing' | 'access_denied' | 'unknown';

interface Entry {
    display_name: string;
    revision: number;
    archived_at: string | null;
}

export interface CatalogSpec extends Entry {
    spec_id: string;
    context_id: string;
    source_kind: 'existing' | 'planned';
    source_path: string;
}

export interface CatalogTask extends Entry {
    task_ref_id: string;
    spec_id: string;
    task_path: string;
    link_status: Exclude<LinkStatus, 'planned'>;
}

export const runStates = [
    'waiting_for_slot', 'launch_pending', 'running', 'gate_pending', 'awaiting_review', 'decision_pending',
    'completed', 'rejected', 'handed_off', 'unknown', 'stop_requested', 'paused',
] as const satisfies readonly (ProgressState | 'stop_requested' | 'paused')[];

export type CatalogRunState = typeof runStates[number];

export interface CatalogRun {
    run_id: string;
    spec_id: string;
    task_ref_id: string | null;
    plan_id: string | null;
    linked_at: string;
    link_kind: string;
    input_identity: Record<string, unknown>;
    state: CatalogRunState;
}

export interface CatalogItem {
    spec: CatalogSpec;
    tasks: CatalogTask[];
    run_links: CatalogRun[];
    source_status: LinkStatus;
    matched_run_ids: string[];
}

export interface CatalogFilter {
    query?: string;
    runState?: CatalogRunState;
    archived?: boolean;
}

function object(value: unknown): value is Record<string, unknown> {
    return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function text(value: unknown): value is string {
    return typeof value === 'string' && value.trim().length > 0 && !value.includes('\0');
}

export function repoPath(value: unknown): value is string {
    return text(value) && value.split('/').every(part => part && !['.', '..', '.git'].includes(part.toLowerCase()) &&
        !/[<>:"\\|?*\x00-\x1f]/.test(part) && !/[. ]$/.test(part));
}

function entry(value: unknown): value is Record<string, unknown> {
    return object(value) && text(value.display_name) && typeof value.revision === 'number' &&
        Number.isSafeInteger(value.revision) && value.revision >= 0 &&
        (value.archived_at === null || text(value.archived_at));
}

const linkStates = ['verified', 'missing', 'access_denied', 'unknown'];

export function decodeCatalog(value: unknown, contextId: string): CatalogItem[] {
    if (!object(value) || value.schema_version !== 2 || value.context_id !== contextId || !Array.isArray(value.items)) {
        throw new Error('Phản hồi danh mục khác ngữ cảnh đã chọn hoặc sai phiên bản.');
    }
    for (const item of value.items as unknown[]) {
        if (!object(item) || !entry(item.spec) || !text(item.spec.spec_id) || item.spec.context_id !== contextId ||
            (item.spec.source_kind !== 'existing' && item.spec.source_kind !== 'planned') || !repoPath(item.spec.source_path) ||
            (item.source_status !== 'planned' && !linkStates.some(status => status === item.source_status)) ||
            !Array.isArray(item.tasks) ||
            !Array.isArray(item.run_links) || !Array.isArray(item.matched_run_ids)) {
            throw new Error('Mục spec trong danh mục không hợp lệ.');
        }
        const { spec, tasks, run_links: runs, matched_run_ids: matched } = item;
        if (!tasks.every(task => entry(task) && text(task.task_ref_id) && task.spec_id === spec.spec_id &&
            repoPath(task.task_path) && linkStates.some(status => status === task.link_status))) {
            throw new Error('Liên kết tác vụ trong danh mục không hợp lệ.');
        }
        if (!runs.every(run => object(run) && text(run.run_id) && run.spec_id === spec.spec_id &&
            (run.task_ref_id === null || text(run.task_ref_id)) && (run.plan_id === null || text(run.plan_id)) &&
            text(run.link_kind) && text(run.linked_at) && object(run.input_identity) &&
            runStates.some(state => state === run.state)) ||
            !matched.every(id => text(id) && runs.some(run => run.run_id === id))) {
            throw new Error('Liên kết lượt trong danh mục không hợp lệ.');
        }
    }
    return value.items as CatalogItem[];
}

export async function readCatalog(connection: Connection, filter: CatalogFilter = {}): Promise<CatalogItem[]> {
    const context = connection.context;
    if (!context) { throw new Error('Cần xác minh kết nối wsx trước khi mở danh mục.'); }
    const args = ['--workspace', context.workspace, '--mode', context.mode];
    if (filter.query) { args.push(`--query=${filter.query}`); }
    if (filter.runState) { args.push('--run-state', filter.runState); }
    if (filter.archived) { args.push('--archived'); }
    return decodeCatalog(await readWsx(connection, 'catalog-list', ...args), context.context_id);
}

export async function supportsCatalog(connection: Connection): Promise<boolean> {
    if (connection.verifyContext === false) { return false; }
    const help = await execute(connection.executable, ['--help'], connection.workspace);
    return /\bcatalog-list\b/.test(help) && /\bcatalog-update\b/.test(help);
}

export async function readPlan(connection: Connection, specId: string, taskId: string,
    planId?: string): Promise<ExecutionPlan> {
    return planCommand(connection, specId, taskId, 'execution-plan', planId ?
        ['--plan', planId] : ['--spec', specId, '--task', taskId], planId);
}

export async function confirmPlan(connection: Connection, plan: ExecutionPlan, requestId: string): Promise<ExecutionPlan> {
    return planCommand(connection, plan.spec_id, plan.task_ref_id, 'confirm-plan',
        ['--plan', plan.plan_id, '--digest', plan.input_digest, '--request-id', requestId], plan.plan_id);
}

async function planCommand(connection: Connection, specId: string, taskId: string, command: string,
    args: string[], planId?: string): Promise<ExecutionPlan> {
    const contextId = connection.context?.context_id;
    if (!contextId) { throw new Error('Cần xác minh ngữ cảnh để mở kế hoạch.'); }
    const plan = decodeExecutionPlan(await readWsx(connection, command, '--context', contextId, ...args));
    if (plan.context_id !== contextId || plan.spec_id !== specId || plan.task_ref_id !== taskId ||
        (planId !== undefined && plan.plan_id !== planId)) {
        throw new Error('Kế hoạch trả về thuộc mục hoặc ngữ cảnh khác.');
    }
    return plan;
}
