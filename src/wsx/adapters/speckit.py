"""Ánh xạ workflow SDD tin cậy sang hợp đồng runner."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import re

import yaml
from yaml.constructor import ConstructorError

from wsx.adapters.base import PermissionPolicy, PlanningPolicy, ResolvedWorkflow, Step
from wsx.config import ConfigError, TaskConfig, relative_path, required_text


AGENTS = ("specify", "plan", "tasks", "implement")
REVIEWS = {"review-spec": "specify", "review-plan": "plan"}
STAGES = {
    "specification": ("specify", "review-spec"),
    "planning": ("plan", "review-plan"),
    "implementation": ("tasks", "implement"),
}
ORDER = tuple(step_id for steps in STAGES.values() for step_id in steps)
PLAN_FILES = ("plan.md", "research.md", "data-model.md", "quickstart.md")
PLANNING_POLICY = PlanningPolicy("specify", ("specify", "plan", "tasks"), {
    "speckit-specify": ("Đúng đường dẫn và nội dung UTF-8.",
                        "Có mục kịch bản, yêu cầu và tiêu chí thành công."),
    "speckit-plan": ("Đủ bộ tài liệu kế hoạch và giữ nguyên đặc tả đã duyệt.",),
    "speckit-tasks": ("Có danh sách công việc và giữ nguyên các đầu vào đã duyệt.",),
    "speckit-implement": ("Đầu ra và kiểm thử đáp ứng gate triển khai đã cấu hình.",),
})


class UniqueLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        mapping = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, str) or key in mapping:
                raise ConstructorError(None, None, "Khóa YAML sai kiểu hoặc trùng", key_node.start_mark)
            mapping[key] = self.construct_object(value_node, deep=deep)
        return mapping


def _mapping(value: object, keys: set[str], field: str) -> dict:
    if not isinstance(value, dict) or value.keys() != keys:
        raise ConfigError(f"Schema workflow không hợp lệ tại {field}")
    return value


@dataclass(frozen=True)
class SpeckitAdapter:
    planning = PLANNING_POLICY
    workflow_path: Path
    contracts: tuple[str, ...] = ()
    gate_version: str = "1"
    silence_timeout_seconds: int = 60

    def resolve(self, task: TaskConfig) -> ResolvedWorkflow:
        try:
            path = self.workflow_path.resolve(strict=True)
            if any(path.is_relative_to(Path(root)) for root in (task.repo, task.worktree)):
                raise ConfigError("Workflow tin cậy phải nằm ngoài repo và worktree")
            content = path.read_bytes()
            workflow = yaml.load(content, Loader=UniqueLoader)
        except (OSError, yaml.YAMLError) as exc:
            raise ConfigError(f"Không đọc được workflow: {exc}") from exc
        _mapping(workflow, {"schema_version", "workflow", "requires", "inputs", "steps"}, "root")
        metadata = _mapping(workflow["workflow"], {"id", "name", "version", "author", "description"},
                            "workflow")
        for key, value in metadata.items():
            required_text(value, key)
        if workflow["schema_version"] != "1.0" or metadata["id"] != "speckit":
            raise ConfigError("Workflow hoặc phiên bản schema chưa hỗ trợ")
        requires = _mapping(workflow["requires"], {"speckit_version", "integrations"}, "requires")
        hints = _mapping(requires["integrations"], {"any"}, "integrations")["any"]
        if (not re.fullmatch(r">=\d+\.\d+\.\d+", required_text(requires["speckit_version"], "version"))
                or not isinstance(hints, list) or not hints):
            raise ConfigError("Khai báo tương thích không hợp lệ")
        for integration in hints:
            required_text(integration, "integration")

        verdicts = {review: f"speckit_{review.replace('-', '_')}_verdict" for review in REVIEWS}
        inputs = _mapping(workflow["inputs"], {"spec", "integration", *verdicts.values()}, "inputs")
        spec_input = _mapping(inputs["spec"], {"type", "required", "prompt"}, "spec")
        integration = _mapping(inputs["integration"], {"type", "default", "prompt"}, "integration")
        if (spec_input["type"] != "string" or spec_input["required"] is not True
                or integration["type"] != "string" or integration["default"] != "auto"
                or any(inputs[name] != {"type": "string", "default": ""} for name in verdicts.values())):
            raise ConfigError("Khai báo đầu vào workflow không hợp lệ")
        required_text(spec_input["prompt"], "spec.prompt")
        required_text(integration["prompt"], "integration.prompt")

        raw_steps = workflow["steps"]
        if not isinstance(raw_steps, list) or len(raw_steps) != len(ORDER):
            raise ConfigError("Workflow Spec Kit phải có sáu bước")
        for contract in self.contracts:
            relative_path(contract, "contract")
            if not contract.startswith("contracts/"):
                raise ConfigError("Tệp hợp đồng phải nằm trong contracts/")
        feature = task.feature_dir
        spec = (f"{feature}/spec.md",)
        plan = tuple(f"{feature}/{name}" for name in (*PLAN_FILES, *self.contracts))
        outputs = {"specify": spec, "plan": plan, "tasks": (f"{feature}/tasks.md",),
                   "implement": task.write_paths("implement")}
        approved_inputs = {"plan": spec, "tasks": spec + plan}
        invocations = {step: (f"$speckit-{step}",) for step in AGENTS}
        steps = []
        for order, (step_id, raw) in enumerate(zip(ORDER, raw_steps, strict=True), 1):
            if step_id in REVIEWS:
                expected = {"id": step_id, "type": "gate", "verdict_input": verdicts[step_id],
                            "options": ["approve", "reject"], "on_reject": "abort"}
                _mapping(raw, {*expected, "message"}, step_id)
                required_text(raw["message"], "message")
                if any(raw[key] != value for key, value in expected.items()):
                    raise ConfigError(f"Bước duyệt không hợp lệ: {step_id}")
                step = Step(step_id, order, "reviewer", review_source=REVIEWS[step_id],
                            decision_input=verdicts[step_id], on_reject="rejected")
            else:
                if raw != {"id": step_id, "command": f"speckit.{step_id}",
                           "integration": "{{ inputs.integration }}", "input": {"args": "{{ inputs.spec }}"}}:
                    raise ConfigError(f"Lệnh, thứ tự hoặc biểu thức không được hỗ trợ: {step_id}")
                step = Step(step_id, order, "agent", invocation=invocations[step_id],
                            outputs=outputs[step_id], write_paths=task.write_paths(step_id),
                            gate_id=f"speckit-{step_id}", gate_version=self.gate_version,
                            permission=PermissionPolicy(task.permission_policy_id),
                            silence_timeout_seconds=self.silence_timeout_seconds,
                            approved_inputs=approved_inputs.get(step_id, ()))
            steps.append(step)
        result = ResolvedWorkflow("speckit", metadata["version"], sha256(content).hexdigest(),
                                  task.digest, tuple(steps), planning=self.planning)
        result.validate(task, invocations.values(), {f"speckit-{s}": (self.gate_version,) for s in AGENTS})
        return result
