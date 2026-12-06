"""Kiểm tra tài liệu Spec Kit và biên nhận cấp đầu vào đã duyệt."""

from dataclasses import asdict
from hashlib import sha256
import re
import unicodedata

from wsx.config import config_digest
from wsx.gates.execution import GateInput, GateResult
from wsx.snapshots import SnapshotError
from wsx.supervisor import ApprovedFile, ApprovedInputs, ApprovedVersion


SPEC_HEADINGS = (
    ("user scenarios & testing", "kịch bản người dùng", "kịch bản và nghiệm thu",
     "kịch bản người dùng và nghiệm thu"),
    ("requirements", "yêu cầu", "yêu cầu chức năng"),
    ("success criteria", "tiêu chí thành công"),
)


def _heading(value: str) -> str:
    value = re.sub(r"\s*[*_]*\([^)]*\)[*_]*\s*$", "", value.strip())
    return unicodedata.normalize("NFC", value).casefold()


def verify_approved(inputs: GateInput, expected: tuple[str, ...]) -> None:
    context = inputs.approved
    try:
        manifest = tuple(ApprovedFile(**item) for item in context["manifest"])
        versions = tuple(ApprovedVersion(**item) for item in context["versions"])
        approved = ApprovedInputs(versions, manifest)
        prepared = context["prepare"]
        started = context["start"]
        snapshots = {snapshot.evidence_id: snapshot for snapshot in inputs.approved_snapshots}
        expected_versions = tuple(ApprovedVersion(version.decision_id,
                                  snapshots[context["snapshot_refs"][version.decision_id]].sha256)
                                  for version in versions)
        expected_manifest = sorted((item for snapshot in snapshots.values() for item in snapshot.manifest),
                                   key=lambda item: item.path)
        if (sorted(expected) != [entry.path for entry in manifest]
                or versions != expected_versions or list(manifest) != expected_manifest
                or prepared["operation"]["attempt_id"] != inputs.operation.attempt_id
                or prepared["operation"]["run_id"] != inputs.operation.run_id
                or prepared["operation"]["step_id"] != inputs.operation.step_id
                or prepared["operation"]["operation_id"] != context["session_operation_id"]
                or prepared["inputs_sha256"] != approved.digest
                or started.get("inputs_sha256") != approved.digest
                or started.get("prepare_receipt_id") != prepared["receipt_id"]
                or started.get("workspace_id") != prepared["workspace_id"]
                or config_digest(prepared["manifest"]) != config_digest([asdict(entry) for entry in manifest])
                or not prepared["evidence_ids"]):
            raise SnapshotError("Biên nhận chuẩn bị không khớp đầu vào đã duyệt")
    except (TypeError, KeyError, ValueError) as exc:
        raise SnapshotError("Không xác minh được đầu vào đã duyệt của lần thử gốc") from exc


def specification(inputs: GateInput, timeout: float) -> GateResult:
    actual = {item.path for item in inputs.snapshot.manifest}
    if actual != set(inputs.expected_outputs):
        return GateResult("fail", ("Đặc tả sai đường dẫn hoặc thiếu đầu ra",))
    if inputs.input_kind == "spec_import":
        source = inputs.snapshot.source
        if (source.get("kind") != "spec_import" or source.get("source_commit") != inputs.task["base_commit"]
                or sha256(inputs.snapshot.read(inputs.expected_outputs[0])).hexdigest() != source.get("source_digest")):
            return GateResult("unverified", ("Snapshot nhập không khớp nguồn đã chốt",))
    try:
        text = inputs.snapshot.read(inputs.expected_outputs[0]).decode("utf-8")
    except UnicodeError:
        return GateResult("fail", ("Đặc tả phải dùng UTF-8",))
    headings = set()
    fence = None
    for line in text.splitlines():
        marker = re.match(r"^\s{0,3}(`{3,}|~{3,})", line)
        if marker:
            token = marker[1]
            if fence is None:
                fence = token
            elif token.startswith(fence) and not line[marker.end():].strip():
                fence = None
        elif fence is None:
            title = re.match(r"^\s{0,3}#{1,6}[ \t]+(.+?)(?:[ \t]+#+)?$", line)
            if title:
                headings.add(_heading(title[1]))
    missing = [names[0] for names in SPEC_HEADINGS if not headings.intersection(names)]
    if missing:
        return GateResult("fail", tuple(f"Thiếu mục đặc tả: {name}" for name in missing))
    return GateResult("pass", ("Đúng đường dẫn và có đủ mục đặc tả",))


def plan(inputs: GateInput, timeout: float) -> GateResult:
    verify_approved(inputs, (f"{inputs.task['feature_dir']}/spec.md",))
    actual = {item.path for item in inputs.snapshot.manifest}
    expected = set(inputs.expected_outputs)
    if actual != expected:
        return GateResult("fail", (f"Bộ kế hoạch sai manifest. Thiếu {sorted(expected - actual)}, "
                                   f"thừa {sorted(actual - expected)}",))
    if any(not inputs.snapshot.read(name).strip() for name in expected):
        return GateResult("fail", ("Tệp trong bộ kế hoạch không được rỗng",))
    return GateResult("pass", ("Đủ bộ kế hoạch và đúng đặc tả đã duyệt",))
