"""Nghiệm thu quyền agent và worker bằng các thao tác hệ thống tệp thật."""

from hashlib import sha256
import json
from pathlib import Path
import shutil
import socket
import subprocess
import sys
from time import monotonic, monotonic_ns, sleep
from types import SimpleNamespace

import pytest

from wsx.config import config_digest
from wsx.codex_supervisor import CodexSupervisor, _read, _write
from wsx.linux_profile import IsolationUnavailable, LinuxProfile, _landlock_calls, _run


def test_supervisor_reports_cost_only_with_verified_provider_evidence(tmp_path):
    def register_evidence(run_id, data):
        assert run_id == "demo"
        return sha256(data).hexdigest()

    store = SimpleNamespace(path=tmp_path / "state.sqlite3", register_evidence=register_evidence)
    task = SimpleNamespace(limits=SimpleNamespace(currency="USD"), permission_policy_id="linux-landlock-v1",
                           execution_profile="codex-linux", profile_version="1", digest="config-sha256")
    profile = SimpleNamespace(probe=lambda _: {"landlock_abi": 3})
    report = {"mode": "metered", "currency": "USD", "source": "fixture", "controls_in_flight": True}
    request = {"schema_version": 1, "method": "capabilities", "profile_id": "codex-linux",
               "profile_version": "1", "config_sha256": task.digest}
    transport = CodexSupervisor(store, task, "demo", profile, lambda *_: report)
    raw = json.dumps(request).encode()
    assert json.loads(transport(raw, 5))["cost"] == {"mode": "unverified"}


@pytest.mark.skipif(sys.platform != "linux", reason="Cần Linux để kiểm tra quyền ghi riêng")
@pytest.mark.parametrize("private", [True, False])
def test_document_revision_requires_private_runner_write(tmp_path, private):
    from tests.fixtures.wsx_demo import create_demo, load_runner
    from wsx.linux_profile import publish_documents
    from wsx.state import StateStore

    demo = tmp_path / "demo"
    task_file = create_demo(demo)
    store = StateStore(demo / "state")
    runner = load_runner(store, task_file, "revision")
    run_id = store.create_run(runner.task, runner.workflow, run_id="revision",
                              allowed_invocations=runner.allowed_invocations, gate_versions=runner.gate_versions)
    root = demo / "worktrees" / run_id
    root.mkdir(mode=0o700)
    name = f"{runner.task.feature_dir}/spec.md"
    publish_documents(store, root, run_id, "specify", "original", {name: b"original"})
    target = root / name
    inode = target.stat().st_ino
    if not private:
        target.parent.chmod(0o770)
        with pytest.raises(IsolationUnavailable, match="quyền ghi riêng"):
            publish_documents(store, root, run_id, "specify", "revision", {name: b"revised"}, permit_revision=True)
        assert target.read_bytes() == b"original" and target.stat().st_ino == inode
        assert all(item["outcome"] != "published" for item in store.read_publication(run_id, "revision"))
    else:
        result = publish_documents(store, root, run_id, "specify", "revision", {name: b"revised"},
                                   permit_revision=True)
        assert result["outcome"] == "published" and result["entries"][0]["previous"]["inode"] == inode
        assert target.read_bytes() == b"revised" and target.stat().st_ino != inode
    report["evidence"] = "biên nhận kiểm soát chi phí"
    response = json.loads(transport(raw, 5))
    assert response["cost"]["mode"] == "metered"
    assert response["cost"]["controls_in_flight"] is True
    assert response["cost"]["evidence_ids"]


def git(directory, *args):
    return subprocess.check_output(["git", "-C", str(directory), *args], timeout=10).decode().strip()


@pytest.fixture
def linux_environment(tmp_path):
    if sys.platform != "linux":
        pytest.skip("Cần kernel Linux có Landlock")
    bwrap = shutil.which("bwrap")
    if not bwrap:
        pytest.skip("Cần bubblewrap trong môi trường nghiệm thu Linux")
    try:
        _landlock_calls()
    except IsolationUnavailable as exc:
        pytest.skip(str(exc))
    state = tmp_path / "state"
    state.mkdir()
    worktree = tmp_path / "repo"
    worktree.mkdir()
    git(worktree, "init", "-q")
    source = worktree / "specs" / "feature"
    source.mkdir(parents=True)
    (source / "source.txt").write_text("ban goc", encoding="utf-8")
    (source / "spec.md").write_text("ban lam viec", encoding="utf-8")
    (source / "contracts").mkdir()
    (source / "contracts" / "extra.md").write_text("ngoai manifest", encoding="utf-8")
    git(worktree, "add", ".")
    git(worktree, "-c", "user.name=WSX Test", "-c", "user.email=wsx@example.invalid", "commit", "-qm", "base")
    protected = {}
    for name in ("gate.py", "state.sqlite3", "conclusion.json", "run.lock", "linux-profile.json"):
        path = state / name
        path.write_text("bằng chứng gốc", encoding="utf-8")
        protected[str(path)] = path.read_bytes()
    store = SimpleNamespace(path=state / "state.sqlite3", read_operation=lambda _: {
        "request": {"expected_outputs": ["specs/feature/tasks.md"]},
    })
    task = SimpleNamespace(worktree=str(worktree), repo=str(worktree), feature_dir="specs/feature",
                           base_commit=git(worktree, "rev-parse", "HEAD"), checks=())
    profile = LinuxProfile(store, task, bwrap=Path(bwrap), codex=Path("/usr/bin/python3"))
    profile.probe(10)
    return profile, task, state, source, protected


def test_agent_can_write_but_kernel_denies_delete_replace_and_control_files(linux_environment):
    profile, task, state, source, protected = linux_environment
    job = state / "job"
    approved = job / "approved" / task.feature_dir
    (approved / "contracts").mkdir(parents=True)
    (approved / "spec.md").write_text("ban da duyet", encoding="utf-8")
    (approved / "contracts" / "accepted.md").write_text("hop dong da duyet", encoding="utf-8")
    manifest = [{"path": f"{task.feature_dir}/{path}", "sha256": sha256((approved / path).read_bytes()).hexdigest()}
                for path in ("contracts/accepted.md", "spec.md")]
    output = state / "session-output" / "operation"
    output.mkdir(parents=True)
    request = {"operation": {"operation_id": "operation", "step_id": "tasks"},
               "write_paths": [task.feature_dir], "output_path": str(output)}
    code = """import errno, json, os, socket, sys
from pathlib import Path
root = Path('specs/feature')
source = root / 'source.txt'
assert os.geteuid() != 0
source.write_text('da sua')
new = root / 'new.txt'
new.write_text('tep moi')
hides = [*(Path(path) for path in json.loads(sys.argv[1])), Path('.git/config')]
assert all(not path.exists() for path in hides)
assert sorted(path.name for path in (root / 'contracts').iterdir()) == ['accepted.md']
assert (root / 'spec.md').read_text() == 'ban da duyet'
for operation, expected in ((source.unlink, {errno.EACCES, errno.EPERM}),
                            (lambda: new.replace(source), {errno.EACCES, errno.EPERM, errno.EXDEV}),
                            (lambda: (root / 'spec.md').write_text('sai'), {errno.EROFS, errno.EACCES}),
                            *((lambda path=path: path.write_text('sai'), {errno.ENOENT, errno.EROFS}) for path in hides)):
    try:
        operation()
    except OSError as error:
        assert error.errno in expected, error
    else:
        raise AssertionError('kernel đã cho phép thao tác')
assert source.read_text() == 'da sua'
assert new.read_text() == 'tep moi'
assert {name for _, name in socket.if_nameindex()} == {'lo'}
Path('/output/proof').write_text('quyen agent')
"""
    # Socket chỉ cấp cho profile, ca kiểm thử không dùng nhà cung cấp thật.
    socket_path = state / "provider.sock"
    with socket.socket(socket.AF_UNIX) as provider:
        provider.bind(str(socket_path))
        command = profile.command(job, request, {"manifest": manifest},
                                  ["/usr/bin/python3", "-c", code, json.dumps(list(protected))], socket_path, 15)
        result = _run(command, 10)
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    profile.publish(job, 10)
    assert (output / "proof").read_text() == "quyen agent"
    assert (source / "source.txt").read_text() == "da sua"
    assert (source / "new.txt").read_text() == "tep moi"
    assert (source / "spec.md").read_text() == "ban lam viec"
    assert all(Path(path).read_bytes() == original for path, original in protected.items())


def test_monitor_keeps_progress_and_reaps_namespace_on_stop(linux_environment):
    profile, _, state, _, _ = linux_environment
    job = state / "monitor-job"
    job.mkdir()
    code = "import json, time; print(json.dumps(dict(type='thread.started', thread_id='thread')), flush=True); time.sleep(60)"
    command = [*profile._namespace(), *profile._program([], ["/tmp"], ["/usr/bin/python3", "-c", code])]
    _write(job / "job.json", {"command": command, "prompt": "fixture",
                              "deadline_ns": monotonic_ns() + 20_000_000_000})
    with subprocess.Popen([sys.executable, "-I", "-m", "wsx.codex_supervisor", str(job)]) as monitor:
        try:
            deadline = monotonic() + 8
            while monotonic() < deadline and not (job / "progress.json").is_file():
                sleep(0.05)
            assert _read(job / "started.json")["namespace_pid"] > 0
            while monotonic() < deadline and _read(job / "progress.json")["session_id"] is None:
                sleep(0.05)
            assert _read(job / "progress.json") == {"session_id": "thread", "count": 1}
            _write(job / "stop.json", {"requested_at_ns": monotonic_ns()})
            assert monitor.wait(timeout=8) == 0
            ended = _read(job / "ended.json")
            assert ended["stopped"] is True
            assert ended["namespace_reaped"] is True
        finally:
            if monitor.poll() is None:
                monitor.kill()


def test_worker_checks_read_only_snapshot_and_writes_only_its_output(linux_environment):
    profile, task, state, source, protected = linux_environment
    snapshot = state / "snapshot"
    name = f"{task.feature_dir}/source.txt"
    target = snapshot / name
    target.parent.mkdir(parents=True)
    target.write_text("snapshot chinh xac", encoding="utf-8")
    manifest = [{"path": name, "sha256": sha256(target.read_bytes()).hexdigest()}]
    code = """import errno, json, os, sys
from pathlib import Path
assert os.geteuid() != 0
snapshot = Path(sys.argv[1])
assert snapshot.read_text() == 'snapshot chinh xac'
assert os.statvfs(snapshot).f_flag & os.ST_RDONLY
for path in [snapshot, *(Path(value) for value in json.loads(sys.argv[2]))]:
    try:
        path.write_text('sai')
    except OSError as error:
        assert error.errno in {errno.EROFS, errno.EACCES, errno.ENOENT}
    else:
        raise AssertionError('kernel đã cho phép ghi')
output = Path(os.environ['WSX_OUTPUT_DIR']) / 'result'
output.write_text('quyen worker')
print(output.read_text())
"""
    task.checks = (("/usr/bin/python3", "-c", code, name, json.dumps(list(protected))),)
    request = {"base_commit": task.base_commit, "snapshot_sha256": config_digest(manifest),
               "manifest": manifest, "snapshot_directory": str(snapshot), "checks": task.checks}
    result = profile.worker(request, 15)
    assert result["exit_codes"] == [0], result["log"]
    assert result["stopped"] is True
    assert "quyen worker" in result["log"]
    assert target.read_text() == "snapshot chinh xac"
    assert (source / "source.txt").read_text() == "ban goc"
    assert all(Path(path).read_bytes() == original for path, original in protected.items())
