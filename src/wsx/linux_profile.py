"""Hồ sơ Linux dùng mount namespace và Landlock cho agent và worker."""

from concurrent.futures import ThreadPoolExecutor
import ctypes
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import signal
import shutil
import socket
import socketserver
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic


_WRITE_FILE = (1 << 1) | (1 << 14)  # WRITE_FILE, TRUNCATE
_CREATE = (1 << 7) | (1 << 8)       # MAKE_DIR, MAKE_REG
_REMOVE = (1 << 4) | (1 << 5) | (1 << 13)  # REMOVE_DIR, REMOVE_FILE, REFER
_FILE_CHANGES = _WRITE_FILE | _REMOVE | sum(1 << bit for bit in range(6, 13))


class IsolationUnavailable(OSError):
    """Thiếu môi trường hoặc bằng chứng cách ly bắt buộc."""


def _landlock_calls():
    if sys.platform != "linux" or platform.machine() not in {"x86_64", "aarch64"}:
        raise IsolationUnavailable("Hồ sơ Landlock hỗ trợ Linux x86_64 và aarch64")
    libc = ctypes.CDLL(None, use_errno=True)

    def syscall(number: int, *args) -> int:
        result = libc.syscall(number, *args)
        if result < 0:
            code = ctypes.get_errno()
            raise IsolationUnavailable(code, os.strerror(code))
        return result

    abi = syscall(444, None, 0, 1)
    if abi < 3:
        raise IsolationUnavailable("Cần Landlock ABI 3 trở lên")
    return libc, syscall, abi


def _restrict(write_paths: list[str], scratch: list[str]) -> None:
    class PathRule(ctypes.Structure):
        _pack_ = 1
        _fields_ = [("access", ctypes.c_uint64), ("parent_fd", ctypes.c_int32)]

    libc, syscall, _ = _landlock_calls()
    access = ctypes.c_uint64(_FILE_CHANGES)
    ruleset = syscall(444, ctypes.byref(access), ctypes.sizeof(access), 0)
    try:
        for name in [*write_paths, *scratch]:
            fd = os.open(name, os.O_PATH | os.O_CLOEXEC | os.O_NOFOLLOW)
            try:
                allowed = _WRITE_FILE
                if stat.S_ISDIR(os.fstat(fd).st_mode):
                    allowed |= _CREATE
                    if name in scratch:
                        allowed |= _REMOVE | (1 << 12)  # Liên kết trong thư mục tạm riêng.
                rule = PathRule(allowed, fd)
                syscall(445, ruleset, 1, ctypes.byref(rule), 0)
            finally:
                os.close(fd)
        if libc.prctl(38, 1, 0, 0, 0) != 0:  # PR_SET_NO_NEW_PRIVS
            raise IsolationUnavailable("Không đặt được no_new_privs")
        syscall(446, ruleset, 0)
    finally:
        os.close(ruleset)


def _forward_provider() -> None:
    """Chỉ chuyển dữ liệu đến socket riêng của job do nguồn chi phí cấp."""
    class Forward(socketserver.BaseRequestHandler):
        def handle(self) -> None:
            def copy(source: socket.socket, target: socket.socket) -> None:
                try:
                    while data := source.recv(65536):
                        target.sendall(data)
                    target.shutdown(socket.SHUT_WR)
                except OSError:
                    source.close()
                    target.close()

            with socket.socket(socket.AF_UNIX) as provider:
                provider.connect("/wsx-provider.sock")
                with ThreadPoolExecutor(max_workers=1) as executor:
                    executor.submit(copy, self.request, provider)
                    copy(provider, self.request)

    with socketserver.ThreadingTCPServer(("127.0.0.1", 9865), Forward) as server:
        parent = os.getpid()
        if os.fork() == 0:
            libc = ctypes.CDLL(None, use_errno=True)
            if libc.prctl(1, signal.SIGKILL, 0, 0, 0) != 0 or os.getppid() != parent:
                os._exit(1)
            server.serve_forever()


def _bootstrap(arguments: list[str]) -> None:
    settings = json.loads(arguments[0])
    _restrict(settings["write"], settings["scratch"])
    if settings["provider"]:
        _forward_provider()
    os.execvpe(arguments[1], arguments[1:], os.environ)


def _run(command: list[str], timeout: float, *, cwd: Path | None = None) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(command, cwd=cwd, capture_output=True, stdin=subprocess.DEVNULL,
                              timeout=timeout, env={"PATH": os.defpath, "LANG": "C.UTF-8",
                                                    "GIT_CONFIG_NOSYSTEM": "1",
                                                    "GIT_CONFIG_GLOBAL": os.devnull})
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError("Hết thời hạn chạy tiến trình Linux") from exc


class LinuxProfile:
    def __init__(self, store, task, *, bwrap: Path, codex: Path):
        self.store = store
        self.task = task
        self.bwrap = bwrap.resolve(strict=True)
        self.codex = codex.resolve(strict=True)
        self.worktree = Path(task.worktree)
        self.state = store.path.parent
        self.bootstrap = Path(__file__).resolve()
        for root in (self.worktree, Path(task.repo)):
            if any(path.is_relative_to(root) for path in (self.state, self.bwrap, self.codex, self.bootstrap)):
                raise IsolationUnavailable("Trạng thái và chương trình tin cậy phải nằm ngoài repo và worktree")

    def _namespace(self, *mounts: str) -> list[str]:
        command = [str(self.bwrap), "--unshare-all", "--unshare-user", "--disable-userns", "--die-with-parent",
                   "--new-session", "--cap-drop", "ALL", "--clearenv", "--hostname", "wsx",
                   "--ro-bind", "/usr", "/usr", "--tmpfs", "/usr/local"]
        for name in ("/bin", "/sbin", "/lib", "/lib64"):
            host = Path(name)
            if host.is_symlink():
                command.extend(("--symlink", os.readlink(host), name))
            elif host.is_dir():
                command.extend(("--ro-bind", name, name))
        command.extend(("--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp", "--dir", "/tmp/home",
                        "--ro-bind", str(self.bootstrap), "/wsx-bootstrap.py",
                        "--setenv", "HOME", "/tmp/home", "--setenv", "CODEX_HOME", "/tmp/home/codex",
                        "--setenv", "PATH", "/usr/bin:/bin", "--setenv", "LANG", "C.UTF-8",
                        "--setenv", "PYTHONDONTWRITEBYTECODE", "1", "--setenv", "GIT_CONFIG_NOSYSTEM", "1"))
        return [*command, *mounts]

    @staticmethod
    def _program(write: list[str], scratch: list[str], command: list[str], *, provider=False) -> list[str]:
        settings = json.dumps({"write": write, "scratch": scratch, "provider": provider})
        return ["--", "/usr/bin/python3", "-I", "/wsx-bootstrap.py", settings, *command]

    def probe(self, timeout: float) -> dict:
        _, _, abi = _landlock_calls()
        if os.geteuid() == 0 or not hasattr(os, "pidfd_open"):
            raise IsolationUnavailable("Hồ sơ yêu cầu tiến trình không phải root và kernel hỗ trợ pidfd")
        code = """from pathlib import Path
p = Path('/data/source')
p.write_text('đã sửa')
Path('/data/new').write_text('mới')
for operation in (p.unlink, lambda: Path('/data/new').replace(p),
                  lambda: Path('/protected/source').write_text('sai')):
    try:
        operation()
    except PermissionError:
        continue
    except OSError as error:
        if error.errno == 30:
            continue
        raise
    raise SystemExit(2)
assert p.read_text() == 'đã sửa'
"""
        with TemporaryDirectory(dir=self.state) as directory:
            root = Path(directory)
            (root / "source").write_text("gốc", encoding="utf-8")
            command = self._namespace("--bind", directory, "/data", "--ro-bind", directory, "/protected")
            result = _run([*command, *self._program(["/data"], ["/tmp"],
                                                    ["/usr/bin/python3", "-c", code])], timeout)
            if result.returncode != 0:
                raise IsolationUnavailable("Không xác minh được mount namespace và Landlock: " +
                                           result.stderr.decode(errors="replace").strip())
        return {"landlock_abi": abi, "bwrap": str(self.bwrap), "network_namespace": "private",
                "probe": "create-write-deny-unlink-replace"}

    def prepare(self, directory: Path, request: dict, timeout: float) -> dict:
        from wsx.snapshots import load

        deadline = monotonic() + timeout
        intent = self.store.read_operation(request["operation_id"])["request"]
        approved = directory / "approved"
        approved.mkdir(mode=0o700, exist_ok=True)
        expected = {item["path"]: item["sha256"] for item in request["inputs"]["manifest"]}
        found = {}
        for version in request["inputs"]["versions"]:
            snapshot = load(self.store, request["run_id"], intent["approved_snapshot_refs"][version["decision_id"]])
            if version["snapshot_sha256"] != snapshot.sha256:
                raise ValueError("Hash snapshot đã duyệt không khớp")
            for entry in snapshot.manifest:
                if entry.path in found or expected.get(entry.path) != entry.sha256:
                    raise ValueError("Tệp snapshot không khớp manifest chuẩn bị")
                target = approved / entry.path
                target.parent.mkdir(parents=True, exist_ok=True)
                if not target.exists():
                    target.write_bytes(snapshot.read(entry.path))
                    target.chmod(0o400)
                    with target.open("rb") as stream:
                        os.fsync(stream.fileno())
                if sha256(target.read_bytes()).hexdigest() != entry.sha256:
                    raise ValueError("Bản chuẩn bị khác nội dung đã duyệt")
                found[entry.path] = entry.sha256
        if found != expected:
            raise ValueError("Thiếu tệp đã duyệt")
        if request["step_id"] == "tasks":
            (approved / self.task.feature_dir / "contracts").mkdir(parents=True, exist_ok=True)
        for parent in (approved, *(path for path in approved.rglob("*") if path.is_dir())):
            descriptor = os.open(parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
        probe = self.probe(_seconds(deadline))
        self._workspace_mounts(directory, request, intent["write_paths"], intent["expected_outputs"],
                               request["inputs"]["manifest"], deadline)
        return {"read_only": True, "other_versions_hidden": True, "separate_write_area": True, "probe": probe}

    def command(self, directory: Path, request: dict, prepared: dict | None,
                codex: list[str], socket_path: Path, timeout: float) -> list[str]:
        deadline = monotonic() + timeout
        if (not socket_path.is_absolute() or not stat.S_ISSOCK(socket_path.lstat().st_mode)
                or any(socket_path.resolve().is_relative_to(Path(root))
                       for root in (self.task.repo, self.task.worktree))):
            raise IsolationUnavailable("Thiếu socket nguồn chi phí dành riêng cho job")
        intent = self.store.read_operation(request["operation"]["operation_id"])["request"]
        mounts = self._workspace_mounts(directory, request["operation"], request["write_paths"],
                                        intent["expected_outputs"], prepared["manifest"] if prepared else None,
                                        deadline)
        output = Path(request["output_path"]).resolve(strict=True)
        if output != self.state / "session-output" / request["operation"]["operation_id"]:
            raise IsolationUnavailable("Vùng đầu ra phiên không khớp mã thao tác")
        mounts.extend(("--bind", str(output), "/output", "--ro-bind", str(self.codex), "/wsx-codex",
                       "--ro-bind", str(socket_path), "/wsx-provider.sock", "--setenv", "OPENAI_BASE_URL",
                       "http://127.0.0.1:9865/v1", "--setenv", "OPENAI_API_KEY", "wsx-provider",
                       "--setenv", "SPECIFY_FEATURE_DIRECTORY", f"/workspace/{self.task.feature_dir}",
                       "--setenv", "SPECIFY_FEATURE_NO_PERSIST", "1", "--chdir", "/workspace"))
        write = [f"/workspace/{name}" for name in request["write_paths"]] + ["/output"]
        return [*self._namespace(*mounts), *self._program(write, ["/tmp"], codex, provider=True)]

    def _workspace_mounts(self, directory: Path, operation: dict, roots: list[str],
                          expected_outputs: list[str], manifest: list[dict] | None, deadline: float) -> list[str]:
        from wsx.config import path_covers
        from wsx.codex_supervisor import _read, _write

        workspace = directory / "workspace"
        description = {"roots": roots, "approved": manifest, "step_id": operation["step_id"]}
        saved = _read(directory / "workspace.json")
        if saved is None:
            workspace.mkdir()
            baseline = _manifest(self.worktree, roots, deadline)
            _copy_tree(self.worktree, workspace, deadline)
            if _manifest(workspace, roots, deadline) != baseline:
                raise IsolationUnavailable("Bản làm việc thay đổi trong lúc chuẩn bị workspace")
            markers = {}
            for name in roots:
                target = workspace / name
                if target.exists():
                    continue
                if name in expected_outputs and operation["step_id"] != "implement":
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.touch()
                    markers[name] = sha256(b"").hexdigest()
                else:
                    target.mkdir(parents=True, exist_ok=True)
        else:
            if any(saved[key] != value for key, value in description.items()):
                raise IsolationUnavailable("Phạm vi workspace không khớp biên nhận chuẩn bị")
            baseline, markers = saved["baseline"], saved["markers"]
        mounts = ["--ro-bind", str(workspace), "/workspace"]
        for name in sorted(roots, key=lambda path: (path.count("/"), path)):
            mounts.extend(("--bind", str(workspace / name), f"/workspace/{name}"))
        if manifest is not None:
            source = directory / "approved"
            contracts = f"{self.task.feature_dir}/contracts"
            hide_contracts = operation["step_id"] == "tasks"
            if hide_contracts:
                (workspace / contracts).mkdir(exist_ok=True, parents=True)
                mounts.extend(("--ro-bind", str(source / contracts), f"/workspace/{contracts}"))
            for item in manifest:
                name = item["path"]
                if sha256((source / name).read_bytes()).hexdigest() != item["sha256"]:
                    raise IsolationUnavailable("Bản đã duyệt thay đổi sau prepare")
                if hide_contracts and path_covers(contracts, name):
                    continue
                destination = workspace / name
                destination.parent.mkdir(parents=True, exist_ok=True)
                if not destination.exists():
                    destination.touch()
                    markers[name] = sha256(b"").hexdigest()
                mounts.extend(("--ro-bind", str(source / name), f"/workspace/{name}"))
            paths = {f"/workspace/{item['path']}": item["sha256"] for item in manifest}
            contract_root = f"/workspace/{contracts}" if hide_contracts else ""
            verify = """from hashlib import sha256
import json, os, sys
from pathlib import Path
expected, contracts = json.loads(sys.argv[1])
for path, digest in expected.items():
    assert sha256(Path(path).read_bytes()).hexdigest() == digest, path
    assert os.statvfs(path).f_flag & os.ST_RDONLY, path
if contracts:
    files = {str(path) for path in Path(contracts).rglob('*') if path.is_file()}
    assert files == {name for name in expected if name.startswith(contracts + '/')}
    assert os.statvfs(contracts).f_flag & os.ST_RDONLY
"""
            verification = _run([*self._namespace(*mounts), *self._program([], ["/tmp"],
                                 ["/usr/bin/python3", "-c", verify, json.dumps([paths, contract_root])])],
                                _seconds(deadline))
            if verification.returncode != 0:
                raise IsolationUnavailable("Không xác minh được đầu vào đã duyệt tại điểm gắn của phiên")
        _write(directory / "workspace.json", {**description, "baseline": baseline, "markers": markers})
        return mounts

    def publish(self, directory: Path, timeout: float) -> None:
        """Chép các thay đổi trong vùng được giao khi job đã dừng."""
        from wsx.codex_supervisor import _read
        from wsx.snapshots import read_scoped

        deadline = monotonic() + timeout
        saved = _read(directory / "workspace.json")
        workspace = directory / "workspace"
        staged = _manifest(workspace, saved["roots"], deadline)
        baseline = saved["baseline"]
        current = _manifest(self.worktree, saved["roots"], deadline)
        for name, digest in baseline.items():
            if name not in staged or current.get(name) not in (digest, staged[name]):
                raise IsolationUnavailable(f"Nguồn thay đổi ngoài phiên hoặc thiếu tệp: {name}")
        for name, digest in staged.items():
            if name not in baseline and current.get(name) not in (None, digest):
                raise IsolationUnavailable(f"Tệp mới xung đột với bản làm việc: {name}")
        for name, digest in staged.items():
            _seconds(deadline)
            if digest in (current.get(name), saved["markers"].get(name)):
                continue
            data = read_scoped(workspace, name)
            if sha256(data).hexdigest() != digest:
                raise IsolationUnavailable(f"Đầu ra thay đổi sau khi thu: {name}")
            target = self.worktree / name
            if target.resolve() != target:
                raise IsolationUnavailable(f"Đường dẫn đầu ra chuyển hướng: {name}")
            target.parent.mkdir(parents=True, exist_ok=True)
            # Giữ inode và quyền của tệp gốc. Không xóa hoặc thay thế qua đổi tên.
            flags = os.O_WRONLY | os.O_NOFOLLOW
            if name not in current:
                flags |= os.O_CREAT | os.O_EXCL
            descriptor = os.open(target, flags, (workspace / name).stat().st_mode & 0o755)
            with os.fdopen(descriptor, "wb") as stream:
                info = os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise IsolationUnavailable(f"Đầu ra có inode không thuộc phạm vi: {name}")
                stream.write(data)
                stream.truncate()
                stream.flush()
                os.fsync(stream.fileno())

    def worker(self, request: dict, timeout: float) -> dict:
        from wsx.config import config_digest
        from wsx.snapshots import read_scoped

        deadline = monotonic() + timeout
        checks = request["checks"]
        if (tuple(map(tuple, checks)) != self.task.checks or request["base_commit"] != self.task.base_commit
                or config_digest(request["manifest"]) != request["snapshot_sha256"]):
            raise IsolationUnavailable("Yêu cầu worker khác hồ sơ hoặc snapshot")
        with TemporaryDirectory(dir=self.state, prefix="worker-") as directory:
            root = Path(directory)
            tree = root / "tree"
            tree.mkdir()
            _materialize_base(self.worktree, tree, self.task.base_commit, deadline)
            for item in request["manifest"]:
                data = read_scoped(Path(request["snapshot_directory"]), item["path"])
                if sha256(data).hexdigest() != item["sha256"]:
                    raise IsolationUnavailable("Snapshot worker đã thay đổi")
                target = tree / item["path"]
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            output = root / "output"
            output.mkdir()
            exits, logs = [], []
            for check in checks:
                command = self._namespace("--ro-bind", str(tree), "/workspace", "--bind", str(output), "/output",
                                          "--setenv", "WSX_OUTPUT_DIR", "/output", "--chdir", "/workspace")
                result = _run([*command, *self._program(["/output"], ["/tmp"], list(check))], _seconds(deadline))
                exits.append(result.returncode)
                logs.append((result.stdout + b"\n" + result.stderr).decode("utf-8", errors="replace"))
            return {**request, "exit_codes": exits, "log": "\n".join(logs), "stopped": True}


def _seconds(deadline: float) -> float:
    seconds = deadline - monotonic()
    if seconds <= 0:
        raise TimeoutError("Hết thời hạn thiết lập hồ sơ Linux")
    return seconds


def _copy_tree(source: Path, destination: Path, deadline: float) -> None:
    for parent, dirs, files in source.walk(follow_symlinks=False):
        _seconds(deadline)
        dirs[:] = [name for name in dirs if name.casefold() != ".git"]
        target = destination / parent.relative_to(source)
        target.mkdir(exist_ok=True)
        for name in files:
            _seconds(deadline)
            if name.casefold() == ".git":
                continue
            path = parent / name
            if not stat.S_ISREG(path.lstat().st_mode):
                raise IsolationUnavailable(f"Worktree chứa tệp không thường: {path.relative_to(source)}")
            shutil.copy2(path, target / name, follow_symlinks=False)


def _manifest(tree: Path, roots: list[str], deadline: float) -> dict[str, str]:
    from wsx.snapshots import read_scoped

    result = {}
    for name in roots:
        _seconds(deadline)
        root = tree / name
        if root.is_symlink() or root.resolve() != root:
            raise IsolationUnavailable(f"Đường dẫn vùng ghi chuyển hướng: {name}")
        files = root.rglob("*") if root.is_dir() else (root,)
        for path in files:
            _seconds(deadline)
            if not path.is_symlink() and (path.is_dir() or not path.exists()):
                continue
            relative = path.relative_to(tree).as_posix()
            result[relative] = sha256(read_scoped(tree, relative)).hexdigest()
    return result


def _materialize_base(repo: Path, destination: Path, commit: str, deadline: float) -> None:
    from wsx.config import relative_path
    from wsx.gates.implementation import _git

    entries = _git(str(repo), _seconds(deadline), "ls-tree", "-r", "-z", commit)
    manifest = []
    for entry in entries.split(b"\0")[:-1]:
        metadata, raw_name = entry.split(b"\t", 1)
        mode, kind, digest = metadata.decode("ascii").split()
        name = relative_path(raw_name.decode("utf-8"), "base.path")
        if mode not in {"100644", "100755"} or kind != "blob":
            raise IsolationUnavailable(f"Kiểu tệp không hỗ trợ trong commit cơ sở: {name}")
        manifest.append((name, mode, digest))
    if not manifest:
        return
    arguments = ["git", "--no-replace-objects", "-c", "core.fsmonitor=false", "cat-file", "--batch"]
    try:
        data = subprocess.run(arguments, cwd=repo, check=True, timeout=_seconds(deadline),
                              capture_output=True, input=b"".join(digest + b"\n" for _, _, digest in manifest),
                              env={"PATH": os.defpath, "GIT_CONFIG_NOSYSTEM": "1",
                                   "GIT_CONFIG_GLOBAL": os.devnull}).stdout
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError("Hết thời hạn đọc nội dung commit cơ sở") from exc
    except subprocess.CalledProcessError as exc:
        raise IsolationUnavailable("Không đọc được nội dung commit cơ sở") from exc
    cursor = 0
    for name, mode, digest in manifest:
        _seconds(deadline)
        end = data.index(b"\n", cursor)
        actual, kind, size = data[cursor:end].split()
        cursor = end + 1
        stop = cursor + int(size)
        if (actual, kind) != (digest, b"blob") or data[stop:stop + 1] != b"\n":
            raise IsolationUnavailable(f"Nội dung không khớp Git tree: {name}")
        path = destination / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data[cursor:stop])
        path.chmod(0o755 if mode == "100755" else 0o644)
        cursor = stop + 1


if __name__ == "__main__":
    _bootstrap(sys.argv[1:])
