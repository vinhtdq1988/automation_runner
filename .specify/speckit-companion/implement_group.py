# speckit-companion implement_group v1
"""Mechanical part of Implement's Worktree mode (spec 006, plan.md 5.5, R6, R14, R15).

The main Implement session decides the groups and ticks tasks.md; this script only does the git and
`claude` work: it checks the conditions, builds one git worktree per task, starts one background
`claude` session in each, waits, applies the results to the working copy, and cleans up.
It never reads tasks.md and never ticks anything.

Every subcommand prints exactly ONE line of JSON on stdout (diagnostics go to stderr) and exits 0 for
every handled outcome (even `"ok": false` or a failed task); non-zero only for misuse or internal
errors, with {"error": "..."} on stdout.

  preflight  --feature-dir specs/<feature>
  run-group  --run-id R --manifest FILE [--max-parallel 4] [--timeout-minutes 120]
  wait       --run-id R [--timeout-seconds 540]
  status     --run-id R
  cleanup    --run-id R

Environment: SPECKIT_COMPANION_CLAUDE replaces the `claude` executable (a path, or a JSON array that
is the command and its leading arguments); it is used by the tests with a fake `claude`.
SPECKIT_COMPANION_POLL_SECONDS, SPECKIT_COMPANION_AGENTS_INTERVAL and
SPECKIT_COMPANION_IDLE_GRACE_SECONDS tune the waiting loop (also for tests).
"""
import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import uuid

MAX_PARALLEL = 4
REASON_MAX = 200
GONE_GRACE = 30.0  # seconds a new session may be missing from `claude agents` before it counts as ended
OUT_MAX = 3800  # stdout of every subcommand stays well under 4 KB (R15)
LIST_MAX = 10
TASK_ID = re.compile(r"^[A-Za-z0-9_-]+$")
RUN_ID = re.compile(r"^[A-Za-z0-9]+$")
GIT_ID = ["-c", "user.name=speckit-companion", "-c", "user.email=speckit-companion@localhost", "-c", "commit.gpgsign=false"]


class Fail(Exception):
    """A misuse or an internal error: printed as {"error": ...} with a non-zero exit."""


# --------------------------------------------------------------------------- output and small helpers


def emit(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def short(text, limit=REASON_MAX):
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def limited(paths):
    """At most LIST_MAX entries, and how many were left out."""
    return list(paths[:LIST_MAX]), max(0, len(paths) - LIST_MAX)


def now():
    return time.time()


def env_float(name, default):
    try:
        return float(os.environ[name])
    except (KeyError, ValueError):
        return default


def no_window():
    """Windows: a child console program must not open a console window of its own (a process without a
    console, like the coordinator, would otherwise get one terminal window per command it runs)."""
    return {"creationflags": 0x08000000} if os.name == "nt" else {}  # CREATE_NO_WINDOW


def run(args, cwd=None, binary=False, stdin=None, timeout=None):
    """subprocess.run with an argument list (never a shell); returns (code, stdout, stderr)."""
    try:
        done = subprocess.run(args, cwd=cwd, input=stdin, capture_output=True, timeout=timeout, **no_window())
    except (OSError, subprocess.SubprocessError) as error:
        return 127, b"" if binary else "", str(error)
    out, err = done.stdout, done.stderr.decode("utf-8", "replace")
    return done.returncode, out if binary else out.decode("utf-8", "replace"), err


def git(args, cwd, binary=False, stdin=None):
    return run(["git", "-c", "core.quotepath=false", "-c", "core.autocrlf=false", "-c", "core.safecrlf=false", *args], cwd, binary, stdin)


def write_json(path, data):
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False)
    for attempt in range(40):  # on Windows the replace fails while a reader has the file open
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == 39:
                raise
            time.sleep(0.05)


def read_json(path):
    for attempt in range(20):  # a reader may meet the file while it is being replaced
        try:
            with open(path, encoding="utf-8") as handle:
                return json.load(handle)
        except (PermissionError, ValueError):
            if attempt == 19:
                raise
            time.sleep(0.05)


def rel_to_os(root, rel):
    return os.path.join(root, *rel.split("/"))


def force_remove(path):
    def on_error(func, target, _info):
        try:
            os.chmod(target, 0o700)
            func(target)
        except OSError:
            pass

    shutil.rmtree(path, onerror=on_error)


# --------------------------------------------------------------------------- claude


def claude_argv():
    """The command that runs `claude`, or None when there is none."""
    override = os.environ.get("SPECKIT_COMPANION_CLAUDE", "").strip()
    if override.startswith("["):
        try:
            argv = json.loads(override)
            return [str(a) for a in argv] if argv else None
        except ValueError:
            return None
    if override:
        return [override]
    found = shutil.which("claude")
    return [found] if found else None


def claude(args, cwd=None, timeout=60):
    argv = claude_argv()
    if argv is None:
        return 127, "", "claude was not found"
    return run([*argv, *args], cwd, timeout=timeout)


# --------------------------------------------------------------------------- repository and exempt paths


def project_root():
    """The project folder: the current directory, which must be the top of a Git repository."""
    code, out, _ = git(["rev-parse", "--show-toplevel"], os.getcwd())
    if code != 0:
        return None, "this folder is not inside a Git repository"
    top = os.path.realpath(out.strip())
    here = os.path.realpath(os.getcwd())
    if os.path.normcase(top) != os.path.normcase(here):
        return None, "the project folder is not the top of its Git repository"
    return here, ""


def exempt_paths(root, feature_dir):
    """THE ONLY definition of what FR-013 does not count as an uncommitted change: the feature's own
    specs/<feature>/ folder, the .specify/ folder, and the files an integration manifest lists
    (.specify/integrations/*.manifest.json). Returns (folder prefixes ending in '/', exact files)."""
    prefixes = [feature_dir.strip("/").replace("\\", "/") + "/", ".specify/"]
    files = set()
    folder = os.path.join(root, ".specify", "integrations")
    if os.path.isdir(folder):
        for name in sorted(os.listdir(folder)):
            if not name.endswith(".manifest.json"):
                continue
            try:
                listed = read_json(os.path.join(folder, name)).get("files", {})
            except (OSError, ValueError, AttributeError):
                continue
            for entry in listed if isinstance(listed, list) else list(listed):
                files.add(str(entry).replace("\\", "/"))
    return prefixes, files


def is_exempt(rel, exempt):
    prefixes, files = exempt
    return rel in files or any(rel.startswith(p) for p in prefixes)


def changed_paths(cwd):
    """Every uncommitted path (tracked or not), as [(status, path)]; renames become delete + add."""
    code, out, err = git(["status", "--porcelain=v1", "-z", "--untracked-files=all"], cwd)
    if code != 0:
        raise Fail(short(f"git status failed: {err}"))
    parts = out.split("\0")
    entries, i = [], 0
    while i < len(parts):
        item = parts[i]
        i += 1
        if len(item) < 4:
            continue
        status, path = item[:2], item[3:]
        entries.append((status, path))
        if "R" in status or "C" in status:
            if i < len(parts) and parts[i]:
                entries.append(("D ", parts[i]))
            i += 1
    return entries


# --------------------------------------------------------------------------- state


def temp_root():
    return tempfile.gettempdir()


def run_dir_of(run_id):
    return os.path.join(temp_root(), f"speckit-run-{run_id}")


def load_state(run_id):
    if not RUN_ID.match(run_id or ""):
        raise Fail("invalid run id")
    path = os.path.join(run_dir_of(run_id), "state.json")
    if not os.path.isfile(path):
        raise Fail(f"unknown run id {run_id}")
    return read_json(path)


def save_state(state):
    write_json(os.path.join(state["runDir"], "state.json"), state)


def touch_watch(run_dir):
    """`wait`, `status` and `run-group` leave this mark: somebody is still following the run.
    The coordinator gives up when the mark goes stale (see coordinate), so an interrupted caller
    never leaves sessions and worktrees running for the whole timeout."""
    try:
        with open(os.path.join(run_dir, "watch"), "w", encoding="utf-8") as handle:
            handle.write(str(now()))
    except OSError:
        pass


def watch_age(run_dir):
    try:
        return time.time() - os.path.getmtime(os.path.join(run_dir, "watch"))
    except OSError:
        return 0.0


def session_name(run_id, task_id):
    return f"speckit-{run_id}-{task_id}"


# --------------------------------------------------------------------------- preflight


def cmd_preflight(args):
    root, why = project_root()
    if root is None:
        return emit({"ok": False, "reason": "no-git", "detail": short(why), "paths": [], "more": 0})
    if git(["rev-parse", "--verify", "-q", "HEAD"], root)[0] != 0:
        return emit({"ok": False, "reason": "no-git", "detail": "the repository has no commit yet", "paths": [], "more": 0})
    exempt = exempt_paths(root, args.feature_dir)
    dirty = sorted({p for _s, p in changed_paths(root) if not is_exempt(p, exempt)})
    if dirty:
        shown, more = limited(dirty)
        return emit({"ok": False, "reason": "uncommitted-changes", "detail": short("uncommitted changes outside the exempt paths would be missing from the workers' copies"), "paths": shown, "more": more})
    if claude_argv() is None or claude(["--version"], timeout=30)[0] != 0:
        return emit({"ok": False, "reason": "no-claude", "detail": "the claude command cannot be run from this shell", "paths": [], "more": 0})
    code, help_text, _ = claude(["--help"], timeout=30)
    if code != 0 or "--bg" not in help_text:
        return emit({"ok": False, "reason": "no-background-sessions", "detail": "this claude does not support --bg background sessions", "paths": [], "more": 0})
    run_id = uuid.uuid4().hex[:8]
    run_dir = run_dir_of(run_id)
    os.makedirs(run_dir)
    head = git(["rev-parse", "HEAD"], root)[1].strip()
    save_state({"runId": run_id, "runDir": run_dir, "root": root, "featureDir": args.feature_dir.strip("/"), "head": head, "workers": {}, "group": None, "groups": 0})
    emit({"ok": True, "runId": run_id, "runDir": run_dir, "maxParallel": MAX_PARALLEL})


# --------------------------------------------------------------------------- run-group (starts the coordinator)


def detached(argv, log_path):
    options = {"stdin": subprocess.DEVNULL}
    if os.name == "nt":
        # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP: a hidden console that its children share (not
        # DETACHED_PROCESS, which makes every console child open a window)
        options["creationflags"] = 0x08000000 | 0x00000200
    else:
        options["start_new_session"] = True
    with open(log_path, "ab") as log:
        return subprocess.Popen(argv, stdout=log, stderr=log, **options)


def cmd_run_group(args):
    state = load_state(args.run_id)
    group = state.get("group")
    if group and group.get("status") == "running":
        raise Fail("a group is already running for this run id")
    try:
        manifest = read_json(args.manifest)
        tasks = manifest["tasks"]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise Fail(short(f"cannot read the manifest: {error}"))
    ids = [t.get("id") for t in tasks if isinstance(t, dict)]
    if not tasks or len(ids) != len(tasks) or any(not isinstance(i, str) or not TASK_ID.match(i) for i in ids) or len(set(ids)) != len(ids):
        raise Fail("the manifest needs a non-empty list of tasks with unique ids of letters, digits, '-' or '_'")
    n = state.get("groups", 0) + 1
    manifest_copy = os.path.join(state["runDir"], f"group-{n}.manifest.json")
    write_json(manifest_copy, {**manifest, "featureDir": manifest.get("featureDir") or state["featureDir"]})
    state["groups"] = n
    state["group"] = {
        "n": n, "status": "running", "ids": ids, "maxParallel": max(1, min(MAX_PARALLEL, args.max_parallel)),
        "timeoutMinutes": args.timeout_minutes, "heartbeat": now(), "coordinatorPid": 0,
    }
    for task_id in ids:
        state["workers"][task_id] = {"id": task_id, "session": session_name(args.run_id, task_id), "state": "queued", "status": None}
    save_state(state)
    touch_watch(state["runDir"])
    proc = detached([sys.executable, os.path.abspath(__file__), "_coordinate", "--run-id", args.run_id, "--group", str(n)], os.path.join(state["runDir"], "coordinator.log"))
    state["group"]["coordinatorPid"] = proc.pid
    save_state(state)
    emit({"started": True})


# --------------------------------------------------------------------------- the coordinating process


def map_status(raw):
    text = str(raw or "").lower()
    if any(k in text for k in ("wait", "need", "input", "permission", "blocked", "approval")):
        return "needs input"
    if any(k in text for k in ("fail", "error", "stopped", "killed")):
        return "failed"
    if any(k in text for k in ("complete", "done", "finish", "exited", "ended")):
        return "done"
    if "idle" in text:
        return "idle"
    return "running"


def list_sessions():
    """{name: state} from `claude agents --json`; None when it cannot be read (then only result files count)."""
    code, out, _ = claude(["agents", "--json", "--all"], timeout=30)
    if code != 0:
        return None
    try:
        data = json.loads(out)
    except ValueError:
        return None
    return {str(a.get("name")): map_status(a.get("status")) for a in data if isinstance(a, dict)}


def build_prompt(task, worker, state, manifest, result_path):
    wt = worker["worktree"]
    feature = manifest.get("featureDir") or state["featureDir"]
    docs = [os.path.join(wt, *feature.split("/"), name) for name in ("spec.md", "plan.md", "tasks.md")]
    files = "\n".join(f"- {f}" for f in task.get("files", [])) or "- (none stated)"
    return "\n".join([
        f"# Task {task['id']}",
        "",
        "You are a worker session for ONE Spec Kit task. Do exactly this task and nothing else.",
        "",
        f"Task id: {task['id']}",
        f"Task: {task.get('text', '')}",
        "",
        "Feature documents (read-only for you):",
        *[f"- {d}" for d in docs],
        "",
        "Files you may change:",
        files,
        "",
        f"Test-first for this run: {'yes' if manifest.get('testFirst') else 'no'}",
        f"Assigned worktree: {wt}",
        f"Result file: {result_path}",
        "",
        "Rules:",
        "1. First run `git rev-parse --show-toplevel`. If its output is not the assigned worktree, write `failure: not in the assigned worktree` to the result file and stop.",
        "2. Work only inside the assigned worktree and only on this task. Do not edit tasks.md or any Spec Kit file.",
        "3. Do not commit, push, stash, or run any `git worktree` command.",
        "4. When you are done, write a single line to the result file: `success`, or `failure: <short reason>`; then end the session.",
        "",
    ])


def make_worktree(state, worker, exempt):
    """git worktree from HEAD, the working copy's uncommitted changes copied in, a baseline commit on the temp branch only."""
    root = state["root"]
    code, _, err = git(["worktree", "add", "-q", "-b", worker["branch"], worker["worktree"], state["head"]], root)
    if code != 0:
        raise Fail(short(f"git worktree add failed: {err}"))
    for status, rel in changed_paths(root):
        src, dst = rel_to_os(root, rel), rel_to_os(worker["worktree"], rel)
        if "D" in status and not os.path.exists(src):
            if os.path.isfile(dst):
                os.remove(dst)
        elif os.path.isfile(src):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
    git(["add", "-A"], worker["worktree"])
    code, _, err = git([*GIT_ID, "commit", "-q", "--allow-empty", "--no-verify", "-m", "speckit-companion baseline"], worker["worktree"])
    if code != 0:
        raise Fail(short(f"baseline commit failed: {err}"))


def launch(state, task, worker, manifest, run_dir):
    prompt_path = os.path.join(run_dir, f"{task['id']}.prompt.md")
    with open(prompt_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(build_prompt(task, worker, state, manifest, worker["resultFile"]))
    code, _, err = claude(["--bg", "--name", worker["session"], f"Read {prompt_path} and follow it exactly."], cwd=worker["worktree"])
    if code != 0:
        raise Fail(short(f"could not start the session: {err or 'claude exited with ' + str(code)}"))


def read_result(path):
    try:
        with open(path, encoding="utf-8") as handle:
            first = handle.readline().strip()
    except OSError:
        return None
    if first == "success":
        return ("success", "")
    if first.startswith("failure"):
        return ("failure", short(first[len("failure"):].lstrip(": ").strip() or "the worker reported a failure"))
    return ("failure", short(f"the worker wrote an unreadable result: {first}"))


def collect_patch(worker, exempt):
    """The worker's changes outside the exempt paths, as (patch bytes, [paths])."""
    wt = worker["worktree"]
    paths = sorted({p for _s, p in changed_paths(wt) if not is_exempt(p, exempt)})
    if not paths:
        return b"", []
    code, _, err = git(["add", "-A", "--pathspec-from-file=-", "--pathspec-file-nul"], wt, stdin="\0".join(paths).encode("utf-8"))
    if code != 0:
        raise Fail(short(f"git add failed in the worktree: {err}"))
    code, patch, err = git(["diff", "--cached", "--binary", "--no-color", "--no-ext-diff"], wt, binary=True)
    if code != 0:
        raise Fail(short(f"git diff failed in the worktree: {err}"))
    return patch, paths


def apply_patch(state, worker, patch, paths, run_dir):
    if not patch:
        return "applied", "", paths
    patch_file = os.path.join(run_dir, f"{worker['id']}.patch")
    with open(patch_file, "wb") as handle:
        handle.write(patch)
    base = ["apply", "--binary", "--whitespace=nowarn", patch_file]
    code, _, err = git(["apply", "--check", "--binary", "--whitespace=nowarn", patch_file], state["root"])
    if code != 0:
        return "conflicted", short(err.strip().splitlines()[0] if err.strip() else "the result does not apply cleanly"), paths
    code, _, err = git(base, state["root"])
    if code != 0:
        return "conflicted", short(err.strip().splitlines()[0] if err.strip() else "the result could not be applied"), paths
    return "applied", "", paths


def remove_worker(state, worker):
    """Remove one worker's worktree and branch (only what this run created). A session that is still
    shutting down can hold the folder for a moment (Windows), so removal is retried briefly."""
    root = state["root"]
    path, branch = worker.get("worktree"), worker.get("branch")
    for attempt in range(25):
        if path and os.path.isdir(path):
            git(["worktree", "remove", "--force", path], root)
            if os.path.isdir(path):
                force_remove(path)
        git(["worktree", "prune"], root)
        if branch and git(["rev-parse", "--verify", "-q", f"refs/heads/{branch}"], root)[0] == 0:
            git(["branch", "-D", branch], root)
        gone = not (path and os.path.isdir(path)) and not (branch and git(["rev-parse", "--verify", "-q", f"refs/heads/{branch}"], root)[0] == 0)
        if gone:
            return
        time.sleep(0.4)


def leftovers_of(state):
    found = []
    root = state["root"]
    for worker in state["workers"].values():
        if worker.get("worktree") and os.path.isdir(worker["worktree"]):
            found.append(f"worktree {worker['worktree']}")
        if worker.get("branch") and git(["rev-parse", "--verify", "-q", f"refs/heads/{worker['branch']}"], root)[0] == 0:
            found.append(f"branch {worker['branch']}")
    return found


def stop_sessions(state):
    for worker in state["workers"].values():
        # "worktree" is recorded before the session is launched: a cleanup that interrupts the launch
        # still stops a session that came up a moment later (stopping an unknown name is harmless).
        if worker.get("started") or worker.get("worktree"):
            claude(["stop", worker["session"]], timeout=30)


def release_log():
    """The coordinator's output goes to coordinator.log inside the run folder; on Windows the folder
    cannot be removed while this process still holds that file, so point stdout and stderr elsewhere."""
    try:
        sys.stdout.flush()
        sys.stderr.flush()
        null = os.open(os.devnull, os.O_WRONLY)
        os.dup2(null, 1)
        os.dup2(null, 2)
        os.close(null)
    except (OSError, ValueError):
        pass


def coordinate(run_id, n):
    state = load_state(run_id)
    group = state["group"]
    manifest = read_json(os.path.join(state["runDir"], f"group-{n}.manifest.json"))
    tasks = {t["id"]: t for t in manifest["tasks"]}
    ids = group["ids"]
    exempt = exempt_paths(state["root"], manifest.get("featureDir") or state["featureDir"])
    poll = env_float("SPECKIT_COMPANION_POLL_SECONDS", 1.0)
    agents_every = env_float("SPECKIT_COMPANION_AGENTS_INTERVAL", 5.0)
    idle_grace = env_float("SPECKIT_COMPANION_IDLE_GRACE_SECONDS", 120.0)
    orphan_after = env_float("SPECKIT_COMPANION_ORPHAN_SECONDS", 1800.0)
    timeout = group["timeoutMinutes"] * 60.0
    interrupted = {"flag": False}

    def on_signal(_signum, _frame):
        interrupted["flag"] = True

    for name in ("SIGINT", "SIGTERM", "SIGBREAK"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), on_signal)

    queue, running, finished = list(ids), {}, {}
    last_agents, sessions = 0.0, None

    def workers():
        return state["workers"]

    def fail(task_id, reason):
        workers()[task_id]["state"] = "failed"
        finished[task_id] = ("failure", short(reason))

    while (queue or running) and not interrupted["flag"]:
        if not os.path.isfile(os.path.join(state["runDir"], "state.json")):
            return  # the run was cleaned up or its folder removed: nothing is left to coordinate
        if watch_age(state["runDir"]) > orphan_after:
            interrupted["flag"] = True  # nobody has asked about this run for a long time: stop and clean up
            break
        group["heartbeat"] = now()
        while queue and len(running) < group["maxParallel"]:
            task_id = queue.pop(0)
            worker = workers()[task_id]
            worker.update({
                "worktree": os.path.join(state["runDir"], task_id), "branch": f"speckit-run-{run_id}-{task_id}",
                "resultFile": os.path.join(state["runDir"], f"{task_id}.result"), "started": False,
            })
            save_state(state)  # recorded before it is created, so a cleanup can always find it
            try:
                make_worktree(state, worker, exempt)
                launch(state, tasks[task_id], worker, manifest, state["runDir"])
            except Fail as error:
                fail(task_id, str(error))
                continue
            worker.update({"started": True, "state": "running", "startedAt": now()})
            running[task_id] = {"idleSince": None, "endedAt": None}
        save_state(state)
        if running and now() - last_agents >= agents_every:
            sessions, last_agents = list_sessions(), now()
        for task_id in list(running):
            worker, track = workers()[task_id], running[task_id]
            result = read_result(worker["resultFile"])
            if result is not None:
                finished[task_id] = result
                worker["state"] = "done" if result[0] == "success" else "failed"
                del running[task_id]
                continue
            if now() - worker["startedAt"] > timeout:
                claude(["stop", worker["session"]], timeout=30)
                fail(task_id, f"timed out after {group['timeoutMinutes']:g} minutes")
                del running[task_id]
                continue
            seen = None if sessions is None else sessions.get(worker["session"], "gone")
            if seen is None or (seen == "gone" and now() - worker["startedAt"] < GONE_GRACE):
                continue  # not listed yet, or the list cannot be read: only the result file and the timeout count
            if seen in ("running", "needs input"):
                worker["state"] = seen
                track["idleSince"] = track["endedAt"] = None
                continue
            worker["state"] = "running"
            if seen == "idle":
                track["idleSince"] = track["idleSince"] or now()
                ended = now() - track["idleSince"] >= idle_grace
            else:  # done, failed, stopped or gone from the list
                track["endedAt"] = track["endedAt"] or now()
                ended = now() - track["endedAt"] >= max(2 * poll, 0.5)  # a late result file still counts
            if ended:
                fail(task_id, "the session ended without a result")
                del running[task_id]
        save_state(state)
        time.sleep(poll)

    if interrupted["flag"]:
        release_log()
        stop_sessions(state)
        for worker in workers().values():
            remove_worker(state, worker)
        force_remove(state["runDir"])
        return

    results = []
    for task_id in ids:
        worker = workers()[task_id]
        outcome = finished.get(task_id, ("failure", "the task did not run"))
        entry = {"id": task_id, "status": "failed", "reason": "", "files": [], "more": 0, "session": worker["session"]}
        try:
            if outcome[0] == "success":
                patch, paths = collect_patch(worker, exempt)
                status, reason, files = apply_patch(state, worker, patch, paths, state["runDir"])
                shown, more = limited(files)
                entry.update({"status": status, "reason": reason, "files": shown, "more": more})
            else:
                entry["reason"] = outcome[1]
        except Fail as error:
            entry.update({"status": "failed", "reason": short(str(error))})
        worker["status"] = entry["status"]
        results.append(entry)
    stop_sessions(state)
    for worker in workers().values():
        if worker.get("worktree"):
            remove_worker(state, worker)
    group.update({"status": "done", "heartbeat": now()})
    write_json(os.path.join(state["runDir"], f"group-{n}.result.json"), {"done": True, "tasks": results, "leftovers": leftovers_of(state)})
    save_state(state)


# --------------------------------------------------------------------------- wait / status / cleanup


def alive(group):
    """The coordinator is alive when its heartbeat is recent."""
    return now() - group.get("heartbeat", 0) < max(120.0, 50 * env_float("SPECKIT_COMPANION_POLL_SECONDS", 1.0))


def fit(result):
    """Shorten the reasons until the line fits in OUT_MAX (R15), however many tasks there are."""
    for limit in (REASON_MAX, 80, 30, 0):
        for entry in result.get("tasks", []):
            entry["reason"] = short(entry.get("reason", ""), limit) if limit else ""
        if len(json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) <= OUT_MAX:
            break
    return result


def cmd_wait(args):
    deadline = now() + args.timeout_seconds
    last_touch = 0.0
    while True:
        state = load_state(args.run_id)
        group = state.get("group")
        if not group:
            raise Fail("no group was started for this run id")
        if now() - last_touch >= 10.0:
            touch_watch(state["runDir"])
            last_touch = now()
        result_path = os.path.join(state["runDir"], f"group-{group['n']}.result.json")
        if os.path.isfile(result_path):
            return emit(fit(read_json(result_path)))
        if group["status"] == "running" and not alive(group):
            tasks = [{"id": i, "status": "failed", "reason": "the coordinating process ended unexpectedly", "files": [], "more": 0, "session": session_name(args.run_id, i)} for i in group["ids"]]
            return emit({"done": True, "tasks": tasks, "leftovers": leftovers_of(state)})
        if now() >= deadline:
            names = [w["session"] for w in state["workers"].values() if w.get("state") == "needs input"]
            return emit({"done": False, "needsInput": names})
        time.sleep(0.1)


def cmd_status(args):
    state = load_state(args.run_id)
    touch_watch(state["runDir"])
    emit({"sessions":[{"task": w["id"], "session": w["session"], "state": w["state"]} for w in state["workers"].values()]})


def kill_process(pid):
    if not pid:
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, **no_window())
        else:
            os.kill(pid, signal.SIGTERM)
    except OSError:
        pass


def cmd_cleanup(args):
    if not RUN_ID.match(args.run_id):
        raise Fail("invalid run id")
    path = os.path.join(run_dir_of(args.run_id), "state.json")
    if not os.path.isfile(path):
        return emit({"leftovers": []})  # already cleaned up (running it twice is fine)
    state = read_json(path)
    group = state.get("group") or {}
    if group.get("status") == "running":
        kill_process(group.get("coordinatorPid"))
        time.sleep(0.3)
    stop_sessions(state)
    for worker in state["workers"].values():
        remove_worker(state, worker)
    left = leftovers_of(state)
    if not left:
        force_remove(state["runDir"])
    shown, more = limited(left)
    emit({"leftovers": shown, **({"more": more} if more else {})})


# --------------------------------------------------------------------------- entry point


class Parser(argparse.ArgumentParser):
    def error(self, message):
        emit({"error": short(message)})
        sys.exit(2)


def main(argv):
    parser = Parser(description="Implement Worktree mode helper (spec 006).")
    sub = parser.add_subparsers(dest="command", required=True, parser_class=Parser)
    p = sub.add_parser("preflight")
    p.add_argument("--feature-dir", required=True)
    p = sub.add_parser("run-group")
    p.add_argument("--run-id", required=True)
    p.add_argument("--manifest", required=True)
    p.add_argument("--max-parallel", type=int, default=MAX_PARALLEL)
    p.add_argument("--timeout-minutes", type=float, default=120.0)
    p = sub.add_parser("wait")
    p.add_argument("--run-id", required=True)
    p.add_argument("--timeout-seconds", type=float, default=540.0)
    p = sub.add_parser("status")
    p.add_argument("--run-id", required=True)
    p = sub.add_parser("cleanup")
    p.add_argument("--run-id", required=True)
    p = sub.add_parser("_coordinate")
    p.add_argument("--run-id", required=True)
    p.add_argument("--group", type=int, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "_coordinate":
            coordinate(args.run_id, args.group)
        else:
            {"preflight": cmd_preflight, "run-group": cmd_run_group, "wait": cmd_wait, "status": cmd_status, "cleanup": cmd_cleanup}[args.command](args)
    except Fail as error:
        emit({"error": short(str(error))})
        return 1
    except Exception as error:  # an internal error must still be one JSON line
        emit({"error": short(f"internal error: {error!r}")})
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
