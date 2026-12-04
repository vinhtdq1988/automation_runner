"""Đối chiếu bản thay đổi và kết quả của worker kiểm tra tin cậy."""

from collections.abc import Callable
from dataclasses import asdict
from hashlib import sha256
import os
from pathlib import Path
import subprocess
from time import monotonic

from wsx.config import path_covers, relative_path
from wsx.gates.execution import GateInput, GateResult
from wsx.snapshots import SnapshotError, read_scoped


Worker = Callable[[dict, float], dict]


def _git(worktree: str, timeout: float, *args: str) -> bytes:
    environment = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    environment.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    try:
        result = subprocess.run(
            ["git", "--no-optional-locks", "--no-replace-objects", "-c", "core.fsmonitor=false",
             "-C", worktree, *args],
            capture_output=True, check=True, timeout=timeout, env=environment,
        )
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError from exc
    except subprocess.CalledProcessError as exc:
        raise SnapshotError("Không đối chiếu được thay đổi với commit cơ sở") from exc
    return result.stdout


def implementation(worker: Worker):
    def evaluate(inputs: GateInput, timeout: float) -> GateResult:
        deadline = monotonic() + timeout
        task = inputs.task
        snapshot = inputs.snapshot
        worktree = task["worktree"]
        _git_args = ("diff", "--no-ext-diff", "--no-textconv", "--no-renames",
                     "--raw", "-z", task["base_commit"], "--")
        raw = _git(worktree, timeout, *_git_args).decode("utf-8").split("\0")[:-1]
        tracked = {}
        for metadata, path in zip(raw[::2], raw[1::2], strict=True):
            old_mode, new_mode, _, _, state = metadata.split()
            tracked[path] = (old_mode.removeprefix(":"), new_mode, state)
        untracked = _git(worktree, max(0, deadline - monotonic()), "ls-files", "--others",
                         "--exclude-standard", "-z", "--").decode("utf-8").split("\0")[:-1]
        changed = set(tracked) | set(untracked)
        try:
            for path in changed:
                relative_path(path, "change.path")
        except ValueError as exc:
            return GateResult("fail", (str(exc),))
        if any(state.startswith("D") for _, _, state in tracked.values()):
            return GateResult("fail", ("Bản thay đổi xóa tệp được bảo vệ",))
        for path, digest in (inputs.context_files or {}).items():
            if sha256(read_scoped(Path(worktree), path)).hexdigest() != digest:
                if not any(path_covers(scope, path) for scope in snapshot.scope):
                    return GateResult("fail", (f"Phiên sửa đầu vào ngoài vùng ghi: {path}",))
            else:
                changed.discard(path)
        if any(not any(path_covers(scope, path) for scope in snapshot.scope) for path in changed):
            return GateResult("fail", ("Bản thay đổi có đường dẫn ngoài phạm vi",))
        if any(mode not in {"100644", "100755"} or old not in {mode, "000000"}
               for path, (old, mode, _) in tracked.items() if path in changed):
            return GateResult("fail", ("Bản thay đổi có kiểu tệp hoặc thay đổi quyền không được hỗ trợ",))
        if not changed or changed != {item.path for item in snapshot.manifest}:
            return GateResult("fail", ("Manifest không khớp toàn bộ bản thay đổi",))
        for path in changed:
            if read_scoped(Path(worktree), path) != snapshot.read(path):
                return GateResult("unverified", (f"Bản thay đổi đã đổi sau khi thu snapshot: {path}",))
        checks = task["checks"]
        if not checks:
            return GateResult("unverified", ("Hồ sơ thiếu bộ kiểm tra triển khai",))
        request = {
            "run_id": inputs.operation.run_id, "operation_id": inputs.operation.operation_id,
            "step_id": inputs.operation.step_id, "gate_id": inputs.gate_id, "gate_version": inputs.gate_version,
            "attempt_id": inputs.operation.attempt_id, "gate_execution_id": inputs.gate_execution_id,
            "snapshot_sha256": snapshot.sha256, "base_commit": task["base_commit"], "checks": checks,
        }
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise TimeoutError
        output = worker({**request, "snapshot_directory": str(snapshot.directory),
                         "manifest": [asdict(item) for item in snapshot.manifest]}, remaining)
        if (not isinstance(output, dict) or any(output.get(key) != value for key, value in request.items())
                or output.get("stopped") is not True):
            return GateResult("unverified", ("Biên nhận worker sai định danh, snapshot hoặc trạng thái",),
                              stopped=False)
        exits = output.get("exit_codes")
        log = output.get("log")
        if (not isinstance(exits, list) or len(exits) != len(checks)
                or any(type(code) is not int for code in exits) or not isinstance(log, str)):
            return GateResult("unverified", ("Worker chưa cung cấp đủ kết quả kiểm tra",))
        details = tuple(f"Kiểm tra {index}: mã thoát {code}" for index, code in enumerate(exits, 1))
        return GateResult("fail" if any(exits) else "pass", details, log.encode("utf-8"))
    return evaluate
