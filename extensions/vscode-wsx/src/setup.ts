import { mkdir, readFile, realpath } from 'node:fs/promises';
import { dirname, isAbsolute, join, relative, sep } from 'node:path';
import { hostname } from 'node:os';
import { randomUUID } from 'node:crypto';
import * as vscode from 'vscode';
import { Connection, execute, pathKey, probeNavigation, readWsx, VerifiedContext, WsxCommandError } from './protocol';

export function hostId(): string {
    return JSON.stringify([process.platform, hostname(), vscode.env.remoteName ?? 'cục bộ']);
}

export async function pickFile(label: string, folders = false): Promise<string | undefined> {
    return (await vscode.window.showOpenDialog({
        openLabel: label, canSelectFiles: !folders, canSelectFolders: folders, canSelectMany: false,
    }))?.[0].fsPath;
}

export async function checkConnection(connection: Connection): Promise<Connection> {
    if (connection.host !== hostId()) {
        throw new Error('Thiết lập lại kết nối trên host hiện tại.');
    }
    await execute(connection.python, ['-I', '-c', 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)'],
        connection.workspace).catch(() => { throw new Error('Chọn Python 3.12 trở lên trên host hiện tại.'); });
    for (const [tool, args, detail] of [
        ['git', ['--version'], 'Cài Git và thêm vào PATH của VS Code.'],
        ['ssh-keygen', ['-Y', 'sign'], 'Cài OpenSSH có hỗ trợ ssh-keygen -Y sign.'],
    ] as const) {
        if (tool === 'ssh-keygen') {
            // OpenSSH trả mã 1 khi chạy thao tác ký thiếu tệp và khóa.
            const { spawnSync } = await import('node:child_process');
            const probe = spawnSync(tool, args, { cwd: connection.workspace, windowsHide: true, encoding: 'utf8', timeout: 5000 });
            if (probe.error || probe.status !== 1 || !/Too few arguments|No private key|missing|usage:/i.test(probe.stderr ?? '')
                || /unsupported|unknown|illegal/i.test(probe.stderr ?? '')) {
                throw new Error(detail);
            }
        } else {
            await execute(tool, [...args], connection.workspace).catch(() => { throw new Error(detail); });
        }
    }
    const probed = await probeNavigation(connection)
        .catch(() => { throw new Error('Không gọi được wsx. Kiểm tra lại đường dẫn đã chọn.'); });
    return bindContext(probed);
}

async function bindContext(connection: Connection): Promise<Connection> {
    const { context: saved, ...unbound } = connection;
    if (!connection.verifyContext) { return unbound; }
    const [workspace, stateDir] = await Promise.all([realpath(connection.workspace), realpath(connection.stateDir)]);
    const mode = connection.mode === 'mẫu' ? 'sample' : 'real';
    const host = JSON.stringify([process.platform, hostname().toLowerCase()]);
    const matches = (identity: VerifiedContext) => identity.execution_host === host && identity.mode === mode &&
        typeof identity.workspace === 'string' && typeof identity.state_dir === 'string' &&
        pathKey(identity.workspace) === pathKey(workspace) && pathKey(identity.state_dir) === pathKey(stateDir);
    const args = saved && matches(saved) ? ['--context', saved.context_id] : [];
    let result: (VerifiedContext & { schema_version: number }) | undefined;
    try {
        result = await readWsx<typeof result>(connection, 'context', '--workspace', workspace, '--mode', mode, ...args);
    } catch (error) {
        if (error instanceof WsxCommandError && error.kind === 'response' &&
            ['migration_required', 'context_unverified', 'context_mismatch'].some(code => code === error.response?.error)) {
            // Các thao tác 005 vẫn dùng kết nối đã chọn khi chưa thể xác minh ngữ cảnh 006.
            return unbound;
        }
        throw error;
    }
    if (result?.schema_version !== 2 || typeof result.context_id !== 'string' || !result.context_id ||
        typeof result.repo !== 'string' || !isAbsolute(result.repo) || !matches(result)) {
        throw new Error('Ngữ cảnh wsx trả về khác kết nối đã chọn.');
    }
    const inside = relative(pathKey(result.repo), pathKey(workspace));
    if (isAbsolute(inside) || inside === '..' || inside.startsWith(`..${sep}`)) {
        throw new Error('Workspace nằm ngoài repo wsx đã xác minh.');
    }
    return { ...unbound, context: result };
}

export async function configure(storage: string): Promise<Connection | undefined> {
    const folder = await vscode.window.showWorkspaceFolderPick({ placeHolder: 'Chọn workspace chạy wsx' });
    if (!folder) { return; }
    const choiceMode = await vscode.window.showQuickPick([
        { label: 'mẫu', mode: 'mẫu' as const }, { label: 'thật', mode: 'thật' as const },
    ], { placeHolder: 'Chọn chế độ wsx' });
    if (!choiceMode) { return; }
    const { mode } = choiceMode;
    const workspace = folder.uri.fsPath;
    const python = await pickFile('Chọn Python 3.12 trở lên');
    if (!python) { return; }
    const checkout = mode === 'mẫu' ? await pickFile('Chọn checkout wsx tin cậy đã có fixture', true) : undefined;
    if (mode === 'mẫu' && !checkout) { return; }
    const choice = await vscode.window.showQuickPick([
        'Kết nối bản có sẵn', ...(checkout ? ['Cài từ checkout'] : ['Cài từ bộ wheel']),
    ], { placeHolder: 'Chọn nguồn cài wsx' });
    if (!choice) { return; }
    const installed = choice === 'Kết nối bản có sẵn';
    const source = installed ? await pickFile('Chọn tệp thực thi wsx') :
        checkout ?? await pickFile('Chọn tệp wheel wsx tin cậy');
    if (!source) { return; }
    const preparedTask = checkout ? await pickFile('Chọn task.json của fixture mẫu đã chuẩn bị') : undefined;
    if (checkout && !preparedTask) { return; }
    const stateDir = await pickFile('Chọn thư mục trạng thái của runner', true);
    if (!stateDir) { return; }
    const installDir = join(storage, 'python', randomUUID());
    const scripts = join(installDir, process.platform === 'win32' ? 'Scripts' : 'bin');
    const executable = installed ? source : join(scripts, process.platform === 'win32' ? 'wsx.exe' : 'wsx');
    const confirmation = await vscode.window.showInformationMessage(
        `Host ${hostname()} · chế độ ${mode}\nPython ${python}\nNguồn ${source}\n` +
        `Tệp thực thi ${executable}\nTrạng thái ${stateDir}${preparedTask ? `\nTác vụ mẫu ${preparedTask}` : ''}`,
        { modal: true }, 'Xác nhận');
    if (!confirmation) { return; }
    return vscode.window.withProgress({ location: vscode.ProgressLocation.Notification, title: 'Thiết lập wsx' },
        async progress => {
            if (!installed) {
                progress.report({ message: 'Tạo môi trường Python riêng' });
                await mkdir(dirname(installDir), { recursive: true });
                await execute(python, ['-I', '-m', 'venv', installDir], checkout ?? storage, 120000);
                progress.report({ message: 'Cài wsx từ nguồn đã xác nhận' });
                const venvPython = join(scripts, process.platform === 'win32' ? 'python.exe' : 'python');
                const pipArgs = checkout ? ['--editable', checkout] : ['--no-index', '--find-links', dirname(source), source];
                await execute(venvPython, ['-I', '-m', 'pip', '--isolated', 'install', ...pipArgs], checkout ?? storage, 180000);
            }
            await mkdir(stateDir, { recursive: true });
            const connection = { host: hostId(), workspace, executable, stateDir, source, mode, python, checkout,
                reviewSnapshot: false, preparedTask };
            if (preparedTask) { await loadTaskProfile(preparedTask, connection); }
            return checkConnection(connection);
        });
}

export async function prepareDemo(connection: Connection): Promise<{ connection: Connection; task: string }> {
    if (connection.mode === 'mẫu' && connection.preparedTask) {
        return { connection, task: connection.preparedTask };
    }
    if (!connection.checkout || connection.mode !== 'mẫu') {
        throw new Error('Thiết lập kết nối mẫu với checkout wsx tin cậy trước.');
    }
    const root = join(connection.stateDir, randomUUID());
    await execute(connection.python, ['-X', 'utf8', '-m', 'tests.fixtures.wsx_demo', '--root', root, '--scenario', 'happy-path'],
        connection.checkout, 30000);
    const selected = await bindContext({ ...connection, stateDir: join(root, 'state') });
    return { connection: selected, task: join(root, 'task.json') };
}

async function loadTaskProfile(task: string, connection: Connection) {
    const document = JSON.parse(await readFile(task, 'utf8')) as Record<string, unknown>;
    if (typeof document.execution_profile !== 'string' ||
        (document.execution_profile === 'fixture') !== (connection.mode === 'mẫu')) {
        throw new Error('Hồ sơ trong tệp tác vụ không phù hợp chế độ kết nối.');
    }
    return document;
}

export async function previewTask(task: string, connection: Connection): Promise<boolean> {
    const document = await loadTaskProfile(task, connection);
    return !!await vscode.window.showInformationMessage(
        `Tác vụ ${String(document.task_id)} · ${document.execution_profile}\n` +
        `Đặc tả ${String(document.feature_dir)}\nChủ sở hữu ${String(document.owner)}\n` +
        `Giới hạn ${JSON.stringify(document.limits)}\nTệp ${task}\nTrạng thái ${connection.stateDir}`,
        { modal: true }, 'Khởi chạy');
}
