import { execFile } from 'node:child_process';
import { isAbsolute, normalize } from 'node:path';

export interface Connection {
    host: string;
    workspace: string;
    executable: string;
    stateDir: string;
    source: string;
    mode: 'mẫu' | 'thật';
    python: string;
    checkout?: string;
    preparedTask?: string;
    reviewSnapshot: boolean;
    progress?: boolean;
    enqueue?: boolean;
}

export interface RunRef {
    workspace?: string; // Tham chiếu đã lưu trước 005 có thể chưa có workspace.
    host: string;
    stateDir: string;
    runId: string;
    created: boolean;
    label?: string;
}

export interface RecentRun extends RunRef {
    workspace: string;
    lastOpened: string;
    taskFile?: string;
}

export interface Target {
    target_id: string;
    version_digest: string;
    actions: string[];
}

export interface Status {
    run_id: string;
    state: string;
    step_id: string | null;
    attempt: { ordinal?: number; attempt_id?: string; observed_state?: string } | null;
    checkpoint: { sequence: number; decision_ids: string[] };
    usage: { active_ns: number; cost_microunits: number; reserved_microunits: number; retries: number };
    limits: { max_active_seconds: number; max_cost_microunits: number; max_retries: number; currency: string };
    target: Target | null;
    handoff: Record<string, unknown> | null;
}

export interface Observation {
    status?: Status;
    progress?: Progress;
    stages?: ProgressStage[];
    readAt?: Date;
    error?: string;
}

export interface Accepted {
    schema_version: 1;
    run_id: string;
    display_name: string;
    state_dir: string;
    state: 'accepted';
}

export interface SchedulerStatus {
    schema_version: 1;
    state_dir: string;
    dispatch_ready: boolean;
}

const progressStates = ['not_started', 'waiting_for_slot', 'launch_pending', 'running', 'gate_pending',
    'awaiting_review', 'decision_pending', 'completed', 'rejected', 'handed_off', 'unknown'] as const;

export type ProgressState = typeof progressStates[number];

const attemptStates = ['running', 'finished', 'stopped_safe', 'unverified'] as const;
const checkKinds = ['attempt_output', 'review_revision'] as const;
const conclusions = ['pass', 'fail', 'unverified', null] as const;
const reviewValidities = ['current', 'approved', 'rejected', 'superseded', 'unknown'] as const;
const decisionActions = ['approve', 'reject', 'revise'] as const;
const decisionStatuses = ['pending', 'applied', 'invalid'] as const;

export interface ProgressCheck {
    gate_execution_id: string;
    source_step_id: string;
    review_step_id: string | null;
    input_kind: typeof checkKinds[number];
    conclusion: typeof conclusions[number];
    evidence_ids: string[];
}

export interface ProgressAttempt {
    attempt_id: string;
    ordinal: number;
    state: typeof attemptStates[number];
    retry_reason: string | null;
    is_current: boolean;
    checks: ProgressCheck[];
}

export interface ProgressDecision {
    request_id: string;
    target_id: string;
    version_digest: string;
    action: typeof decisionActions[number];
    status: typeof decisionStatuses[number];
    gate_execution_id: string | null;
}

export interface ProgressReview {
    target_id: string;
    version_digest: string;
    ordinal: number;
    gate_execution_id: string | null;
    validity: typeof reviewValidities[number];
    can_open_snapshot: boolean;
    decision: ProgressDecision | null;
}

export interface ProgressStep {
    step_id: string;
    state: ProgressState;
    attempts: ProgressAttempt[];
    reviews: ProgressReview[];
}

export interface ProgressStage {
    stage_id: string;
    steps: ProgressStep[];
}

export interface Progress {
    schema_version: 1;
    observation_revision: number;
    run_id: string;
    state_dir: string;
    display_name: string | null;
    mode: 'sample' | 'real' | null;
    created_at: string | null;
    worktree: string | null;
    state: ProgressState;
    waiting_reason: string | null;
    current_step_id: string | null;
    source_step_id: string | null;
    target: (Target & { step_id: string }) | null;
    handoff: Record<string, unknown> | null;
    allowed_actions: string[];
    stages?: ProgressStage[];
}

function object(value: unknown): value is Record<string, unknown> {
    return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function response(value: unknown): Record<string, unknown> {
    if (!object(value) || value.schema_version !== 1 || typeof value.state_dir !== 'string' || !isAbsolute(value.state_dir)) {
        throw new Error('Phản hồi wsx có phiên bản hoặc thư mục trạng thái không hợp lệ.');
    }
    return value;
}

function strings(value: unknown): value is string[] {
    return Array.isArray(value) && value.every(item => typeof item === 'string');
}

function progressState(value: unknown): value is ProgressState {
    return progressStates.some(state => state === value);
}

function identifier(value: unknown): value is string {
    return typeof value === 'string' && value.trim().length > 0;
}

function positiveOrdinal(value: unknown): boolean {
    return typeof value === 'number' && Number.isSafeInteger(value) && value > 0;
}

function validCheck(value: unknown, stepId: string): boolean {
    return object(value) && identifier(value.gate_execution_id) && value.source_step_id === stepId &&
        (value.input_kind === 'review_revision' ? (value.review_step_id === null || identifier(value.review_step_id)) :
            value.input_kind === 'attempt_output' && value.review_step_id === null) &&
        conclusions.some(conclusion => conclusion === value.conclusion) && strings(value.evidence_ids);
}

function validAttempt(value: unknown, stepId: string): boolean {
    return object(value) && identifier(value.attempt_id) && positiveOrdinal(value.ordinal) &&
        attemptStates.some(state => state === value.state) &&
        (value.retry_reason === null || typeof value.retry_reason === 'string') &&
        typeof value.is_current === 'boolean' && Array.isArray(value.checks) &&
        value.checks.every(check => validCheck(check, stepId));
}

function validReview(value: unknown): boolean {
    if (!object(value) || !identifier(value.target_id) || !identifier(value.version_digest) ||
        !positiveOrdinal(value.ordinal) || !(value.gate_execution_id === null || identifier(value.gate_execution_id)) ||
        !reviewValidities.some(validity => validity === value.validity) || typeof value.can_open_snapshot !== 'boolean') {
        return false;
    }
    const decision = value.decision;
    return decision === null || (object(decision) && identifier(decision.request_id) &&
        decision.target_id === value.target_id && decision.version_digest === value.version_digest &&
        decisionActions.some(action => action === decision.action) &&
        decisionStatuses.some(status => status === decision.status) &&
        (decision.gate_execution_id === null || identifier(decision.gate_execution_id)));
}

function validStages(value: unknown): boolean {
    if (!Array.isArray(value)) { return false; }
    const stages = new Set<string>();
    const steps = new Set<string>();
    return value.every(stage => {
        if (!object(stage) || typeof stage.stage_id !== 'string' || !stage.stage_id.trim() ||
            stages.has(stage.stage_id) || !Array.isArray(stage.steps) || !stage.steps.length) { return false; }
        stages.add(stage.stage_id);
        return stage.steps.every(step => {
            if (!object(step) || !identifier(step.step_id) || steps.has(step.step_id) || !progressState(step.state)) {
                return false;
            }
            const stepId = step.step_id;
            if (!Array.isArray(step.attempts) || !step.attempts.every(attempt => validAttempt(attempt, stepId)) ||
                !Array.isArray(step.reviews) || !step.reviews.every(validReview)) { return false; }
            steps.add(stepId);
            return true;
        });
    });
}

export function decodeAccepted(value: unknown): Accepted {
    const data = response(value);
    if (data.state !== 'accepted' || typeof data.run_id !== 'string' || !/^[a-z0-9-]+-\d{2,}$/.test(data.run_id) ||
        typeof data.display_name !== 'string' || !data.display_name.trim()) {
        throw new Error('Phản hồi tiếp nhận lượt không hợp lệ.');
    }
    return value as Accepted;
}

export function decodeSchedulerStatus(value: unknown): SchedulerStatus {
    if (typeof response(value).dispatch_ready !== 'boolean') {
        throw new Error('Tín hiệu điều phối không hợp lệ.');
    }
    return value as SchedulerStatus;
}

export function decodeProgress(value: unknown): Progress {
    const data = response(value);
    const nullable = ['display_name', 'created_at', 'worktree', 'waiting_reason', 'current_step_id', 'source_step_id'];
    const target = data.target;
    if (typeof data.run_id !== 'string' || !data.run_id || !progressState(data.state) ||
        typeof data.observation_revision !== 'number' || !Number.isSafeInteger(data.observation_revision) ||
        data.observation_revision < 0 || nullable.some(key => data[key] !== null && typeof data[key] !== 'string') ||
        ![null, 'sample', 'real'].includes(data.mode as string | null) || !strings(data.allowed_actions) ||
        (data.handoff !== null && !object(data.handoff)) || (target !== null && (!object(target) ||
            typeof target.step_id !== 'string' || typeof target.target_id !== 'string' ||
            typeof target.version_digest !== 'string' || !strings(target.actions)))) {
        throw new Error('Bản đọc tiến trình không hợp lệ.');
    }
    // CLI US1 dùng cùng phiên bản giao thức và chỉ trả dữ liệu cấp lượt.
    if ('stages' in data && !validStages(data.stages)) {
        throw new Error('Bản đọc tiến trình có giai đoạn hoặc bước không hợp lệ.');
    }
    return value as Progress;
}

export function pathKey(path: string): string {
    const value = normalize(path);
    return process.platform === 'win32' ? value.toLowerCase() : value;
}

export function runKey(ref: RunRef): string {
    return JSON.stringify([ref.workspace === undefined ? null : pathKey(ref.workspace),
        ref.host, pathKey(ref.stateDir), ref.runId]);
}

export function sameRun(a?: RunRef, b?: RunRef): boolean {
    return !!a && !!b && runKey(a) === runKey(b);
}

export function observe(previous: Observation, status: Status, readAt = new Date()): Observation {
    if (previous.status?.run_id === status.run_id && previous.status.checkpoint.sequence > status.checkpoint.sequence) {
        return previous;
    }
    return { status, readAt };
}

export function wsxArgs(connection: Connection, ...args: string[]): string[] {
    if (!isAbsolute(connection.executable) || !isAbsolute(connection.stateDir)) {
        throw new Error('Đường dẫn wsx và state-dir phải là đường dẫn tuyệt đối.');
    }
    return ['--state-dir', connection.stateDir, ...args];
}

export function execute(executable: string, args: string[], cwd: string, timeout = 8000): Promise<string> {
    return new Promise((resolve, reject) => {
        execFile(executable, args, { cwd, timeout, windowsHide: true, maxBuffer: 8 * 1024 * 1024 },
            (error, stdout) => {
                if (error) {
                    let detail = '';
                    try {
                        const result = JSON.parse(stdout);
                        detail = typeof result.error === 'string' ? `: ${result.error}` : '';
                    } catch {
                        // Giữ mã lỗi khi chương trình không trả JSON.
                    }
                    reject(new Error(error.killed ? `${args[2] ?? 'Kiểm tra'}: hết thời gian chờ` :
                        `Mã ${error.code ?? 'không rõ'}${detail}`));
                } else {
                    resolve(stdout);
                }
            });
    });
}

export async function readWsx<T>(connection: Connection, ...args: string[]): Promise<T> {
    return JSON.parse(await execute(connection.executable, wsxArgs(connection, ...args), connection.workspace)) as T;
}

export async function readObservation(connection: Connection, ...args: string[]): Promise<unknown> {
    return JSON.parse(await execute(connection.executable, wsxArgs(connection, ...args), connection.workspace, 2000));
}

export async function probeNavigation(connection: Connection): Promise<Connection> {
    const help = await execute(connection.executable, ['--help'], connection.workspace);
    const commands = /\{([^{}]*\bstatus\b[^{}]*)\}/.exec(help)?.[1].split(',');
    if (!commands) { throw new Error('Không xác định được danh sách lệnh wsx.'); }
    return { ...connection, progress: commands.includes('progress'), enqueue: commands.includes('enqueue'),
        reviewSnapshot: commands.includes('review-snapshot') };
}
