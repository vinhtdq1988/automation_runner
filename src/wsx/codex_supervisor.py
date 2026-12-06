"""Bộ giám sát Codex cục bộ với ý định và biên nhận bền vững theo thao tác."""

from contextlib import ExitStack
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
from time import monotonic, monotonic_ns, sleep
from typing import Protocol

from wsx.config import TaskConfig, canonical_json, config_digest, path_covers
from wsx.run_lock import run_control_lock, run_lock
from wsx.snapshots import read_scoped
from wsx.state import StateStore, StopRequested


IDENTITY = ("run_id", "step_id", "attempt_id", "operation_id")
ENVELOPE = ("schema_version", "method", "profile_id", "profile_version", "config_sha256")


class ExecutionProfile(Protocol):
    def probe(self, timeout: float) -> dict: ...
    def prepare(self, directory: Path, request: dict, timeout: float) -> dict: ...
    def command(self, directory: Path, request: dict, prepared: dict | None,
                codex: list[str], socket: Path, timeout: float) -> list[str]: ...
    def publish(self, directory: Path, timeout: float) -> None: ...


class Provider(Protocol):
    def __call__(self, method: str, request: dict, timeout: float) -> dict:
        """Trả bằng chứng từ nguồn thực thi giới hạn chi phí và theo dõi tác động."""


def provider_command(executable: Path) -> Provider:
    def call(method: str, request: dict, timeout: float) -> dict:
        try:
            result = subprocess.run([str(executable)], input=canonical_json({"schema_version": 1,
                                    "method": method, **request}).encode(), capture_output=True,
                                    check=True, timeout=timeout, cwd=executable.parent)
        except subprocess.TimeoutExpired as exc:
            raise TimeoutError("Nguồn chi phí phản hồi quá hạn") from exc
        except subprocess.CalledProcessError as exc:
            raise OSError("Nguồn chi phí chưa xác minh được kết quả") from exc
        response = json.loads(result.stdout)
        if not isinstance(response, dict) or response.get("schema_version") != 1 or response.get("method") != method:
            raise ValueError("Phản hồi nguồn chi phí sai giao thức")
        return response
    return call


def _write(path: Path, document: dict) -> None:
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        stream.write(canonical_json(document))
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
    descriptor = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _read(path: Path) -> dict | None:
    try:
        return json.loads(path.read_bytes())
    except FileNotFoundError:
        return None


def _process(pid: int) -> dict:
    fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    if fields[0] == "Z":
        raise ProcessLookupError(pid)
    return {"pid": pid, "ticks": int(fields[19]),
            "boot": Path("/proc/sys/kernel/random/boot_id").read_text().strip()}


def _alive(identity: dict) -> bool:
    try:
        return _process(identity["pid"]) == identity
    except (FileNotFoundError, ProcessLookupError):
        return False


def _remaining(deadline: float) -> float:
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise TimeoutError("Hết thời hạn phản hồi của bộ giám sát")
    return remaining


class CodexSupervisor:
    def __init__(self, store: StateStore, task: TaskConfig, run_id: str,
                 profile: ExecutionProfile, provider: Provider | None):
        self.store = store
        self.task = task
        self.run_id = run_id
        self.profile = profile
        self.provider = provider
        self.root = store.path.parent / "codex-jobs" / config_digest(run_id)
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)

    def _evidence(self, document: dict) -> str:
        return self.store.register_evidence(self.run_id, canonical_json(document).encode())

    def __call__(self, raw: bytes, timeout: float) -> bytes:
        deadline = monotonic() + timeout
        request = json.loads(raw)
        envelope = {key: request[key] for key in ENVELOPE}
        method = envelope["method"]
        if (envelope != {"schema_version": 1, "method": method,
                         "profile_id": self.task.execution_profile,
                         "profile_version": self.task.profile_version,
                         "config_sha256": self.task.digest}
                or request.get("run_id", self.run_id) != self.run_id):
            raise ValueError("Yêu cầu không khớp bộ giám sát của lượt")
        if method == "capabilities":
            result = self._capabilities(deadline)
        elif method == "reconcile":
            receipts = []
            for event in self.store.history(self.run_id, kind="session_intent"):
                identity = {key: event["details"][key] for key in IDENTITY}
                operation = self.store.read_operation(identity["operation_id"])
                directory = self.root / config_digest(identity)
                if not operation["is_open"] or not directory.is_dir():
                    continue
                with run_lock(self.root, directory.name):
                    receipt = self._observe(directory, identity, operation, deadline)
                receipts.append({**envelope, "method": "observe", **identity, **receipt})
            result = {"run_id": self.run_id, "state": "verified", "receipts": receipts,
                      "evidence_ids": [self._evidence({"source": str(self.root), "run_id": self.run_id})]}
        else:
            identity = {key: request[key] for key in IDENTITY}
            operation = self.store.read_operation(identity["operation_id"])
            if operation["kind"] != "session" or any(operation[key] != value for key, value in identity.items()):
                raise ValueError("Thao tác phiên không khớp ý định runner")
            key = config_digest(identity)
            with run_lock(self.root, key):
                directory = self.root / key
                directory.mkdir(mode=0o700, exist_ok=True)
                result = {**identity, **self._operation(directory, method, request, operation, deadline)}
        return canonical_json({**envelope, **result}).encode()

    def _capabilities(self, deadline: float) -> dict:
        proof = self.profile.probe(_remaining(deadline))
        cost = {"mode": "unverified"}
        if self.provider is not None:
            report = self.provider("capabilities", {"run_id": self.run_id,
                                   "currency": self.task.limits.currency}, _remaining(deadline))
            if (report.get("mode") == "metered" and report.get("controls_in_flight") is True
                    and report.get("currency") == self.task.limits.currency and report.get("source")
                    and report.get("evidence")):
                cost = {"mode": "metered", "controls_in_flight": True, "currency": report["currency"],
                        "source": report["source"], "evidence_ids": [self._evidence(report)]}
        return {"isolated_permissions": bool(proof), "tracks_operations": True,
                "permission_policy_id": self.task.permission_policy_id, "clock_source": "linux-monotonic",
                "cost": cost, "evidence_ids": [self._evidence(proof)]}

    def _operation(self, directory: Path, method: str, request: dict, intent: dict, deadline: float) -> dict:
        if method == "prepare":
            if intent["request"]["approved"] != request["inputs"]:
                raise ValueError("Đầu vào chuẩn bị không khớp ý định")
            receipt = {**self.profile.prepare(directory, request, _remaining(deadline)),
                       "state": "prepared", "inputs_sha256": request["inputs_sha256"],
                       "manifest": request["inputs"]["manifest"], "workspace_id": directory.name}
            receipt["receipt_id"] = config_digest(receipt)
            receipt["evidence_ids"] = [self._evidence(receipt)]
            _write(directory / "prepared.json", receipt)
            return receipt
        if method == "start":
            self._start(directory, request, intent, deadline)
            if receipt := _read(directory / "start.json"):
                return receipt
        elif method == "stop":
            journal = _read(directory / "job.json")
            if journal is None or request["expected_job_id"] != directory.name:
                raise ValueError("Mã job cần dừng không khớp")
            _write(directory / "stop.json", {"requested_at_ns": monotonic_ns()})
            while _read(directory / "ended.json") is None:
                if not self._running(directory):
                    break
                sleep(min(0.05, _remaining(deadline)))
        elif method != "observe":
            raise ValueError("Thao tác bộ giám sát không được hỗ trợ")
        receipt = self._observe(directory, request, intent, deadline)
        if method == "start" and receipt["state"] != "unverified":
            _write(directory / "start.json", receipt)
        return receipt

    @staticmethod
    def _running(directory: Path) -> bool:
        monitor = _read(directory / "monitor.json")
        return monitor is not None and _alive(monitor)

    def _start(self, directory: Path, request: dict, intent: dict, deadline: float) -> None:
        arguments = request["request"]
        job_deadline_ns = monotonic_ns() + arguments["remaining_active_ns"]
        request_hash = config_digest({"request": arguments, "prepared": request["prepared"]})
        previous = _read(directory / "job.json")
        if previous and not (directory / "unopened.json").is_file():
            if previous["request_sha256"] != request_hash:
                raise ValueError("Mã thao tác đã gắn với lời gọi mở phiên khác")
            return
        if self.provider is None or self._capabilities(deadline)["cost"]["mode"] != "metered":
            raise ValueError("Thiếu nguồn giới hạn chi phí được xác minh")
        stored = _read(directory / "prepared.json")
        prepared = request["prepared"]
        if arguments["approved_inputs"] is not None:
            fields = ("receipt_id", "inputs_sha256", "workspace_id", "manifest", "evidence_ids")
            if not stored or not prepared or any(stored[key] != prepared[key] for key in fields):
                raise ValueError("Biên nhận chuẩn bị không khớp vùng của thao tác")
        elif prepared is not None:
            raise ValueError("Bước không dùng đầu vào đã duyệt")
        identity = arguments["operation"]
        if (identity != {key: request[key] for key in IDENTITY}
                or arguments["worktree"] != self.task.worktree
                or arguments["write_paths"] != intent["request"]["write_paths"]
                or arguments["invocation"] != [f"$speckit-{identity['step_id']}"]):
            raise ValueError("Phạm vi phiên không khớp ý định đã lưu")
        prompt = "\n".join([*arguments["invocation"], self.task.description,
                            f"Dùng thư mục feature đã cấp tại {self.task.feature_dir}. "
                            "Chỉ tạo hoặc sửa tại chỗ các tệp thuộc phạm vi bước này.",
                            "Đầu ra yêu cầu: " + ", ".join(intent["request"]["expected_outputs"]),
                            *arguments["diagnostics"]])
        admission = self.provider("admit", {**identity, "job_id": directory.name,
                                  "currency": arguments["currency"],
                                  "max_microunits": arguments["remaining_cost_microunits"]}, _remaining(deadline))
        if (admission.get("admitted") is not True or admission.get("job_id") != directory.name
                or admission.get("operation_id") != identity["operation_id"] or not admission.get("evidence")):
            raise ValueError("Chưa có biên nhận giới hạn chi phí cho job")
        codex = ["/wsx-codex", "exec", "--json", "--ephemeral", "--ignore-user-config", "--ignore-rules",
                 "--sandbox", "danger-full-access", "-c", 'approval_policy="never"',
                 "--skip-git-repo-check", "--cd", "/workspace", "-"]
        command = self.profile.command(directory, arguments, stored if prepared else None, codex,
                                       Path(admission["socket"]), _remaining(deadline))
        (directory / "unopened.json").unlink(missing_ok=True)
        (directory / "start.json").unlink(missing_ok=True)
        # Sau khi ghi ý định này, thiếu biên nhận mở phiên được coi là chưa xác minh.
        _write(directory / "job.json", {"request_sha256": request_hash, "prepared": prepared,
                                       "command": command, "prompt": prompt, "run_id": self.run_id,
                                       "deadline_ns": job_deadline_ns})
        monitor = subprocess.Popen([sys.executable, "-I", "-m", "wsx.codex_supervisor", str(directory)],
                                   cwd=self.root, start_new_session=True, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        while _read(directory / "started.json") is None and monitor.poll() is None:
            sleep(min(0.03, _remaining(deadline)))

    def _observe(self, directory: Path, request: dict, intent: dict, deadline: float) -> dict:
        identity = {key: request[key] for key in IDENTITY}
        counter = (_read(directory / "sequence.json") or {"value": 0})["value"] + 1
        _write(directory / "sequence.json", {"value": counter})
        receipt = {"sequence": counter, "receipt_id": f"{directory.name}:{counter}"}
        journal = _read(directory / "job.json")
        if journal is None or (directory / "unopened.json").is_file():
            proof = self._evidence({**identity, "journal_absent": journal is None,
                                    "unopened": _read(directory / "unopened.json")})
            return {**receipt, "state": "not_started", "evidence_ids": [proof]}
        started = _read(directory / "started.json")
        ended = _read(directory / "ended.json")
        progress = _read(directory / "progress.json") or {"count": 0, "session_id": None}
        job = {"job_id": directory.name, "session_id": progress["session_id"]}
        uncertain = {**receipt, **job, "state": "unverified"}
        if (not started or (not ended and not self._running(directory)) or self.provider is None
                or (ended and not ended["namespace_reaped"])):
            return uncertain
        report = self.provider("observe", {**identity, "job_id": directory.name,
                               "local_ended": bool(ended)}, _remaining(deadline))
        cost_fields = ("receipt_id", "operation_id", "attempt_id", "source", "currency", "sequence",
                       "total_microunits", "final")
        if (report.get("operation_id") != identity["operation_id"]
                or report.get("attempt_id") != identity["attempt_id"] or report.get("job_id") != directory.name
                or report.get("final") is not bool(ended) or not report.get("evidence")
                or (ended and report.get("pending_effects") is not False)):
            return uncertain
        proof = self._evidence({**identity, **job, "started": started, "ended": ended, "progress": progress})
        provider_proof = self._evidence(report)
        receipt.update(job, progress_sequence=progress["count"], evidence_ids=[proof],
                       cost_receipt={**{key: report[key] for key in cost_fields}, "evidence_ids": [provider_proof]},
                       state="running")
        if prepared := journal["prepared"]:
            receipt.update(workspace_id=prepared["workspace_id"], prepare_receipt_id=prepared["receipt_id"],
                           inputs_sha256=prepared["inputs_sha256"])
        if ended:
            receipt["state"] = "stopped_safe" if ended["stopped"] else "finished"
            if ended["stopped"]:
                receipt.update(process_evidence_id=proof, pending_effects_evidence_id=provider_proof,
                               pending_effects=False)
            try:
                for filename in ("events.jsonl", "stderr.log"):
                    log = directory / filename
                    with log.open("rb") as stream:
                        digest = file_digest(stream, "sha256").hexdigest()
                    receipt["evidence_ids"].append(self.store.register_evidence_file(self.run_id, log, digest))
                receipt["evidence_ids"] = list(dict.fromkeys(receipt["evidence_ids"]))
                if progress["session_id"] is None and not ended["stopped"]:
                    raise ValueError("Codex kết thúc trước khi xác minh được mã phiên")
                self.profile.publish(directory, _remaining(deadline))
                receipt["output_evidence_id"] = self._output(identity, job, intent["request"], deadline)
            except (OSError, ValueError) as exc:
                if isinstance(exc, TimeoutError):
                    raise
                receipt["output_evidence_id"] = self._evidence({**identity, **job, "status": "unverified",
                                                               "missing": str(exc), "manifest": []})
        return receipt

    def _output(self, identity: dict, job: dict, intent: dict, deadline: float) -> str:
        worktree = Path(self.task.worktree)
        paths = set(intent["expected_outputs"])
        if identity["step_id"] == "implement":
            from wsx.gates.implementation import _git

            def git_paths(*arguments: str) -> list[str]:
                return _git(self.task.worktree, _remaining(deadline), *arguments).decode().split("\0")[:-1]

            paths = set(git_paths("diff", "--name-only", "-z", self.task.base_commit, "--"))
            paths.update(git_paths("ls-files", "--others", "--exclude-standard", "-z", "--"))
            context = intent["context_files"]
            paths = {name for name in paths if name not in context or
                     sha256(read_scoped(worktree, name)).hexdigest() != context[name]}
        manifest = []
        try:
            for name in sorted(paths):
                _remaining(deadline)
                if not any(path_covers(root, name) for root in intent["write_paths"]):
                    raise ValueError(f"Đầu ra vượt vùng ghi: {name}")
                if (worktree / name).exists() or (worktree / name).is_symlink():
                    manifest.append({"path": name, "sha256": sha256(read_scoped(worktree, name)).hexdigest()})
            state = "collected" if manifest else "missing"
        except (ValueError, OSError) as exc:
            if isinstance(exc, TimeoutError):
                raise
            state = "unverified"
        return self._evidence({**identity, **job, "status": state, "manifest": manifest})


def _monitor(directory: Path) -> None:
    """Tiến trình riêng giữ vòng đời job sau khi tiến trình CLI biến mất."""
    _write(directory / "monitor.json", _process(os.getpid()))
    journal = _read(directory / "job.json")
    prompt = directory / "prompt.txt"
    prompt.write_text(journal["prompt"], encoding="utf-8")
    with ExitStack() as resources:
        executable, *args = journal["command"]
        state_dir = directory.parents[2]
        run_id = journal["run_id"]
        with run_control_lock(state_dir, run_id, timeout=max(0, (journal["deadline_ns"] - monotonic_ns()) / 1e9)):
            try:
                StateStore(state_dir, read_only=True).require_running(run_id)
            except StopRequested:
                _write(directory / "unopened.json", {"run_id": run_id, "reason": "stop_requested"})
                return
            if monotonic_ns() >= journal["deadline_ns"] or (directory / "stop.json").exists():
                _write(directory / "unopened.json", {"run_id": run_id, "reason": "cancelled_before_spawn"})
                return
            log = resources.enter_context((directory / "events.jsonl").open("xb"))
            errors = resources.enter_context((directory / "stderr.log").open("xb"))
            namespace = resources.enter_context((directory / "namespace.json").open("x+b"))
            command = [executable, "--info-fd", str(namespace.fileno()), *args]
            with prompt.open("rb") as stdin:
                child = subprocess.Popen(command, stdin=stdin, stdout=log, stderr=errors,
                                         cwd=directory, start_new_session=True, pass_fds=(namespace.fileno(),))
            start_ns = monotonic_ns()
            _write(directory / "spawned.json", {"pid": child.pid, "start_ns": start_ns})
        while not namespace_path(directory, child.pid, live=True) and child.poll() is None:
            if monotonic_ns() >= journal["deadline_ns"] or (directory / "stop.json").exists():
                child.kill()
                child.wait()
                return
            sleep(0.02)
        namespace_pid = namespace_path(directory, child.pid, live=False) or namespace_path(directory, child.pid, live=True)
        if namespace_pid is None:
            return
        namespace_fd = None
        if namespace_path(directory, child.pid, live=True) == namespace_pid:
            try:
                descriptor = os.pidfd_open(namespace_pid)
                resources.callback(os.close, descriptor)
                if namespace_path(directory, child.pid, live=True) == namespace_pid:
                    namespace_fd = descriptor
            except ProcessLookupError:
                pass
        _write(directory / "started.json", {"pid": child.pid, "namespace_pid": namespace_pid, "start_ns": start_ns})
        stopped = False
        namespace_reaped = False
        count, session_id = 0, None
        with (directory / "events.jsonl").open("rb") as events:
            while True:
                position = events.tell()
                for _ in range(256):
                    line = events.readline(1024 * 1024)
                    if not line.endswith(b"\n"):
                        events.seek(position)
                        break
                    position = events.tell()
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(event, dict) and isinstance(event.get("type"), str):
                        count += 1
                        if event["type"] == "thread.started" and isinstance(event.get("thread_id"), str):
                            session_id = session_id or event["thread_id"]
                progress = {"count": count, "session_id": session_id}
                if progress != _read(directory / "progress.json"):
                    os.fsync(log.fileno())
                    _write(directory / "progress.json", progress)
                if child.poll() is not None and not line.endswith(b"\n"):
                    namespace_reaped = (bool(select.select([namespace_fd], [], [], 2)[0])
                                        if namespace_fd is not None else
                                        bool(namespace_path(directory, child.pid, live=False)))
                    break
                if child.poll() is None and (monotonic_ns() >= journal["deadline_ns"]
                                             or (directory / "stop.json").exists()):
                    stopped = True
                    if namespace_fd is None:
                        child.kill()
                    else:
                        try:
                            signal.pidfd_send_signal(namespace_fd, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                    child.wait(timeout=5)
                sleep(0.05)
        os.fsync(log.fileno())
        os.fsync(errors.fileno())
        _write(directory / "ended.json", {"pid": child.pid, "exit_code": child.returncode,
                                        "end_ns": monotonic_ns(), "stopped": stopped,
                                        "namespace_reaped": namespace_reaped})


def namespace_path(directory: Path, launcher_pid: int, *, live: bool) -> int | None:
    try:
        pid = _read(directory / "namespace.json")["child-pid"]
        if not live:
            return pid if not Path(f"/proc/{pid}/stat").exists() else None
        fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        return pid if int(fields[1]) == launcher_pid else None
    except (KeyError, TypeError, ValueError, FileNotFoundError):
        return None


if __name__ == "__main__":
    _monitor(Path(sys.argv[1]))
