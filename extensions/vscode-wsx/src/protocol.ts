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
    migrateState?: boolean;
    verifyContext?: boolean;
    executionPlan?: boolean;
    loopProgress?: boolean;
    runControl?: boolean;
    context?: VerifiedContext;
}

export interface VerifiedContext {
    context_id: string;
    workspace: string;
    repo: string;
    execution_host: string;
    mode: 'sample' | 'real';
    state_dir: string;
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
    progress?: Progress | LoopProgress;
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

export interface PlanStep {
    step_id: string;
    outputs: string[];
    gate: { id: string; version: string; criteria: string[] } | null;
    approval_required: boolean;
    branches: { condition: string; decision: string; next_step_id: string | null }[];
    input_mode?: 'import' | 'generate' | 'review';
}

export interface ExecutionPlan {
    schema_version: 2;
    context_id: string;
    plan_id: string;
    spec_id: string;
    task_ref_id: string;
    input_digest: string;
    created_at: string;
    confirmed_at: string | null;
    state: 'draft' | 'confirmed' | 'outdated';
    ready_to_run: boolean;
    blockers: { code: string; detail: string; path: string | null }[];
    source: { kind: 'existing' | 'planned'; path: string; commit: string | null; sha256: string | null };
    destination: { feature_dir: string; paths: string[] };
    steps: PlanStep[];
    limits: Status['limits'];
}

export interface LoopDecision {
    run_id: string;
    step_id: string;
    attempt_id: string | null;
    gate_execution_id: string | null;
    event_id: string;
    result: string | null;
    decision: string;
    reason: string;
    evidence_ids: string[];
}

export interface LoopProgress extends Omit<Progress, 'schema_version' | 'state'> {
    schema_version: 2;
    state: ProgressState | 'stop_requested' | 'paused';
    context_id: string | null;
    plan_id: string | null;
    control: { stop_state: 'stop_requested' | 'paused' | null; stop_request_id: string | null;
        reason: string | null; next_action: 'wait' | 'continue' | 'review' | 'resume_evidence' | null };
    pause_checkpoint: Record<string, unknown> | null;
    history_completeness: 'complete' | 'partial' | 'unknown';
    decision_events: LoopDecision[];
}

export interface PlanAccepted extends Omit<Accepted, 'schema_version' | 'display_name'> {
    schema_version: 2;
    context_id: string;
    plan_id: string;
    display_name?: string;
}

export interface RunControlObservation {
    state: LoopProgress['state'];
    observation_revision: number;
}

export interface RunControlReceipt extends RunControlObservation {
    schema_version: 2;
    context_id: string;
    run_id: string;
    request_id: string;
    request_outcome: 'accepted' | 'already_terminal' | 'stale_revision' | 'blocked';
    reason: string | null;
    current_observation?: RunControlObservation | null;
}

export interface LoopEvidence {
    schema_version: 2;
    context_id: string;
    run_id: string;
    gate_execution_id: string | null;
    attempt_id: string | null;
    evidence_id: string;
    kind: string;
    sha256: string;
    size_bytes: number;
    text: string;
}

function nullableId(value: unknown): boolean {
    return value === null || identifier(value);
}

function digest(value: unknown): boolean {
    return typeof value === 'string' && /^[a-f0-9]{64}$/.test(value);
}

function nonnegative(value: unknown): boolean {
    return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0;
}

export function decodePlanAccepted(value: unknown): PlanAccepted {
    if (!object(value) || value.schema_version !== 2 || value.state !== 'accepted' ||
        !['context_id', 'plan_id', 'run_id'].every(key => identifier(value[key])) ||
        typeof value.state_dir !== 'string' || !isAbsolute(value.state_dir) ||
        (value.display_name !== undefined && !identifier(value.display_name))) {
        throw new Error('Biên nhận chạy theo kế hoạch không hợp lệ.');
    }
    return value as unknown as PlanAccepted;
}

function validControlObservation(value: unknown): value is RunControlObservation {
    return object(value) && nonnegative(value.observation_revision) &&
        (progressState(value.state) || value.state === 'paused' || value.state === 'stop_requested');
}

export function decodeRunControlReceipt(value: unknown): RunControlReceipt {
    if (!object(value) || value.schema_version !== 2 ||
        !['context_id', 'run_id', 'request_id'].every(key => identifier(value[key])) ||
        !['accepted', 'already_terminal', 'stale_revision', 'blocked'].some(outcome => outcome === value.request_outcome) ||
        !nullableId(value.reason) ||
        ('current_observation' in value && value.current_observation !== null &&
            !validControlObservation(value.current_observation)) || !validControlObservation(value)) {
        throw new Error('Biên nhận điều khiển lượt không hợp lệ.');
    }
    return value as unknown as RunControlReceipt;
}

function validPlanStep(step: unknown): step is PlanStep {
    return object(step) && identifier(step.step_id) && strings(step.outputs) &&
        typeof step.approval_required === 'boolean' && (step.gate === null ||
            (object(step.gate) && identifier(step.gate.id) && identifier(step.gate.version) && strings(step.gate.criteria))) &&
        Array.isArray(step.branches) && step.branches.every(branch => object(branch) &&
            identifier(branch.condition) && identifier(branch.decision) && nullableId(branch.next_step_id)) &&
        [undefined, 'import', 'generate', 'review'].some(mode => mode === step.input_mode);
}

export function decodeExecutionPlan(value: unknown): ExecutionPlan {
    if (!object(value) || value.schema_version !== 2 ||
        !['context_id', 'plan_id', 'spec_id', 'task_ref_id', 'created_at'].every(key => identifier(value[key])) ||
        !digest(value.input_digest) || !nullableId(value.confirmed_at) ||
        !['draft', 'confirmed', 'outdated'].some(state => state === value.state) ||
        typeof value.ready_to_run !== 'boolean' || !Array.isArray(value.blockers) ||
        !value.blockers.every(blocker => object(blocker) && identifier(blocker.code) &&
            identifier(blocker.detail) && nullableId(blocker.path)) ||
        !object(value.source) || (value.source.kind !== 'planned' && value.source.kind !== 'existing') ||
        !identifier(value.source.path) || !nullableId(value.source.commit) ||
        !(value.source.sha256 === null || digest(value.source.sha256)) ||
        !object(value.destination) || !identifier(value.destination.feature_dir) || !strings(value.destination.paths) ||
        !Array.isArray(value.steps) || !value.steps.every(validPlanStep) || !object(value.limits) ||
        !nonnegative(value.limits.max_retries) || !positiveOrdinal(value.limits.max_active_seconds) ||
        !nonnegative(value.limits.max_cost_microunits) || !identifier(value.limits.currency)) {
        throw new Error('Bản đọc kế hoạch thực thi không hợp lệ.');
    }
    return value as unknown as ExecutionPlan;
}

export function decodeLoopProgress(value: unknown): Progress | LoopProgress {
    if (!object(value) || value.schema_version !== 2) { return decodeProgress(value); }
    const control = value.control;
    if (!nullableId(value.context_id) || !nullableId(value.plan_id) || !object(control) ||
        ![null, 'stop_requested', 'paused'].some(state => state === control.stop_state) ||
        !nullableId(control.stop_request_id) || !nullableId(control.reason) ||
        ![null, 'wait', 'continue', 'review', 'resume_evidence'].some(action => action === control.next_action) ||
        !(value.pause_checkpoint === null || (object(value.pause_checkpoint) &&
            value.pause_checkpoint.run_id === value.run_id && positiveOrdinal(value.pause_checkpoint.checkpoint_version) &&
            identifier(value.pause_checkpoint.step_id) && nullableId(value.pause_checkpoint.source_step_id) &&
            strings(value.pause_checkpoint.operation_refs) && strings(value.pause_checkpoint.review_refs) &&
            strings(value.pause_checkpoint.evidence_ids) && nullableId(value.pause_checkpoint.active_time_boundary) &&
            object(value.pause_checkpoint.usage) && nonnegative(value.pause_checkpoint.usage.retries_used) &&
            typeof value.pause_checkpoint.usage.active_seconds_used === 'number' &&
            Number.isFinite(value.pause_checkpoint.usage.active_seconds_used) &&
            value.pause_checkpoint.usage.active_seconds_used >= 0 &&
            nonnegative(value.pause_checkpoint.usage.cost_microunits_used) &&
            identifier(value.pause_checkpoint.usage.currency))) ||
        !['complete', 'partial', 'unknown'].some(state => state === value.history_completeness) ||
        !Array.isArray(value.decision_events) || !value.decision_events.every(event => object(event) &&
            event.run_id === value.run_id && identifier(event.step_id) && identifier(event.event_id) &&
            nullableId(event.attempt_id) && nullableId(event.gate_execution_id) && nullableId(event.result) &&
            identifier(event.decision) && typeof event.reason === 'string' && strings(event.evidence_ids))) {
        throw new Error('Lịch sử vòng lặp không hợp lệ.');
    }
    const stopped = value.state === 'paused' || value.state === 'stop_requested';
    decodeProgress({ ...value, schema_version: 1, state: stopped ? 'unknown' : value.state });
    return value as unknown as LoopProgress;
}

export function decodeEvidence(value: unknown): LoopEvidence {
    if (!object(value) || value.schema_version !== 2 ||
        !['context_id', 'run_id', 'evidence_id', 'kind'].every(key => identifier(value[key])) ||
        !nullableId(value.gate_execution_id) || !nullableId(value.attempt_id) ||
        (value.gate_execution_id === null && value.attempt_id === null) ||
        !digest(value.sha256) || !nonnegative(value.size_bytes) ||
        typeof value.text !== 'string' || Buffer.byteLength(value.text, 'utf8') !== value.size_bytes) {
        throw new Error('Phản hồi bằng chứng không hợp lệ.');
    }
    return value as unknown as LoopEvidence;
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

export class WsxCommandError extends Error {
    constructor(message: string, readonly kind: 'response' | 'no_response',
        readonly exitCode?: number | string, readonly response?: Record<string, unknown>) {
        super(message);
        this.name = 'WsxCommandError';
    }
}

export function execute(executable: string, args: string[], cwd: string, timeout = 8000): Promise<string> {
    return new Promise((resolve, reject) => {
        execFile(executable, args, { cwd, timeout, windowsHide: true, maxBuffer: 8 * 1024 * 1024 },
            (error, stdout) => {
                if (error) {
                    if (!error.killed && !error.signal && typeof error.code === 'number') {
                        let result: unknown;
                        try { result = JSON.parse(stdout); } catch { /* Không có phản hồi JSON hoàn chỉnh. */ }
                        if (object(result)) {
                            const reason = typeof result.error === 'string' ? `: ${result.error}` : '';
                            const detail = typeof result.detail === 'string' ? ` (${result.detail})` : '';
                            reject(new WsxCommandError(`Mã ${error.code}${reason}${detail}`,
                                'response', error.code, result));
                            return;
                        }
                    }
                    const message = error.killed ? `${args[2] ?? 'Kiểm tra'}: hết thời gian chờ` :
                        `Không nhận được phản hồi. Mã ${error.code ?? error.signal ?? 'không rõ'}`;
                    reject(new WsxCommandError(message, 'no_response', error.code ?? undefined));
                } else {
                    resolve(stdout);
                }
            });
    });
}

export async function readWsx<T>(connection: Connection, ...args: string[]): Promise<T> {
    return readJson(connection, args) as Promise<T>;
}

export async function readObservation(connection: Connection, ...args: string[]): Promise<unknown> {
    return readJson(connection, args, 2000);
}

async function readJson(connection: Connection, args: string[], timeout?: number): Promise<unknown> {
    const raw = await execute(connection.executable, wsxArgs(connection, ...args), connection.workspace, timeout);
    try {
        return JSON.parse(raw) as unknown;
    } catch {
        throw new WsxCommandError('wsx trả phản hồi JSON không hoàn chỉnh.', 'no_response');
    }
}

export async function probeNavigation(connection: Connection): Promise<Connection> {
    const help = await execute(connection.executable, ['--help'], connection.workspace);
    const commands = /\{([^{}]*\bstatus\b[^{}]*)\}/.exec(help)?.[1].split(',');
    if (!commands) { throw new Error('Không xác định được danh sách lệnh wsx.'); }
    return { ...connection, progress: commands.includes('progress'), enqueue: commands.includes('enqueue'),
        migrateState: commands.includes('migrate-state'), verifyContext: commands.includes('context'),
        executionPlan: commands.includes('execution-plan') && commands.includes('confirm-plan'),
        loopProgress: commands.includes('progress') && commands.includes('evidence'),
        runControl: commands.includes('stop') && commands.includes('continue'),
        reviewSnapshot: commands.includes('review-snapshot') };
}
