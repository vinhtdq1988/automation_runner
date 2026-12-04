"""Giao thức JSON v1 với bộ giám sát đã đăng ký trong hồ sơ tin cậy."""

from collections.abc import Mapping
from dataclasses import asdict, dataclass
import json
import math
import re
from time import monotonic_ns
from typing import Literal, Protocol

from wsx.adapters.base import PermissionPolicy
from wsx.config import (
    ConfigError, TaskConfig, canonical_json, config_digest, integer, path_covers, relative_path,
    required_text,
)


JobState = Literal["not_started", "running", "finished", "stopped_safe", "unverified"]
_JOB_STATES = {"not_started", "running", "finished", "stopped_safe", "unverified"}


class SupervisorUnverified(RuntimeError):
    """Lời gọi hoặc biên nhận chưa đủ căn cứ để xác nhận tác động."""


class JsonTransport(Protocol):
    def __call__(self, request: bytes, timeout_seconds: float) -> bytes:
        """Gửi một yêu cầu JSON UTF-8 và trả lời trong thời hạn hoặc báo TimeoutError."""


@dataclass(frozen=True, slots=True)
class Operation:
    run_id: str
    step_id: str
    attempt_id: str
    operation_id: str

    def __post_init__(self) -> None:
        for field, value in asdict(self).items():
            required_text(value, field)


@dataclass(frozen=True, slots=True)
class ApprovedFile:
    path: str
    sha256: str

    def __post_init__(self) -> None:
        relative_path(self.path, "manifest.path")
        _digest(self.sha256, "manifest.sha256")


@dataclass(frozen=True, slots=True)
class ApprovedVersion:
    decision_id: str
    snapshot_sha256: str

    def __post_init__(self) -> None:
        required_text(self.decision_id, "decision_id")
        _digest(self.snapshot_sha256, "snapshot_sha256")


@dataclass(frozen=True, slots=True)
class ApprovedInputs:
    versions: tuple[ApprovedVersion, ...]
    manifest: tuple[ApprovedFile, ...]

    def __post_init__(self) -> None:
        decisions = {item.decision_id for item in self.versions}
        paths = [item.path for item in self.manifest]
        if (not decisions or len(decisions) != len(self.versions) or not paths
                or sorted(set(paths)) != paths):
            raise ValueError("Đầu vào đã duyệt phải có quyết định duy nhất và manifest đã sắp xếp")

    @property
    def digest(self) -> str:
        return config_digest(asdict(self))


@dataclass(frozen=True, slots=True)
class PrepareReceipt:
    operation: Operation
    receipt_id: str
    inputs_sha256: str
    workspace_id: str
    manifest: tuple[ApprovedFile, ...]
    evidence_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class StartRequest:
    operation: Operation
    invocation: tuple[str, ...]
    worktree: str
    write_paths: tuple[str, ...]
    output_path: str
    permission: PermissionPolicy
    remaining_active_ns: int
    remaining_cost_microunits: int
    currency: str
    approved_inputs: ApprovedInputs | None = None
    diagnostics: tuple[str, ...] = ()
    role: Literal["agent"] = "agent"

    def __post_init__(self) -> None:
        if self.role != "agent" or not self.invocation or not self.write_paths:
            raise ValueError("Lời gọi phiên phải giao đúng một bước agent với lệnh và vùng ghi")
        for item in self.invocation:
            required_text(item, "invocation")
        for item in self.write_paths:
            relative_path(item, "write_paths")
        for field in ("worktree", "output_path", "currency"):
            required_text(getattr(self, field), field)
        integer(self.remaining_active_ns, "remaining_active_ns", 1)
        integer(self.remaining_cost_microunits, "remaining_cost_microunits", 1)
        if any(flag is not False for flag in (self.permission.allow_merge, self.permission.allow_deploy,
                                             self.permission.allow_delete, self.permission.allow_elevation)):
            raise ValueError("Chính sách phiên cho phép thao tác ngoài phạm vi")


def _digest(value: object, field: str) -> str:
    value = required_text(value, field)
    if not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError(f"{field} phải là SHA-256 dạng hex")
    return value


def _evidence_ids(value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise ValueError("Thiếu tham chiếu bằng chứng")
    result = tuple(required_text(ref, "evidence_id") for ref in value)
    if len(result) != len(set(result)):
        raise ValueError("Tham chiếu bằng chứng bị lặp")
    return result


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Khóa biên nhận bị lặp: {key}")
        result[key] = value
    return result


@dataclass(frozen=True, slots=True)
class Supervisor:
    task: TaskConfig
    transport: JsonTransport

    @classmethod
    def from_profile(cls, task: TaskConfig, registered: Mapping[str, JsonTransport]) -> "Supervisor":
        transport = registered.get(task.supervisor_id)
        if transport is None:
            raise ConfigError(f"Bộ giám sát chưa đăng ký: {task.supervisor_id}")
        return cls(task, transport)

    def _call(self, method: str, timeout: float, identity: dict, **payload: object) -> dict:
        if type(timeout) not in (float, int) or not math.isfinite(timeout) or timeout <= 0:
            raise SupervisorUnverified(f"{method}: không còn thời hạn phản hồi hợp lệ")
        request = {
            "schema_version": 1, "method": method, "profile_id": self.task.execution_profile,
            "profile_version": self.task.profile_version, "config_sha256": self.task.digest,
            **identity, **payload,
        }
        request_bytes = canonical_json(request).encode("utf-8")
        deadline = monotonic_ns() + int(timeout * 1_000_000_000)
        try:
            raw = self.transport(request_bytes, timeout)
            if monotonic_ns() >= deadline:
                raise TimeoutError("Phản hồi sau thời hạn")
            response = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
            canonical_json(response)  # Từ chối NaN và Infinity.
        except (OSError, ValueError, AttributeError, TypeError) as exc:
            raise SupervisorUnverified(f"{method}: không nhận được phản hồi JSON đúng hạn") from exc
        required = {key: request[key] for key in (
            "schema_version", "method", "profile_id", "profile_version", "config_sha256", *identity,
        )}
        if (not isinstance(response, dict) or type(response.get("schema_version")) is not int
                or any(response.get(key) != value for key, value in required.items())):
            raise SupervisorUnverified(f"{method}: định danh biên nhận không khớp yêu cầu")
        return response

    def capabilities(self, timeout: float) -> dict:
        response = self._call("capabilities", timeout, {})
        try:
            required_text(response.get("clock_source"), "clock_source")
            _evidence_ids(response.get("evidence_ids"))
            if (response.get("tracks_operations") is not True
                    or response.get("isolated_permissions") is not True
                    or response.get("permission_policy_id") != self.task.permission_policy_id):
                raise ValueError("Chưa xác minh quyền hoặc theo dõi thao tác")
            cost = response.get("cost")
            if not isinstance(cost, dict) or cost.get("mode") not in ("metered", "bounded", "unverified"):
                raise ValueError("Thiếu trạng thái năng lực chi phí")
            if cost["mode"] != "unverified":
                required_text(cost.get("source"), "cost.source")
                if cost.get("currency") != self.task.limits.currency:
                    raise ValueError("Loại tiền không khớp")
                _evidence_ids(cost.get("evidence_ids"))
        except ValueError as exc:
            raise SupervisorUnverified("capabilities: năng lực chưa xác minh") from exc
        return response

    def prepare(self, operation: Operation, inputs: ApprovedInputs, timeout: float) -> PrepareReceipt:
        response = self._call("prepare", timeout, asdict(operation), inputs=asdict(inputs),
                              inputs_sha256=inputs.digest)
        try:
            if (response.get("state") != "prepared" or response.get("inputs_sha256") != inputs.digest
                    or response.get("manifest") != [asdict(item) for item in inputs.manifest]
                    or response.get("read_only") is not True
                    or response.get("other_versions_hidden") is not True
                    or response.get("separate_write_area") is not True):
                raise ValueError("Vùng đã chuẩn bị không khớp bản duyệt")
            return PrepareReceipt(
                operation, required_text(response.get("receipt_id"), "receipt_id"), inputs.digest,
                required_text(response.get("workspace_id"), "workspace_id"), inputs.manifest,
                _evidence_ids(response.get("evidence_ids")),
            )
        except ValueError as exc:
            raise SupervisorUnverified("prepare: chưa xác minh được vùng chỉ đọc") from exc

    def start(self, request: StartRequest, timeout: float, *,
              prepared: PrepareReceipt | None = None) -> dict:
        inputs = request.approved_inputs
        if inputs is None:
            if prepared is not None:
                raise SupervisorUnverified("start: biên nhận chuẩn bị không có đầu vào tương ứng")
        elif (prepared is None or prepared.operation != request.operation
              or prepared.inputs_sha256 != inputs.digest or prepared.manifest != inputs.manifest
              or not prepared.receipt_id or not prepared.workspace_id or not prepared.evidence_ids):
            raise SupervisorUnverified("start: thiếu biên nhận chuẩn bị đúng mã thao tác và manifest")
        if (request.worktree != self.task.worktree
                or request.permission.policy_id != self.task.permission_policy_id
                or request.currency != self.task.limits.currency
                or any(not any(path_covers(root, path) for root in self.task.write_paths(request.operation.step_id))
                       for path in request.write_paths)):
            raise SupervisorUnverified("start: yêu cầu mở phiên vượt phạm vi cấu hình")
        response = self._call(
            "start", min(timeout, request.remaining_active_ns / 1_000_000_000),
            asdict(request.operation), request=asdict(request),
            prepared=asdict(prepared) if prepared else None,
        )
        if prepared is not None and response.get("state") in ("running", "finished", "stopped_safe"):
            if (response.get("workspace_id") != prepared.workspace_id
                    or response.get("prepare_receipt_id") != prepared.receipt_id
                    or response.get("inputs_sha256") != prepared.inputs_sha256):
                raise SupervisorUnverified("start: biên nhận mở phiên không khớp vùng đã chuẩn bị")
        return self._job_receipt("start", response)

    def observe(self, operation: Operation, timeout: float) -> dict:
        return self._job_receipt("observe", self._call("observe", timeout, asdict(operation)))

    def stop(self, operation: Operation, job_id: str, timeout: float) -> dict:
        return self._job_receipt(
            "stop", self._call("stop", timeout, asdict(operation),
                               expected_job_id=required_text(job_id, "job_id")),
            expected_job_id=job_id,
        )

    def reconcile(self, run_id: str, timeout: float) -> dict:
        response = self._call("reconcile", timeout, {"run_id": required_text(run_id, "run_id")})
        try:
            if response.get("state") not in ("verified", "unverified"):
                raise ValueError("Thiếu kết quả đối chiếu")
            seen: set[str] = set()
            receipts = response.get("receipts")
            if not isinstance(receipts, list):
                raise ValueError("Thiếu danh sách biên nhận đối chiếu")
            for receipt in receipts:
                if not isinstance(receipt, dict) or receipt.get("run_id") != run_id:
                    raise ValueError("Biên nhận đối chiếu sai lượt")
                key = required_text(receipt.get("receipt_id"), "receipt_id")
                if key in seen:
                    raise ValueError("Biên nhận đối chiếu bị lặp")
                seen.add(key)
            if response["state"] == "verified":
                _evidence_ids(response.get("evidence_ids"))
        except ValueError as exc:
            raise SupervisorUnverified("reconcile: biên nhận chưa xác minh") from exc
        return response

    @staticmethod
    def _job_receipt(method: str, response: dict, *, expected_job_id: str | None = None) -> dict:
        try:
            state = response.get("state")
            if not isinstance(state, str) or state not in _JOB_STATES:
                raise ValueError("Trạng thái phiên không hợp lệ")
            required_text(response.get("receipt_id"), "receipt_id")
            integer(response.get("sequence"), "sequence")
            job_id, session_id = response.get("job_id"), response.get("session_id")
            if job_id is not None:
                required_text(job_id, "job_id")
            if session_id is not None:
                required_text(session_id, "session_id")
            if expected_job_id is not None and job_id != expected_job_id:
                raise ValueError("Phản hồi của phiên khác")
            if state in {"running", "finished", "stopped_safe"} and job_id is None:
                raise ValueError("Thiếu job_id")
            if state == "not_started" and (job_id is not None or session_id is not None):
                raise ValueError("Trạng thái chưa mở có định danh phiên")
            if state != "unverified":
                _evidence_ids(response.get("evidence_ids"))
            if state == "stopped_safe":
                required_text(response.get("process_evidence_id"), "process_evidence_id")
                required_text(response.get("pending_effects_evidence_id"), "pending_effects_evidence_id")
                if response.get("pending_effects") is not False:
                    raise ValueError("Chưa xác nhận hết tác động đang chờ")
            if response.get("progress_sequence") is not None:
                integer(response["progress_sequence"], "progress_sequence")
        except ValueError as exc:
            raise SupervisorUnverified(f"{method}: biên nhận phiên chưa xác minh") from exc
        return response
