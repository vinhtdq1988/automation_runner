"""Kiểm tra phạm vi, tham chiếu và đồ thị của danh sách công việc."""

from graphlib import TopologicalSorter
import json
import re

from wsx.config import ConfigError, _unique_object, path_covers, relative_path
from wsx.gates.documents import verify_approved
from wsx.gates.execution import GateInput, GateResult
from wsx.snapshots import SnapshotError


TASK = re.compile(r"^\s*- \[[ xX]\]\s+(T\d+)\s+(.+)$", re.MULTILINE)
REQUIREMENT = re.compile(r"\b(?:FR|SC)-\d+\b")
DEPENDENCIES = re.compile(
    r"^#{1,6}[ \t]+.*(?:dependenc|tiền đề|phụ thuộc).*\n"
    r"((?:(?!^#{1,6}[ \t]).*\n?)*)", re.IGNORECASE | re.MULTILINE,
)


def _validate(text: str, scope: tuple[str, ...], requirements: set[str]) -> None:
    items: dict[str, str] = {}
    for task_id, description in TASK.findall(text):
        if task_id in items:
            raise ConfigError(f"Mã công việc bị trùng: {task_id}")
        items[task_id] = description
        references = set(REQUIREMENT.findall(description))
        if not references or not references <= requirements:
            raise ConfigError(f"Tham chiếu yêu cầu thiếu hoặc không tồn tại: {task_id}")
        tokens = re.findall(r"`([^`\n]+)`", description)
        paths = [token for token in tokens if "/" in token or "\\" in token or "." in token]
        if not paths:
            raise ConfigError(f"Công việc thiếu đường dẫn: {task_id}")
        for path in paths:
            relative_path(path, "task.path")
            if not any(path_covers(parent, path) for parent in scope):
                raise ConfigError(f"Đường dẫn công việc ngoài phạm vi: {path}")
    if not items or len(items) != len(re.findall(r"(?m)^\s*- \[[^\]\n]*\]", text)):
        raise ConfigError("Thiếu công việc hoặc định dạng mã công việc không hợp lệ")
    blocks = [block for section in DEPENDENCIES.findall(text)
              for block in re.findall(r"```json\s*\n(.*?)\n```", section, re.DOTALL)]
    if len(blocks) != 1:
        raise ConfigError("Thiếu mục tiền đề với một đồ thị phụ thuộc JSON")
    graph = json.loads(blocks[0], object_pairs_hook=_unique_object)
    if not isinstance(graph, dict) or graph.keys() != items.keys():
        raise ConfigError("Đồ thị phải khai báo tiền đề cho mọi công việc")
    for task_id, dependencies in graph.items():
        if (not isinstance(dependencies, list)
                or any(not isinstance(dep, str) or dep not in items for dep in dependencies)
                or len(set(dependencies)) != len(dependencies)):
            raise ConfigError(f"Phụ thuộc không hợp lệ: {task_id}")
    tuple(TopologicalSorter(graph).static_order())


def tasks(inputs: GateInput, timeout: float) -> GateResult:
    context = inputs.approved
    verify_approved(inputs, tuple(context["expected_paths"]) if context else ())
    if {item.path for item in inputs.snapshot.manifest} != set(inputs.expected_outputs):
        return GateResult("fail", ("Danh sách công việc sai đường dẫn hoặc thiếu đầu ra",))
    try:
        text = inputs.snapshot.read(inputs.expected_outputs[0]).decode("utf-8")
        spec_path = f"{inputs.task['feature_dir']}/spec.md"
        spec = next((snapshot for snapshot in inputs.approved_snapshots
                     if spec_path in {entry.path for entry in snapshot.manifest}), None)
        if spec is None:
            return GateResult("unverified", ("Thiếu đặc tả đã duyệt để đối chiếu yêu cầu",))
        requirements = set(REQUIREMENT.findall(spec.read(spec_path).decode("utf-8")))
        _validate(text, tuple(inputs.task["allowed_paths"]["implement"]), requirements)
    except SnapshotError:
        raise
    except ValueError as exc:
        return GateResult("fail", (str(exc),))
    return GateResult("pass", ("Danh sách công việc, phạm vi và tiền đề hợp lệ",))
