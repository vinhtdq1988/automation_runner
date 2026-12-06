"""Thu và xác minh bản sao đầu ra trong kho bảo vệ của runner."""

from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
from uuid import uuid4

from wsx.config import canonical_json, config_digest, path_covers, relative_path
from wsx.state import StateStore
from wsx.supervisor import ApprovedFile, Operation


class SnapshotError(ValueError):
    """Không đủ căn cứ để xác nhận nội dung hoặc nguồn đầu ra."""


@dataclass(frozen=True)
class Snapshot:
    snapshot_id: str
    run_id: str
    step_id: str
    attempt_id: str
    manifest: tuple[ApprovedFile, ...]
    sha256: str
    scope: tuple[str, ...]
    directory: Path
    source: dict
    evidence_id: str

    def read(self, path: str, *, max_bytes: int | None = None) -> bytes:
        entry = next((item for item in self.manifest if item.path == path), None)
        if entry is None:
            raise SnapshotError(f"Tệp ngoài manifest: {path}")
        data = read_scoped(self.directory, path, max_bytes=max_bytes)
        if sha256(data).hexdigest() != entry.sha256:
            raise SnapshotError(f"Hash snapshot không khớp: {path}")
        return data

    def verify(self) -> None:
        for entry in self.manifest:
            self.file_size(entry)

    def file_size(self, entry: ApprovedFile) -> int:
        def inspect(stream):
            digest = sha256()
            size = 0
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
                size += len(block)
            if digest.hexdigest() != entry.sha256:
                raise SnapshotError(f"Hash snapshot không khớp: {entry.path}")
            return size

        return _inspect_scoped(self.directory, entry.path, inspect)


def read_scoped(root: Path, name: str, *, max_bytes: int | None = None) -> bytes:
    def read(stream):
        if max_bytes is None:
            return stream.read()
        data = stream.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise SnapshotError(f"Tệp vượt giới hạn xem trước {max_bytes} byte: {name}")
        return data

    return _inspect_scoped(root, name, read)


def _inspect_scoped(root: Path, name: str, inspect):
    relative_path(name, "snapshot.path")
    try:
        if root.resolve(strict=True) != root:
            raise SnapshotError("Nguồn snapshot đã chuyển hướng")
        path = root / name
        if path.resolve(strict=True) != path or not path.is_file():
            raise SnapshotError(f"Nguồn snapshot không phải tệp thường: {name}")
        with path.open("rb") as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
                raise SnapshotError(f"Kiểu tệp snapshot không được hỗ trợ: {name}")
            data = inspect(stream)
            after = os.fstat(stream.fileno())
        current = path.stat()
        if (not os.path.samestat(after, current) or current.st_size != after.st_size
                or current.st_mtime_ns != after.st_mtime_ns or before.st_size != after.st_size
                or before.st_mtime_ns != after.st_mtime_ns or before.st_ctime_ns != after.st_ctime_ns
                or path.resolve() != path):
            raise SnapshotError(f"Tệp thay đổi khi thu snapshot: {name}")
        return data
    except OSError as exc:
        raise SnapshotError(f"Không đọc được tệp snapshot: {name}") from exc


def collect(store: StateStore, operation: Operation, scope: tuple[str, ...],
            manifest: object, source: dict) -> Snapshot:
    """Đối chiếu manifest từ biên nhận phiên hoặc từ hồ sơ sửa đổi có chữ ký."""
    try:
        if not isinstance(manifest, list):
            raise SnapshotError("Manifest đầu ra phải là danh sách")
        entries = tuple(sorted((ApprovedFile(**item) for item in manifest), key=lambda item: item.path))
    except (TypeError, ValueError) as exc:
        raise SnapshotError("Manifest đầu ra không hợp lệ") from exc
    paths = [item.path for item in entries]
    if len({path.casefold() for path in paths}) != len(paths):
        raise SnapshotError("Manifest có đường dẫn trùng")
    if any(not any(path_covers(parent, path) for parent in scope) for path in paths):
        raise SnapshotError("Đầu ra nằm ngoài vùng ghi")
    task = store.read_run(operation.run_id)["task"]
    worktree = Path(task["worktree"])
    snapshot_id = uuid4().hex
    directory = store.path.parent / "snapshots" / snapshot_id
    directory.mkdir(parents=True, mode=0o700)
    for entry in entries:
        data = read_scoped(worktree, entry.path)
        if sha256(data).hexdigest() != entry.sha256:
            raise SnapshotError(f"Nội dung nguồn không khớp manifest: {entry.path}")
        target = directory / entry.path
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        target.chmod(stat.S_IREAD)
    if os.name != "nt":
        for parent in (directory, *directory.rglob("*"), directory.parent, directory.parent.parent):
            if parent.is_dir():
                descriptor = os.open(parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(descriptor)
                finally:
                    os.close(descriptor)
    normalized = [asdict(entry) for entry in entries]
    digest = config_digest(normalized)
    record = {**asdict(operation), "snapshot_id": snapshot_id, "manifest": normalized,
              "sha256": digest, "scope": scope, "source": source}
    evidence_id = store.register_evidence(operation.run_id, canonical_json(record).encode("utf-8"))
    return Snapshot(snapshot_id, operation.run_id, operation.step_id, operation.attempt_id,
                    entries, digest, scope, directory, source, evidence_id)


def load(store: StateStore, run_id: str, evidence_id: str, *, verify: bool = True) -> Snapshot:
    try:
        content = store.read_evidence(run_id, evidence_id)["content"]
        if not isinstance(content, bytes) or sha256(content).hexdigest() != evidence_id:
            raise SnapshotError("Bằng chứng snapshot không khớp")
        record = json.loads(content)
        entries = tuple(ApprovedFile(**item) for item in record["manifest"])
        snapshot_id = record["snapshot_id"]
        if (record["run_id"] != run_id or not re.fullmatch(r"[0-9a-f]{32}", snapshot_id)
                or record["sha256"] != config_digest(record["manifest"])
                or sorted({item.path for item in entries}) != [item.path for item in entries]):
            raise SnapshotError("Định danh hoặc manifest snapshot không khớp")
        snapshot = Snapshot(snapshot_id, run_id, record["step_id"], record["attempt_id"], entries,
                            record["sha256"], tuple(record["scope"]),
                            store.path.parent / "snapshots" / snapshot_id, record["source"], evidence_id)
        if verify:
            snapshot.verify()
        return snapshot
    except (KeyError, TypeError, ValueError) as exc:
        raise SnapshotError("Không xác minh được snapshot") from exc


def load_review_history(store: StateStore, run_id: str, target_id: str, version: str) -> Snapshot:
    for event in store.history(run_id, kind="review_opened"):
        target = event["details"]
        if (target.get("target_id"), target.get("version_digest")) != (target_id, version):
            continue
        evidence_id = target.get("snapshot_evidence_id")
        if (not evidence_id or evidence_id not in event["evidence_ids"]
                or event["checkpoint"]["step_id"] != target.get("step_id")):
            raise SnapshotError("Sự kiện duyệt thiếu tham chiếu snapshot hợp lệ")
        snapshot = load(store, run_id, evidence_id, verify=False)
        if (snapshot.sha256 != version or snapshot.attempt_id != target.get("attempt_id")
                or [entry.path for entry in snapshot.manifest] != target.get("paths")
                or any(not any(path_covers(parent, entry.path) for parent in snapshot.scope)
                       for entry in snapshot.manifest)):
            raise SnapshotError("Snapshot không khớp bản duyệt lịch sử")
        return snapshot
    raise SnapshotError("Không tìm thấy bản duyệt lịch sử khớp lượt, đích và phiên bản")
