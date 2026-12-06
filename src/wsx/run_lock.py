"""Khóa hệ điều hành theo lượt, độc lập với giao dịch SQLite."""

from collections.abc import Iterator
from contextlib import contextmanager
import errno
from hashlib import sha256
import os
from pathlib import Path
import sys
from time import monotonic, sleep

from wsx.config import git_common_dir, required_text

if sys.platform == "win32":
    import msvcrt
elif sys.platform == "linux":
    import fcntl


class RunBusy(RuntimeError):
    """Tiến trình khác đang giữ quyền điều phối lượt."""


class DispatcherLease:
    def __init__(self, directory: Path):
        self._directory = directory
        self._active = True

    def require_dispatcher(self, directory: Path) -> None:
        if not self._active or self._directory != Path(directory).resolve():
            raise RunBusy("Cần giữ khóa điều phối của kho trạng thái")


@contextmanager
def run_lock(state_directory: Path, run_id: str) -> Iterator[None]:
    """Giữ khóa xuyên suốt đối chiếu và tác động ngoài SQLite.

    Tệp khóa được giữ lại để mọi tiến trình luôn khóa cùng một tệp.
    """
    run_id = required_text(run_id, "run_id")
    with _file_lock(Path(state_directory).resolve() / "locks", run_id, run_id):
        yield


@contextmanager
def run_control_lock(state_directory: Path, run_id: str, *, timeout: float = 0) -> Iterator[None]:
    """Tuần tự hóa yêu cầu dừng với thao tác bắt đầu công việc."""
    run_id = required_text(run_id, "run_id")
    directory = Path(state_directory).resolve() / "locks" / "control"
    with _file_lock(directory, run_id, run_id, timeout=timeout):
        yield


@contextmanager
def dispatcher_lock(state_directory: Path) -> Iterator[DispatcherLease]:
    directory = Path(state_directory).resolve()
    with _file_lock(directory / "locks" / "dispatcher", "dispatcher", str(directory)):
        lease = DispatcherLease(directory)
        try:
            yield lease
        finally:
            lease._active = False


@contextmanager
def worktree_lock(worktree: Path) -> Iterator[None]:
    path = Path(worktree).resolve(strict=True)
    common_dir = git_common_dir(path)
    with _file_lock(common_dir / "wsx-locks", os.path.normcase(str(path)), str(path)):
        yield


@contextmanager
def _file_lock(directory: Path, identity: str, label: str, *, timeout: float = 0) -> Iterator[None]:
    if sys.platform not in {"win32", "linux"}:
        raise OSError(f"Nền tảng chưa hỗ trợ khóa lượt: {sys.platform}")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock_path = directory / f"{sha256(identity.encode('utf-8')).hexdigest()}.lock"
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o600)
    deadline = monotonic() + timeout
    try:
        while True:
            try:
                if sys.platform == "win32":
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                else:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as exc:
                if exc.errno not in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
                    raise
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise RunBusy(label) from exc
                sleep(min(0.01, remaining))
        yield
    finally:
        os.close(fd)
