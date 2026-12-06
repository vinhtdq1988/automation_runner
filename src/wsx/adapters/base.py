"""Khai báo bất biến giữa adapter và runner cho mỗi lượt."""

from collections.abc import Collection, Mapping
from dataclasses import asdict, dataclass, field
import re
from typing import Literal, Protocol

from wsx.config import ConfigError, TaskConfig, integer, path_covers, relative_path, required_text


@dataclass(frozen=True, slots=True)
class PermissionPolicy:
    policy_id: str
    allow_merge: bool = False
    allow_deploy: bool = False
    allow_delete: bool = False
    allow_elevation: bool = False


@dataclass(frozen=True, slots=True)
class Step:
    step_id: str
    order: int
    role: Literal["agent", "reviewer"]
    invocation: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()
    write_paths: tuple[str, ...] = ()
    gate_id: str | None = None
    gate_version: str | None = None
    permission: PermissionPolicy | None = None
    silence_timeout_seconds: int | None = None
    approved_inputs: tuple[str, ...] = ()
    review_source: str | None = None
    decision_input: str | None = None
    on_reject: Literal["rejected"] | None = None


@dataclass(frozen=True, slots=True)
class ResolvedWorkflow:
    adapter_id: str
    adapter_version: str
    workflow_sha256: str
    config_sha256: str
    steps: tuple[Step, ...]
    schema_version: int = 1
    planning: "PlanningPolicy | None" = field(default=None, repr=False, compare=False)

    def to_dict(self) -> dict:
        return {"adapter_id": self.adapter_id, "adapter_version": self.adapter_version,
                "workflow_sha256": self.workflow_sha256, "config_sha256": self.config_sha256,
                "steps": tuple(asdict(step) for step in self.steps), "schema_version": self.schema_version}

    def preview(self, source_kind: str) -> tuple[dict, ...]:
        policy = self.planning
        if policy is None:
            raise ConfigError("Adapter chưa khai báo chính sách xem trước")
        result = []
        for index, step in enumerate(self.steps):
            next_step = self.steps[index + 1].step_id if index + 1 < len(self.steps) else None
            branches = []
            if step.role == "reviewer":
                branches.extend((
                    {"condition": "approved", "decision": "advance", "next_step_id": next_step},
                    {"condition": "rejected", "decision": "rejected", "next_step_id": None},
                ))
                if step.review_source != policy.import_step or source_kind != "existing":
                    branches.append({"condition": "revision_requested", "decision": "revise",
                                     "next_step_id": step.step_id})
            else:
                decision = "complete" if next_step is None else "advance"
                destination = self.steps[index + 1] if next_step else None
                if destination and destination.role == "reviewer":
                    decision = "await_review"
                branches.append({"condition": "gate_passed", "decision": decision, "next_step_id": next_step})
                if step.step_id != policy.import_step or source_kind != "existing":
                    branches.append({"condition": "gate_failed_with_budget", "decision": "retry",
                                     "next_step_id": step.step_id})
                branches.append({"condition": "cannot_continue", "decision": "hand_off", "next_step_id": None})
            result.append({
                "step_id": step.step_id, "outputs": list(step.outputs),
                "gate": {"id": step.gate_id, "version": step.gate_version,
                         "criteria": list(policy.criteria[step.gate_id])} if step.gate_id else None,
                "approval_required": step.role == "reviewer", "branches": branches,
                "input_mode": "import" if step.step_id == policy.import_step and source_kind == "existing"
                else "generate" if step.role == "agent" else "review",
            })
        return tuple(result)

    def validate(
        self,
        task: TaskConfig,
        allowed_invocations: Collection[tuple[str, ...]],
        gate_versions: Mapping[str, Collection[str]],
    ) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise ConfigError("schema_version của adapter phải là 1")
        if self.adapter_id != task.adapter_id or self.config_sha256 != task.digest:
            raise ConfigError("Khai báo adapter không khớp cấu hình tác vụ")
        required_text(self.adapter_version, "adapter_version")
        if not re.fullmatch(r"[0-9a-f]{64}", required_text(self.workflow_sha256, "workflow_sha256")):
            raise ConfigError("workflow_sha256 phải là SHA-256 dạng hex")
        if not self.steps:
            raise ConfigError("Khai báo adapter phải có bước")
        steps: dict[str, Step] = {}
        decision_inputs: set[str] = set()
        for order, step in enumerate(self.steps, start=1):
            required_text(step.step_id, "step_id")
            if step.step_id in steps or integer(step.order, "order", 1) != order:
                raise ConfigError(f"Mã bước trùng hoặc sai thứ tự: {step.step_id}")
            if step.role == "agent":
                self._validate_agent(step, task, allowed_invocations, gate_versions)
                _validate_paths(step.approved_inputs, "approved_inputs")
                available = {output for review in steps.values() if review.role == "reviewer"
                             for output in steps[review.review_source].outputs}
                if not set(step.approved_inputs).issubset(available):
                    raise ConfigError(f"Đầu vào của {step.step_id} chưa có bước duyệt đứng trước")
                if any(path_covers(path, approved) or path_covers(approved, path)
                       for path in step.write_paths for approved in step.approved_inputs):
                    raise ConfigError(f"Vùng ghi của {step.step_id} giao với đầu vào chỉ đọc")
            elif step.role == "reviewer":
                source = steps.get(step.review_source)
                if source is None or source.role != "agent":
                    raise ConfigError(f"Nguồn duyệt của {step.step_id} phải là bước agent đứng trước")
                decision = required_text(step.decision_input, "decision_input")
                if decision in decision_inputs or step.on_reject != "rejected":
                    raise ConfigError(f"Quyết định duyệt trùng hoặc thiếu trạng thái từ chối: {step.step_id}")
                if (step.invocation or step.outputs or step.write_paths or step.approved_inputs
                        or any(value is not None for value in (step.gate_id, step.gate_version,
                                                              step.permission, step.silence_timeout_seconds))):
                    raise ConfigError(f"Bước duyệt {step.step_id} không được khai báo thực thi agent")
                decision_inputs.add(decision)
            else:
                raise ConfigError(f"Vai trò không hợp lệ: {step.role}")
            steps[step.step_id] = step
        agents = {step.step_id for step in self.steps if step.role == "agent"}
        if not set(dict(task.allowed_paths)).issubset(agents):
            raise ConfigError("Tác vụ cấp vùng ghi cho bước không phải agent")

    @staticmethod
    def _validate_agent(
        step: Step,
        task: TaskConfig,
        allowed_invocations: Collection[tuple[str, ...]],
        gate_versions: Mapping[str, Collection[str]],
    ) -> None:
        if not step.invocation or step.invocation not in allowed_invocations:
            raise ConfigError(f"Lệnh ngoài hồ sơ tin cậy: {step.step_id}")
        for arg in step.invocation:
            required_text(arg, "invocation")
        gate_id = required_text(step.gate_id, "gate_id")
        gate_version = required_text(step.gate_version, "gate_version")
        if gate_version not in gate_versions.get(gate_id, ()):
            raise ConfigError(f"Gate hoặc phiên bản ngoài hồ sơ tin cậy: {step.step_id}")
        policy = step.permission
        if (policy is None or policy.policy_id != task.permission_policy_id
                or any(value is not False for value in (policy.allow_merge, policy.allow_deploy,
                                                       policy.allow_delete, policy.allow_elevation))):
            raise ConfigError(f"Chính sách quyền không hợp lệ: {step.step_id}")
        integer(step.silence_timeout_seconds, "silence_timeout_seconds", 1)
        if any(value is not None for value in (step.review_source, step.decision_input, step.on_reject)):
            raise ConfigError(f"Bước agent {step.step_id} không được khai báo quyết định duyệt")
        _validate_paths(step.outputs, "outputs")
        _validate_paths(step.write_paths, "write_paths")
        allowed = task.write_paths(step.step_id)
        if not step.outputs or not step.write_paths:
            raise ConfigError(f"Bước {step.step_id} thiếu đầu ra hoặc vùng ghi")
        if any(not any(path_covers(parent, path) for parent in allowed) for path in step.write_paths):
            raise ConfigError(f"Bước {step.step_id} cấp quyền ghi ngoài phạm vi tác vụ")
        if any(not any(path_covers(parent, path) for parent in step.write_paths) for path in step.outputs):
            raise ConfigError(f"Đầu ra của {step.step_id} nằm ngoài vùng ghi")


def _validate_paths(paths: tuple[str, ...], field: str) -> None:
    for path in paths:
        relative_path(path, field)
    if len(set(paths)) != len(paths):
        raise ConfigError(f"{field} có đường dẫn trùng")


@dataclass(frozen=True)
class PlanningPolicy:
    import_step: str
    document_steps: tuple[str, ...]
    criteria: Mapping[str, tuple[str, ...]]


class Adapter(Protocol):
    def resolve(self, task: TaskConfig) -> ResolvedWorkflow:
        """Trả khai báo của workflow đã phân giải từ nguồn tin cậy."""
