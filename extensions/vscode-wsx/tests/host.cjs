const { spawn } = require('node:child_process');
const { closeSync, existsSync, mkdirSync, mkdtempSync, openSync, readFileSync, writeFileSync } = require('node:fs');
const { join, resolve } = require('node:path');

const extension = resolve(__dirname, '..');
const repo = resolve(extension, '../..');
const developmentPath = process.env.WSX_TEST_EXTENSION ?? extension;
const runs = join(extension, 'dist', 'host');
mkdirSync(runs, { recursive: true });

const defaultCode = join(process.env.LOCALAPPDATA ?? '', 'Programs', 'Microsoft VS Code', 'Code.exe');
const code = process.env.WSX_TEST_CODE ?? defaultCode;
const python = process.env.WSX_TEST_PYTHON ?? join(repo, '.venv', 'Scripts', 'python.exe');
const wsx = process.env.WSX_TEST_CLI ?? join(repo, '.venv', 'Scripts', 'wsx.exe');
const hostTimeoutMs = 240000;
for (const file of [code, python, wsx, join(developmentPath, 'package.json')]) {
    if (!existsSync(file)) { throw new Error(`Thiếu chương trình kiểm thử: ${file}`); }
}

function runHost(restricted) {
    const root = mkdtempSync(join(runs, restricted ? 'restricted-' : 'trusted-'));
    const profile = join(root, 'profile');
    const workspace = join(root, 'Không gian mẫu');
    const result = join(root, 'result.json');
    mkdirSync(workspace);
    mkdirSync(join(profile, 'User'), { recursive: true });
    writeFileSync(join(profile, 'User', 'settings.json'), JSON.stringify({
        'security.workspace.trust.startupPrompt': 'never',
        'security.workspace.trust.banner': 'never',
        'telemetry.telemetryLevel': 'off',
        'chat.disableAIFeatures': true,
        'update.mode': 'none',
        'workbench.startupEditor': 'none',
    }));
    return new Promise((resolveHost, rejectHost) => {
        const env = { ...process.env, WSX_HOST_RESULT: result, WSX_HOST_ROOT: root, WSX_TEST_REPO: repo,
            WSX_TEST_PYTHON: python, WSX_TEST_CLI: wsx, WSX_HOST_RESTRICTED: String(restricted) };
        delete env.ELECTRON_RUN_AS_NODE;
        const log = openSync(join(root, 'host.log'), 'w');
        const child = spawn(code, [
            '--user-data-dir', profile, '--extensions-dir', join(root, 'extensions'), '--skip-welcome', '--skip-release-notes',
            '--extensionDevelopmentPath', developmentPath, '--extensionTestsPath', join(__dirname, 'host-suite.cjs'),
            ...(restricted ? [] : ['--disable-workspace-trust']), workspace,
        ], {
            env,
            stdio: ['ignore', log, log],
        });
        closeSync(log);
        const timer = setTimeout(() => {
            child.kill();
            rejectHost(new Error(`Extension Host quá thời gian chờ. Xem hồ sơ ${root}`));
        }, hostTimeoutMs);
        child.once('error', error => { clearTimeout(timer); rejectHost(error); });
        child.once('exit', code => {
            clearTimeout(timer);
            try {
                if (!existsSync(result)) { throw new Error(`Extension Host trả mã ${code}. Xem nhật ký trong ${profile}`); }
                const outcome = JSON.parse(readFileSync(result, 'utf8'));
                if (code !== 0 || !outcome.ok) { throw new Error(outcome.error ?? `Extension Host trả mã ${code}`); }
                console.log(JSON.stringify({ ...outcome, root }));
                resolveHost();
            } catch (error) { rejectHost(error); }
        });
    });
}

(async () => {
    await runHost(false);
    await runHost(true);
})().catch(error => { console.error(error); process.exitCode = 1; });
