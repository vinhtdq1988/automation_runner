"""Kiểm tra tác vụ và chốt cấu hình tin cậy trước khi tạo lượt."""

from dataclasses import asdict, dataclass, replace
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import stat
import subprocess
from collections.abc import Mapping


class ConfigError(ValueError):
    """Tác vụ hoặc hồ sơ không đáp ứng hợp đồng đầu vào."""


def canonical_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True,
                      separators=(",", ":"))


def config_digest(value: object) -> str:
    return sha256(canonical_json(value).encode("utf-8")).hexdigest()


def required_text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise ConfigError(f"{field} phải là chuỗi có nội dung")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ConfigError(f"{field} phải mã hóa được bằng UTF-8") from exc
    return value


def integer(value: object, field: str, minimum: int = 0) -> int:
    if type(value) is not int or not minimum <= value <= 2**63 - 1:
        raise ConfigError(f"{field} phải là số nguyên từ {minimum} đến {2**63 - 1}")
    return value


def relative_path(value: object, field: str) -> str:
    raw = required_text(value, field)
    windows = PureWindowsPath(raw)
    parts = raw.split("/")
    if (windows.drive or "\\" in raw or windows.root
            or any(part in {"", ".", ".."} or part.casefold() == ".git"
                   or part.endswith((".", " ")) or PureWindowsPath(part).is_reserved()
                   or any(char in '<>:"|?*' or ord(char) < 32 for char in part)
                   for part in parts)):
        raise ConfigError(f"{field} phải là đường dẫn tương đối chuẩn trong worktree")
    return raw


def path_covers(parent: str, child: str) -> bool:
    return PurePosixPath(child).is_relative_to(PurePosixPath(parent))


@dataclass(frozen=True, slots=True)
class Limits:
    max_retries: int
    max_active_seconds: int
    max_cost_microunits: int
    currency: str

    def __post_init__(self) -> None:
        integer(self.max_retries, "max_retries")
        integer(self.max_active_seconds, "max_active_seconds", 1)
        integer(self.max_cost_microunits, "max_cost_microunits", 1)
        required_text(self.currency, "currency")
        if self.max_active_seconds > (2**63 - 1) // 1_000_000_000:
            raise ConfigError("max_active_seconds vượt phạm vi lưu trữ nanô giây")


@dataclass(frozen=True, slots=True)
class TrustedProfile:
    profile_id: str
    version: str
    adapter_id: str
    supervisor_id: str
    permission_policy_id: str
    owner_keys: Mapping[str, Path]
    checks: tuple[tuple[str, ...], ...] = ()


@dataclass(frozen=True, slots=True)
class TaskConfig:
    schema_version: int
    task_id: str
    description: str
    repo: str
    worktree: str
    base_commit: str
    feature_dir: str
    allowed_paths: tuple[tuple[str, tuple[str, ...]], ...]
    owner: str
    owner_key: str
    owner_key_sha256: str
    limits: Limits
    execution_profile: str
    profile_version: str
    adapter_id: str
    supervisor_id: str
    permission_policy_id: str
    checks: tuple[tuple[str, ...], ...]

    def write_paths(self, step_id: str) -> tuple[str, ...]:
        return dict(self.allowed_paths).get(step_id, ())

    def to_dict(self) -> dict:
        data = asdict(self)
        data["allowed_paths"] = dict(self.allowed_paths)
        return data

    @property
    def digest(self) -> str:
        return config_digest(self.to_dict())

    @classmethod
    def from_dict(cls, saved: dict) -> "TaskConfig":
        return cls(**{**saved, "limits": Limits(**saved["limits"]),
                      "allowed_paths": tuple((step, tuple(paths)) for step, paths in saved["allowed_paths"].items()),
                      "checks": tuple(map(tuple, saved["checks"]))})


def load_linux_profile(document: dict, profile_sha256: str) -> TrustedProfile:
    """Đọc phần đăng ký hồ sơ Codex từ cấu hình do runner quản lý."""
    if type(document.get("schema_version")) is not int or document["schema_version"] != 1:
        raise ConfigError("schema_version của hồ sơ Linux phải là 1")
    if not isinstance(document.get("owner_keys"), dict):
        raise ConfigError("owner_keys phải ánh xạ người phụ trách đến khóa công khai")
    owner_keys = {required_text(owner, "owner"): Path(required_text(path, "owner_key"))
                  for owner, path in document["owner_keys"].items()}
    raw_checks = document.get("checks")
    if (not isinstance(raw_checks, list) or not raw_checks
            or any(not isinstance(command, list) or not command for command in raw_checks)):
        raise ConfigError("Hồ sơ Linux cần danh sách lệnh kiểm tra")
    checks = tuple(tuple(required_text(arg, "checks") for arg in command) for command in raw_checks)
    version = required_text(document.get("version"), "version")
    return TrustedProfile("codex-linux", f"{version}@{profile_sha256}", "speckit",
                          "codex", "linux-landlock-v1", owner_keys, checks)


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ConfigError(f"Khóa JSON bị lặp: {key}")
        result[key] = value
    return result


def _invalid_constant(value: str) -> None:
    raise ConfigError(f"Hằng số không thuộc cú pháp JSON: {value}")


def _git(directory: Path, *arguments: str) -> str:
    env = {key: value for key, value in os.environ.items()
           if not key.upper().startswith("GIT_")}
    try:
        completed = subprocess.run(
            ["git", "--no-replace-objects", "-C", str(directory), *arguments], env=env,
            stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8",
            errors="strict", timeout=10, check=True,
        )
    except (OSError, UnicodeError, subprocess.SubprocessError) as exc:
        raise ConfigError(f"Không xác minh được Git tại {directory}: {' '.join(arguments)}") from exc
    return completed.stdout.rstrip("\r\n")


def _git_scope(repo: Path, worktree: Path, base_commit: object) -> str:
    base = required_text(base_commit, "base_commit")
    if not re.fullmatch(r"(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})", base):
        raise ConfigError("base_commit phải là hash commit đầy đủ")
    try:
        for directory in (repo, worktree):
            if Path(_git(directory, "rev-parse", "--show-toplevel")).resolve(strict=True) != directory:
                raise ConfigError("repo và worktree phải là thư mục gốc Git")
        if git_common_dir(repo) != git_common_dir(worktree):
            raise ConfigError("worktree không thuộc repo đã chỉ định")
        commit = _git(worktree, "rev-parse", "--verify", f"{base}^{{commit}}")
        if commit != base.lower():
            raise ConfigError("base_commit phải định danh trực tiếp một commit")
        _git(worktree, "merge-base", "--is-ancestor", commit, "HEAD")
    except OSError as exc:
        raise ConfigError("Không phân giải được gốc hoặc metadata Git") from exc
    return commit


def git_common_dir(repo: Path) -> Path:
    return Path(_git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve(strict=True)


def validate_worktree_root(root: Path, state_dir: Path, *, protected: tuple[Path, ...] = ()) -> Path:
    """Xác minh thư mục dành riêng cho việc cấp worktree."""
    root = Path(root)
    if not root.is_absolute() or root == Path(root.anchor):
        raise ConfigError("Thư mục cha worktree phải là đường dẫn tuyệt đối dành riêng")
    try:
        if root.resolve(strict=True) != root or not root.is_dir():
            raise ConfigError("Thư mục cha worktree phải tồn tại và dùng đường dẫn chuẩn")
        for path in (state_dir, *protected):
            path = Path(path).resolve()
            if root.is_relative_to(path) or path.is_relative_to(root):
                raise ConfigError("Thư mục cha worktree phải tách khỏi kho trạng thái, repo và worktree nguồn")
        for directory in (root, *root.parents):
            info = directory.lstat()
            if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise ConfigError("Thư mục cha worktree không được đi qua reparse point")
            if (directory / ".git").exists() or (directory / ".git").is_symlink():
                raise ConfigError("Thư mục cha worktree phải nằm ngoài worktree Git")
        if os.name == "posix":
            info = root.stat()
            if info.st_uid != os.geteuid() or info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
                raise ConfigError("Thư mục cha worktree phải do tài khoản runner sở hữu và ghi riêng")
    except (OSError, RuntimeError) as exc:
        raise ConfigError("Không xác minh được thư mục cha worktree") from exc
    return root


def derive_effective_task(source: TaskConfig, *, state_dir: Path, worktree_root: Path,
                          expected_path: Path, common_dir: Path,
                          activating: bool = True) -> TaskConfig:
    """Dẫn xuất cấu hình chỉ khác đường dẫn worktree, với digest độc lập."""
    repo = Path(source.repo)
    root = validate_worktree_root(worktree_root, state_dir, protected=(repo, Path(source.worktree), common_dir))
    worktree = Path(expected_path)
    try:
        if worktree.parent != root or worktree.resolve(strict=True) != worktree:
            raise ConfigError("Worktree của lượt không khớp vị trí cấp chuẩn hóa")
        if getattr(worktree.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ConfigError("Worktree của lượt không được là reparse point")
        if git_common_dir(repo) != Path(common_dir):
            raise ConfigError("Git common-dir đã thay đổi")
    except (OSError, RuntimeError) as exc:
        raise ConfigError("Không xác minh được đường dẫn cấp worktree hoặc metadata Git") from exc
    commit = _git_scope(repo, worktree, source.base_commit)
    entries = _git(repo, "worktree", "list", "--porcelain", "-z").split("\0\0")
    registration = None
    for entry in entries:
        header, *fields = entry.split("\0")
        if header.startswith("worktree ") and Path(header.removeprefix("worktree ")) == worktree:
            registration = fields
            break
    if (registration is None or any(field.startswith("prunable") for field in registration)
            or (activating and ("detached" not in registration or f"HEAD {commit}" not in registration))):
        raise ConfigError("Git chưa xác nhận worktree được cấp hoặc commit tại lúc kích hoạt")
    feature = _scoped_path(source.feature_dir, "feature_dir", worktree)
    if (worktree / feature).exists() and not (worktree / feature).is_dir():
        raise ConfigError("feature_dir phải là thư mục")
    for step, paths in source.allowed_paths:
        for path in paths:
            _scoped_path(path, f"allowed_paths.{step}", worktree)
    return replace(source, worktree=str(worktree))


def _scoped_path(value: object, field: str, worktree: Path) -> str:
    raw = relative_path(value, field)
    path = worktree / raw
    try:
        if path.resolve() != path:
            raise ConfigError(f"{field} không được đi qua liên kết hoặc đường dẫn thay thế")
    except (OSError, RuntimeError) as exc:
        raise ConfigError(f"Không phân giải được {field}") from exc
    return raw


def load_task(path: Path, profiles: Mapping[str, TrustedProfile]) -> TaskConfig:
    """Đọc JSON phiên bản 1. Đường dẫn repo tương đối tính từ tệp tác vụ."""
    path = Path(path)
    try:
        document = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_object,
                              parse_constant=_invalid_constant)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ConfigError(f"Không đọc được JSON tác vụ: {path}") from exc
    if not isinstance(document, dict):
        raise ConfigError("JSON tác vụ phải là một đối tượng")
    if "depends_on" in document:
        raise ConfigError("Phạm vi 003 chưa hỗ trợ phụ thuộc giữa các tác vụ (depends_on)")
    if type(document.get("schema_version")) is not int or document["schema_version"] != 1:
        raise ConfigError("schema_version của tác vụ phải là 1")
    profile_id = required_text(document.get("execution_profile"), "execution_profile")
    profile = profiles.get(profile_id)
    if profile is None or profile.profile_id != profile_id:
        raise ConfigError(f"Hồ sơ thực thi chưa đăng ký: {profile_id}")
    for field in ("version", "adapter_id", "supervisor_id", "permission_policy_id"):
        required_text(getattr(profile, field), field)
    checks = tuple(tuple(required_text(arg, "checks") for arg in command) for command in profile.checks)
    if any(not command for command in checks):
        raise ConfigError("Lệnh kiểm tra trong hồ sơ không được rỗng")
    owner = required_text(document.get("owner"), "owner")
    key = profile.owner_keys.get(owner)
    if key is None or not Path(key).is_absolute():
        raise ConfigError("Người phụ trách chưa có khóa tin cậy theo đường dẫn tuyệt đối")
    try:
        repo = (path.parent / required_text(document.get("repo"), "repo")).resolve(strict=True)
        worktree = (path.parent / required_text(document.get("worktree"), "worktree")).resolve(strict=True)
        key = Path(key).resolve(strict=True)
        if key.is_relative_to(worktree) or key.is_relative_to(repo) or not key.is_file():
            raise ConfigError("Khóa tin cậy phải là tệp nằm ngoài repo và worktree")
        key_data = key.read_bytes()
        if not key_data.strip():
            raise ConfigError("Tệp khóa tin cậy không được rỗng")
    except (OSError, RuntimeError) as exc:
        raise ConfigError("Không đọc được repo, worktree hoặc khóa tin cậy") from exc
    commit = _git_scope(repo, worktree, document.get("base_commit"))
    feature = _scoped_path(document.get("feature_dir"), "feature_dir", worktree)
    if (worktree / feature).exists() and not (worktree / feature).is_dir():
        raise ConfigError("feature_dir phải là thư mục")
    allowed = document.get("allowed_paths")
    if not isinstance(allowed, dict) or not allowed:
        raise ConfigError("allowed_paths phải ánh xạ mã bước đến các đường dẫn được ghi")
    write_paths = []
    for step, paths in sorted(allowed.items()):
        required_text(step, "mã bước allowed_paths")
        if not isinstance(paths, list) or not paths:
            raise ConfigError(f"allowed_paths.{step} phải là danh sách có đường dẫn")
        resolved = tuple(_scoped_path(item, f"allowed_paths.{step}", worktree) for item in paths)
        if len(set(resolved)) != len(resolved):
            raise ConfigError(f"allowed_paths.{step} có đường dẫn trùng")
        write_paths.append((step, resolved))
    try:
        limits = Limits(**document.get("limits", {}))
    except TypeError as exc:
        raise ConfigError("limits phải có max_retries, max_active_seconds, max_cost_microunits và currency") from exc
    return TaskConfig(
        1, required_text(document.get("task_id"), "task_id"),
        required_text(document.get("description"), "description"),
        str(repo), str(worktree), commit, feature, tuple(write_paths), owner, str(key),
        sha256(key_data).hexdigest(), limits, profile_id, profile.version,
        profile.adapter_id, profile.supervisor_id, profile.permission_policy_id, checks,
    )
