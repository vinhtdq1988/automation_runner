import { createHash, randomBytes } from 'node:crypto';
import * as vscode from 'vscode';
import { decodeEvidence, decodeLoopProgress, LoopDecision, LoopProgress, pathKey, Progress, readWsx } from './protocol';
import { Selection } from './runs';

const decisionLabels: Record<string, string> = {
    advance: 'Chuyển bước', retry: 'Thử lại cùng bước', await_review: 'Chờ duyệt',
    complete: 'Hoàn tất', hand_off: 'Bàn giao', recheck_review: 'Kiểm tra bản sửa',
    approve: 'Đã duyệt', reject: 'Đã từ chối',
};

function escape(value: unknown): string {
    return String(value ?? '').replace(/[&<>"']/g, character =>
        ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[character]!);
}

interface ReviewRef { id: string; digest: string }
interface EvidenceRef { id: string; gate: string | null; attempt: string | null }

export async function openLoopView(selection: Selection, fallback: Progress | LoopProgress, canReadV2: boolean,
    stillSelected: () => boolean, openReview: (ref: ReviewRef) => Promise<void>,
    labels: Record<string, string>, steps: Record<string, string>): Promise<void> {
    const { ref, connection } = selection;
    const check = () => {
        if (!stillSelected() || !vscode.workspace.isTrusted) {
            throw new Error('Lượt hoặc ngữ cảnh đã đổi. Mở lại sơ đồ.');
        }
    };
    const read = async () => {
        check();
        const args = canReadV2 ? ['--format-version', '2'] : [];
        const progress = decodeLoopProgress(await readWsx(connection, 'progress', '--run', ref.runId, ...args));
        check();
        if (progress.run_id !== ref.runId || pathKey(progress.state_dir) !== pathKey(ref.stateDir) ||
            (progress.schema_version === 2 && progress.context_id !== null &&
                progress.context_id !== connection.context?.context_id)) {
            throw new Error('Tiến trình không khớp lượt hoặc kho đã chọn.');
        }
        return progress;
    };
    const initial = canReadV2 ? await read() : fallback;
    check();
    const reviews: ReviewRef[] = [];
    const evidence: EvidenceRef[] = [];
    const panel = vscode.window.createWebviewPanel('wsxLoop', `Vòng lặp · ${ref.runId}`, vscode.ViewColumn.Active,
        { enableScripts: true, localResourceRoots: [], enableCommandUris: false });
    const nonce = randomBytes(18).toString('base64');
    const evidenceButton = (id: string, gate: string | null, attempt: string | null) => {
        if (!connection.context || !canReadV2 || (!gate && !attempt)) { return escape(id); }
        const index = evidence.push({ id, gate, attempt }) - 1;
        return `<button data-action="evidence" data-index="${index}">Mở bằng chứng ${escape(id.slice(0, 12))}</button>`;
    };
    const render = (progress: Awaited<ReturnType<typeof read>>) => {
        reviews.length = 0;
        evidence.length = 0;
        const decisions = progress.schema_version === 2 ? progress.decision_events : [];
        const decision = (event: LoopDecision) => `<li><strong>${escape(decisionLabels[event.decision] ?? event.decision)}</strong>
            <p>${escape(event.reason)} ${event.result ? `· ${escape(event.result)}` : ''}</p>
            <p>${[event.attempt_id, event.gate_execution_id].filter(Boolean).map(escape).join(' · ')}</p>
            ${event.evidence_ids.map(id => evidenceButton(id, event.gate_execution_id, event.attempt_id)).join(' ')}</li>`;
        const state = labels[progress.state] ?? progress.state;
        const workflow = progress.stages?.flatMap(stage => stage.steps) ?? [];
        const navigation = workflow.map((step, index) =>
            `<li><a href="#step-${index}">${escape(steps[step.step_id] ?? step.step_id)}</a></li>`).join('');
        const details = workflow.map((step, index) => {
            const attempts = step.attempts.map(attempt => `<li><details><summary>Phiên ${attempt.ordinal} · ${escape(attempt.state)}</summary>
                <p>${escape(attempt.attempt_id)} ${escape(attempt.retry_reason)}</p>
                <ul>${attempt.checks.map(check => `<li>Gate ${escape(check.gate_execution_id)} · ${escape(check.conclusion ?? 'Chưa có kết quả')}
                    ${check.evidence_ids.map(id => evidenceButton(id, check.gate_execution_id, attempt.attempt_id)).join(' ')}</li>`).join('')}</ul>
                </details></li>`).join('');
            const history = step.reviews.map(review => {
                const label = `Bản duyệt ${review.ordinal} · ${review.validity === 'current' ? 'Hiện hành' : review.validity}`;
                if (!review.can_open_snapshot) { return `<li>${escape(label)}</li>`; }
                const index = reviews.push({ id: review.target_id, digest: review.version_digest }) - 1;
                return `<li><button data-action="review" data-index="${index}">${escape(label)}</button></li>`;
            }).join('');
            const branches = decisions.filter(event => event.step_id === step.step_id).map(decision).join('');
            return `<section id="step-${index}" tabindex="-1"><h2>${escape(steps[step.step_id] ?? step.step_id)}</h2>
                <p>${escape(labels[step.state] ?? step.state)}</p>
                ${attempts ? `<h3>Lần thử AI</h3><ol>${attempts}</ol>` : ''}
                ${history ? `<h3>Bản duyệt</h3><ul>${history}</ul>` : ''}
                ${branches ? `<h3>Quyết định đã ghi</h3><ol>${branches}</ol>` : ''}</section>`;
        }).join('');
        const complete = progress.schema_version === 2 && progress.history_completeness === 'complete';
        panel.webview.html = `<!doctype html><html lang="vi"><head><meta charset="utf-8">
            <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'nonce-${nonce}'; script-src 'nonce-${nonce}'">
            <meta name="viewport" content="width=device-width,initial-scale=1">
            <style nonce="${nonce}">
            body{font:var(--vscode-font-size) var(--vscode-font-family);margin:2rem auto;padding:0 1rem;max-width:68rem}
            nav ol{display:flex;flex-wrap:wrap;gap:.75rem 2rem;padding-left:1.5rem}
            nav li:not(:last-child)::after{content:"→";margin-inline-start:.6rem}
            section{border:1px solid var(--vscode-panel-border);padding:1rem;margin:1rem 0;border-radius:.25rem}
            p,li{overflow-wrap:anywhere} button{padding:.3rem .6rem;margin:.2rem;background:var(--vscode-button-background);
            color:var(--vscode-button-foreground);border:1px solid transparent;cursor:pointer}
            :focus-visible,:target{outline:2px solid var(--vscode-focusBorder)}
            </style></head><body><h1>Lượt ${escape(ref.runId)}</h1><p>${escape(state)}</p>
            <button data-action="refresh" data-index="0">Làm mới tiến trình</button>
            ${complete ? '' : '<p>Lịch sử được lưu chưa đầy đủ.</p>'}
            ${progress.handoff ? `<p>${escape(progress.handoff.reason)} · ${escape(progress.handoff.explanation)}</p>` : ''}
            <nav aria-label="Thứ tự các bước"><ol>${navigation}</ol></nav><main>${details}</main>
            <script nonce="${nonce}">
            const vscode = acquireVsCodeApi();
            document.addEventListener('click', event => {
                const button = event.target.closest('button[data-action]');
                if (button) vscode.postMessage({action:button.dataset.action,index:Number(button.dataset.index)});
            });
            </script></body></html>`;
    };
    render(initial);
    const messages = panel.webview.onDidReceiveMessage(async message => {
        if (!message || !Number.isSafeInteger(message.index) || message.index < 0) { return; }
        const selectedReview = reviews[message.index];
        const selectedEvidence = evidence[message.index];
        try {
            const current = await read();
            const currentSteps = current.stages?.flatMap(stage => stage.steps) ?? [];
            if (message.action === 'refresh') {
                render(current);
            } else if (message.action === 'review') {
                const review = selectedReview;
                if (review && currentSteps.some(step => step.reviews.some(item =>
                    item.can_open_snapshot && item.target_id === review.id && item.version_digest === review.digest))) {
                    await openReview(review);
                } else { throw new Error('Bản duyệt đã đổi. Mở lại sơ đồ.'); }
            } else if (message.action === 'evidence') {
                const entry = selectedEvidence;
                if (!entry || !connection.context) { return; }
                const fromCheck = currentSteps.some(step => step.attempts.some(attempt =>
                    attempt.attempt_id === entry.attempt && attempt.checks.some(check =>
                        check.gate_execution_id === entry.gate && check.evidence_ids.includes(entry.id))));
                const fromDecision = current.schema_version === 2 && current.decision_events.some(event =>
                    event.gate_execution_id === entry.gate && event.attempt_id === entry.attempt &&
                    event.evidence_ids.includes(entry.id));
                if (!fromCheck && !fromDecision) { throw new Error('Bằng chứng đã đổi. Làm mới sơ đồ.'); }
                const context = connection.context.context_id;
                const boundTo = entry.gate ? ['--gate', entry.gate] : ['--attempt', entry.attempt!];
                const data = decodeEvidence(await readWsx(connection, 'evidence', '--context', context,
                    '--run', ref.runId, ...boundTo, '--evidence', entry.id));
                check();
                if (data.context_id !== context || data.run_id !== ref.runId || data.evidence_id !== entry.id ||
                    (entry.gate ? data.gate_execution_id !== entry.gate : data.attempt_id !== entry.attempt) ||
                    createHash('sha256').update(data.text, 'utf8').digest('hex') !== data.sha256) {
                    throw new Error('Bằng chứng không khớp lượt hoặc nội dung đã đổi.');
                }
                await vscode.window.showTextDocument(await vscode.workspace.openTextDocument({ content: data.text }));
            }
        } catch (error) {
            void vscode.window.showWarningMessage((error as Error).message);
        }
    });
    panel.onDidDispose(() => messages.dispose());
}
