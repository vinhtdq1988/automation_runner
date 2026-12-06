import { readFile } from 'node:fs/promises';
import { isAbsolute, posix } from 'node:path';
import { createHash, randomUUID } from 'node:crypto';
import * as vscode from 'vscode';
import { probeNavigation, ProgressReview, readWsx, RunRef, sameRun, Target } from './protocol';
import { Runs, Selection } from './runs';
import { pickFile } from './setup';

interface Version {
    schema_version: 1;
    run_id: string;
    target_id: string;
    version_digest: string;
}

interface FileEntry { path: string; sha256: string; size_bytes: number }
interface Request {
    run_id: string;
    target_id: string;
    version_digest: string;
    request_id: string;
    action: 'approve' | 'reject' | 'revise';
    evidence_digest?: string;
}
interface SavedRequest extends Request {
    ref: RunRef;
    path: string;
    signature?: string;
    evidence?: string;
    submitted?: boolean;
}

type VersionRef = Pick<Target, 'target_id' | 'version_digest'>;

const validityLabels: Record<ProgressReview['validity'], string> = {
    current: 'Hiện hành', approved: 'Đã duyệt', rejected: 'Bị từ chối',
    superseded: 'Hết hiệu lực', unknown: 'Chưa xác định hiệu lực',
};

export function reviewLabel(review: ProgressReview): string {
    return review.ordinal === 1 ? 'Bản duyệt 1' : `Bản sửa ${review.ordinal - 1}`;
}

export function reviewValidity(review: ProgressReview): string {
    return validityLabels[review.validity];
}

function matching(version: Pick<Version, 'run_id' | 'target_id' | 'version_digest'>, ref: RunRef, target: VersionRef): boolean {
    return version.run_id === ref.runId && version.target_id === target.target_id &&
        version.version_digest === target.version_digest;
}

export class Reviews {
    private viewed?: { ref: RunRef; target: Target };
    private readonly documents = new Map<string, string>();

    constructor(private readonly runs: Runs, private readonly context: vscode.ExtensionContext,
        private readonly choose = vscode.window.showQuickPick) {
        context.subscriptions.push(
            vscode.workspace.registerTextDocumentContentProvider('wsx-review', {
                provideTextDocumentContent: uri => this.documents.get(uri.toString()) ?? '',
            }),
            vscode.workspace.onDidCloseTextDocument(doc => {
                if (doc.uri.scheme === 'wsx-review') { this.documents.delete(doc.uri.toString()); }
            }),
        );
    }

    private async current(signing = false): Promise<{ selection: Selection; target: Target }> {
        const selection = this.runs.selection;
        await this.runs.refresh(true);
        const { progress, status } = this.runs.observation;
        const target = progress ? progress.target : status?.target;
        if (!selection || selection !== this.runs.selection || !target || this.runs.observation.error) {
            throw new Error('Chưa xác minh được đích duyệt hiện tại. Làm mới trạng thái.');
        }
        const connection = selection.connection.progress === undefined ?
            await probeNavigation(selection.connection) : selection.connection;
        if (!connection.reviewSnapshot || (signing && !connection.progress)) {
            throw new Error('Bản wsx này cần duyệt qua CLI. Mở hướng dẫn để dùng request và submit.');
        }
        this.assertCurrent(selection, target);
        return { selection, target };
    }

    private assertCurrent(selection: Selection, target: VersionRef): void {
        const { progress, status } = this.runs.observation;
        const actual = progress ? progress.target : status?.target;
        if (this.runs.selection !== selection || actual?.target_id !== target.target_id ||
            actual.version_digest !== target.version_digest || this.runs.observation.error) {
            throw new Error('Đích duyệt đã đổi. Mở lại phiên bản hiện tại.');
        }
    }

    async snapshot(): Promise<void> {
        const { selection, target } = await this.current();
        try {
            if (await this.openSnapshot(selection, target)) {
                this.assertCurrent(selection, target);
                this.viewed = { ref: selection.ref, target };
            }
        } catch (error) {
            const latest = await this.current();
            if (latest.selection !== selection || (latest.target.target_id === target.target_id &&
                latest.target.version_digest === target.version_digest)) { throw error; }
            this.viewed = undefined;
            if (await this.openSnapshot(selection, latest.target)) {
                this.assertCurrent(selection, latest.target);
                this.viewed = { ref: selection.ref, target: latest.target };
            }
        }
    }

    async historicalSnapshot(targetId: string, version: string): Promise<void> {
        const selection = this.runs.selection;
        await this.runs.refresh(true);
        const review = this.runs.observation.progress?.stages?.flatMap(stage => stage.steps)
            .flatMap(step => step.reviews).find(item => item.target_id === targetId && item.version_digest === version);
        if (!selection?.connection.reviewSnapshot || this.runs.selection !== selection || this.runs.observation.error ||
            !review?.can_open_snapshot || review.validity === 'current') {
            throw new Error('Chưa xác minh được bản duyệt lịch sử. Làm mới trạng thái.');
        }
        if (await this.openSnapshot(selection, review, review)) { this.viewed = undefined; }
    }

    private async openSnapshot(selection: Selection, target: VersionRef, history?: ProgressReview): Promise<boolean> {
        const { connection, ref } = selection;
        const args = ['review-snapshot', '--run', ref.runId, '--target', target.target_id, '--version', target.version_digest];
        if (history) { args.push('--historical'); }
        const manifest = await readWsx<Version & { files: FileEntry[]; revision_directory?: string }>(connection, ...args);
        if (this.runs.selection !== selection || manifest.schema_version !== 1 || !matching(manifest, ref, target)) {
            throw new Error('Manifest không khớp đích duyệt.');
        }
        const files = [...manifest.files].sort((a, b) =>
            Number(posix.basename(b.path) === 'plan.md') - Number(posix.basename(a.path) === 'plan.md') ||
            a.path.split('/').length - b.path.split('/').length);
        const item = await this.choose(files.map(entry => ({
            label: entry.path, description: `${entry.size_bytes} byte`, detail: entry.sha256, entry,
        })), { title: history ? `${reviewLabel(history)} · ${reviewValidity(history)} · Chỉ xem` :
            `Bản duyệt ${target.version_digest}`, placeHolder: manifest.revision_directory &&
                isAbsolute(manifest.revision_directory) ? `Vị trí đặt tệp bản sửa · ${manifest.revision_directory}` : undefined });
        if (!item) { return false; }
        if (this.runs.selection !== selection) { throw new Error('Lượt đã đổi. Mở lại bản duyệt.'); }
        const result = await readWsx<Version & { file: FileEntry & { text: string } }>(
            connection, ...args, '--path', item.entry.path);
        if (result.schema_version !== 1 || !matching(result, ref, target) || result.file.path !== item.entry.path ||
            result.file.sha256 !== item.entry.sha256 || result.file.size_bytes !== item.entry.size_bytes ||
            typeof result.file.text !== 'string' || Buffer.byteLength(result.file.text, 'utf8') !== result.file.size_bytes ||
            createHash('sha256').update(result.file.text, 'utf8').digest('hex') !== result.file.sha256) {
            throw new Error('Nội dung trả về không khớp manifest.');
        }
        if (this.runs.selection !== selection) { throw new Error('Lượt đã đổi. Mở lại bản duyệt.'); }
        if (!history) { this.assertCurrent(selection, target); }
        const uri = vscode.Uri.from({
            scheme: 'wsx-review', path: `/${randomUUID()}/${history ? 'Lịch sử - ' : ''}${posix.basename(item.entry.path)}`,
        });
        this.documents.set(uri.toString(), result.file.text);
        try {
            const document = await vscode.workspace.openTextDocument(uri);
            await vscode.window.showTextDocument(document);
        } catch (error) {
            this.documents.delete(uri.toString());
            throw error;
        }
        return true;
    }

    async request(): Promise<void> {
        const { selection, target } = await this.current(true);
        const { ref, connection } = selection;
        if (!this.viewed || !sameRun(this.viewed.ref, ref) ||
            this.viewed.target.target_id !== target.target_id || this.viewed.target.version_digest !== target.version_digest) {
            throw new Error('Mở bản duyệt hiện tại trước khi xuất yêu cầu.');
        }
        const supported = (await probeNavigation(connection)).executionPlan ?
            (['approve', 'reject', 'revise'] as const) : (['approve', 'reject'] as const);
        const actions = supported.filter(action => target.actions.includes(action));
        const choice = await this.choose(actions.map(action => ({
            label: { approve: 'Duyệt', reject: 'Từ chối', revise: 'Gửi bản sửa' }[action], action,
        })), { placeHolder: 'Chọn quyết định cần ký' });
        if (!choice) { return; }
        const file = await vscode.window.showSaveDialog({ filters: { JSON: ['json'] }, saveLabel: 'Xuất yêu cầu ký' });
        if (!file) { return; }
        this.assertCurrent(selection, target);
        const args = ['request', '--run', ref.runId, '--action', choice.action, '--out', file.fsPath,
            '--target', target.target_id, '--version', target.version_digest];
        if (choice.action === 'reject') {
            const reason = await vscode.window.showInputBox({ prompt: 'Lý do từ chối', validateInput: value =>
                value.trim() ? undefined : 'Nhập lý do.' });
            if (!reason) { return; }
            this.assertCurrent(selection, target);
            args.push('--reason', reason);
        }
        let evidence: string | undefined;
        if (choice.action === 'revise') {
            evidence = await pickFile('Chọn manifest JSON của bản sửa');
            if (!evidence) { return; }
            this.assertCurrent(selection, target);
            args.push('--evidence', evidence);
        }
        const result = await readWsx<{ request_id: string }>(connection, ...args);
        const payload = JSON.parse(await readFile(file.fsPath, 'utf8')) as Request;
        if (!matching(payload, ref, target) || payload.request_id !== result.request_id || payload.action !== choice.action) {
            throw new Error('Tệp yêu cầu thuộc phiên bản khác. Mở lại bản duyệt trước khi ký.');
        }
        this.assertCurrent(selection, target);
        await this.save({ ...payload, ref, path: file.fsPath, evidence });
        void vscode.window.showInformationMessage(
            `Đã xuất ${file.fsPath}. Ký bên ngoài bằng ssh-keygen -Y sign -n wsx-control -f <khóa> <tệp-yêu-cầu>, rồi chọn Nộp chữ ký.`);
    }

    async submit(): Promise<void> {
        const { selection, target } = await this.current(true);
        const { connection, ref } = selection;
        const saved = this.getSaved(ref).filter(item => matching(item, ref, target));
        const choice = await this.choose([
            ...saved.map(item => ({ label: item.request_id, description: item.path, path: item.path, evidence: item.evidence })),
            { label: 'Chọn tệp yêu cầu JSON', description: '', path: '', evidence: undefined },
        ]);
        if (!choice) { return; }
        const path = choice.path || await pickFile('Chọn yêu cầu JSON');
        if (!path) { return; }
        const payload = JSON.parse(await readFile(path, 'utf8')) as Request;
        if (!matching(payload, ref, target) || !['approve', 'reject', 'revise'].includes(payload.action) ||
            !target.actions.includes(payload.action)) {
            throw new Error('Yêu cầu không khớp bản duyệt hiện tại. Mở lại bản hiện hành và xuất yêu cầu mới.');
        }
        const signature = await pickFile('Chọn chữ ký');
        if (!signature) { return; }
        const extra: string[] = [];
        let evidence: string | undefined;
        if (payload.action === 'revise') {
            evidence = choice.evidence ?? await pickFile('Chọn manifest JSON đã ký kèm yêu cầu');
            if (!evidence) { return; }
            if (createHash('sha256').update(await readFile(evidence)).digest('hex') !== payload.evidence_digest) {
                throw new Error('Manifest bản sửa không khớp yêu cầu đã ký.');
            }
            extra.push('--evidence', evidence);
        }
        await this.runs.refresh(true);
        this.assertCurrent(selection, target);
        const result = await readWsx<{ request_id: string; status: string }>(connection,
            'submit', '--request', path, '--signature', signature, ...extra);
        if (result.request_id !== payload.request_id) { throw new Error('Runner trả mã yêu cầu khác tệp đã chọn.'); }
        await this.save({ ...payload, ref, path, signature, evidence, submitted: true });
        await this.runs.refresh(true);
        void vscode.window.showInformationMessage(`Runner đã phản hồi yêu cầu ${result.request_id}. Xem checkpoint để xác nhận đã áp dụng.`);
    }

    private async save(request: SavedRequest): Promise<void> {
        const data = this.context.workspaceState.get<SavedRequest[]>('requests', []);
        await this.context.workspaceState.update('requests',
            [...data.filter(item => item.request_id !== request.request_id), request]);
    }

    getSaved(ref: RunRef): SavedRequest[] {
        return this.context.workspaceState.get<SavedRequest[]>('requests', []).filter(item => sameRun(item.ref, ref));
    }
}
