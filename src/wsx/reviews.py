"""Hộp yêu cầu duyệt có chữ ký trên nội dung UTF-8 nguyên văn."""

from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4

from wsx.config import canonical_json, config_digest, required_text, _unique_object
from wsx.state import StateStore


class ReviewError(ValueError):
    """Yêu cầu điều khiển thiếu căn cứ hoặc đã hết hiệu lực."""


EVIDENCE_ACTIONS = {"revise", "resume-evidence"}


def export_request(run_id: str, owner: str, target: dict, action: str, *,
                   reason: str | None = None, evidence: bytes | None = None) -> bytes:
    if action not in target["actions"]:
        raise ReviewError("Thao tác không được phép tại đích hiện tại")
    if (evidence is not None) != (action in EVIDENCE_ACTIONS):
        raise ReviewError("Chỉ yêu cầu revise và resume-evidence cần bằng chứng")
    request = {"schema_version": 1, "request_id": uuid4().hex, "run_id": run_id,
               "owner_id": owner, "target_id": target["target_id"], "action": action,
               "version_digest": target["version_digest"]}
    if reason is not None:
        request["reason"] = required_text(reason, "reason")
    if evidence is not None:
        request["evidence_digest"] = sha256(evidence).hexdigest()
    return (canonical_json(request) + "\n").encode("utf-8")


def parse_request(data: bytes) -> dict:
    try:
        request = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_object)
    except (UnicodeError, ValueError) as exc:
        raise ReviewError("JSON yêu cầu không hợp lệ") from exc
    required = {"schema_version", "request_id", "run_id", "owner_id", "target_id",
                "action", "version_digest"}
    if (not isinstance(request, dict) or not required <= request.keys()
            or request.keys() - required - {"reason", "evidence_digest"}
            or type(request["schema_version"]) is not int or request["schema_version"] != 1):
        raise ReviewError("Schema yêu cầu không hợp lệ")
    for field in request.keys() - {"schema_version"}:
        required_text(request[field], field)
    if request["action"] not in ("approve", "reject", *EVIDENCE_ACTIONS):
        raise ReviewError("Thao tác yêu cầu không được hỗ trợ")
    if ("evidence_digest" in request) != (request["action"] in EVIDENCE_ACTIONS):
        raise ReviewError("Yêu cầu gắn bằng chứng sai thao tác")
    for field in ("version_digest", "evidence_digest"):
        if field in request and not re.fullmatch(r"[0-9a-f]{64}", request[field]):
            raise ReviewError(f"{field} phải là SHA-256")
    return request


def verify(task: dict, data: bytes, signature: bytes, evidence: bytes | None, *,
           directory: Path, timeout: float = 5) -> dict:
    request = parse_request(data)
    if request["owner_id"] != task["owner"] or not re.fullmatch(r"[\w@.-]+", task["owner"], re.ASCII):
        raise ReviewError("Sai danh tính người phụ trách")
    digest = None if evidence is None else sha256(evidence).hexdigest()
    if request.get("evidence_digest") != digest:
        raise ReviewError("Hash bằng chứng không khớp yêu cầu")
    verify_signature(task, data, signature, directory=directory, timeout=timeout)
    return request


def verify_signature(task: dict, data: bytes, signature: bytes, *, directory: Path,
                     namespace: str = "wsx-control", timeout: float = 5) -> None:
    owner = task["owner"]
    if not re.fullmatch(r"[\w@.-]+", owner, re.ASCII):
        raise ReviewError("Sai danh tính người phụ trách")
    try:
        key = Path(task["owner_key"]).read_bytes()
        if sha256(key).hexdigest() != task["owner_key_sha256"]:
            raise ReviewError("Khóa tin cậy đã thay đổi")
        fields = key.split()
        if len(fields) < 2 or not re.fullmatch(rb"(?:ssh|ecdsa|sk)-[A-Za-z0-9@._-]+", fields[0]):
            raise ReviewError("Khóa công khai OpenSSH không hợp lệ")
        if not re.fullmatch(rb"[A-Za-z0-9+/]+=*", fields[1]):
            raise ReviewError("Dữ liệu khóa công khai không hợp lệ")
        with TemporaryDirectory(dir=directory) as temporary:
            allowed = Path(temporary) / "allowed_signers"
            signed = Path(temporary) / "request.sig"
            allowed.write_bytes(owner.encode("ascii") + b" " + b" ".join(fields[:2]) + b"\n")
            signed.write_bytes(signature)
            result = subprocess.run(
                ["ssh-keygen", "-Y", "verify", "-f", str(allowed), "-I", owner,
                 "-n", namespace, "-s", str(signed)],
                input=data, capture_output=True, timeout=timeout,
            )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ReviewError("Không xác minh được chữ ký OpenSSH") from exc
    if result.returncode != 0:
        raise ReviewError("Chữ ký OpenSSH không hợp lệ")


def match_target(request: dict, target: dict | None) -> None:
    if (target is None or request["target_id"] != target["target_id"]
            or request["version_digest"] != target["version_digest"]
            or request["action"] not in target["actions"]):
        raise ReviewError("Đích, phiên bản hoặc thao tác đã hết hiệu lực")


class ReviewInbox:
    def __init__(self, store: StateStore):
        self.store = store

    def resume_target(self, run_id: str) -> dict | None:
        with self.store._transaction(write=False) as conn:
            return self._resume_target(conn, run_id)

    def _resume_target(self, conn, run_id: str) -> dict | None:
        control = self.store._run_control(conn, run_id)
        if control and control["stop_state"]:
            return None
        if self.store._checkpoint(self.store._current(conn, run_id)).state != "handed_off":
            return None
        event = conn.execute("SELECT details FROM events WHERE run_id=? AND kind='handoff' "
                             "ORDER BY sequence DESC LIMIT 1", (run_id,)).fetchone()
        if event is None:
            return None
        handoff = json.loads(event["details"])
        request = handoff["resume_request"]
        if request is None:
            return None
        return {"target_id": request["target_id"], "owner_id": request["owner_id"],
                "version_digest": config_digest(handoff), "actions": ["resume-evidence"]}

    def consume_resume(self, conn, request: dict) -> None:
        run_id = request["run_id"]
        match_target(request, self._resume_target(conn, run_id))
        result = {"request_id": request["request_id"], "status": "applied"}
        updated = conn.execute("UPDATE review_requests SET result=? WHERE run_id=? AND request_id=? "
                               "AND target_id=? AND result IS NULL",
                               (canonical_json(result), run_id, request["request_id"], request["target_id"]))
        if updated.rowcount != 1:
            raise ReviewError("Yêu cầu tiếp tục đã áp dụng hoặc chưa được nộp")

    def submit(self, data: bytes, signature: bytes, evidence: bytes | None) -> dict:
        request = parse_request(data)
        run_id = request["run_id"]
        task = self.store.read_run(run_id)["task"]
        with self.store._transaction(write=False) as conn:
            previous = self._existing(conn, request, data, signature, evidence)
        if previous is not None:
            return previous
        verify(task, data, signature, evidence, directory=self.store.path.parent)
        with self.store._transaction() as conn:
            previous = self._existing(conn, request, data, signature, evidence)
            if previous is not None:
                return previous
            self.store._require_running(conn, run_id)
            target = (self._resume_target(conn, run_id) if request["action"] == "resume-evidence"
                      else self.store._current_review(conn, run_id))
            match_target(request, target)
            conn.execute("INSERT INTO review_requests VALUES (?, ?, ?, ?, ?, ?, NULL)",
                         (run_id, request["request_id"], request["target_id"], data, signature, evidence))
            self.store._bump_observation(conn, run_id)
        return {"request_id": request["request_id"], "status": "received"}

    @staticmethod
    def _existing(conn, request: dict, data: bytes, signature: bytes, evidence: bytes | None) -> dict | None:
        row = conn.execute("SELECT * FROM review_requests WHERE run_id=? AND request_id=?",
                           (request["run_id"], request["request_id"])).fetchone()
        if row is None:
            return None
        if (row["data"], row["signature"], row["evidence"]) != (data, signature, evidence):
            raise ReviewError("Mã yêu cầu đã được sử dụng với nội dung khác")
        return (json.loads(row["result"]) if row["result"] is not None
                else {"request_id": request["request_id"], "status": "received"})

    def pending(self, run_id: str, target_id: str) -> list[dict]:
        with self.store._transaction(write=False) as conn:
            return [dict(row) for row in conn.execute(
                "SELECT * FROM review_requests WHERE run_id=? AND target_id=? AND result IS NULL ORDER BY rowid",
                (run_id, target_id),
            )]
