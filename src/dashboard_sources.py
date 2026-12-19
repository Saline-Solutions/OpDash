"""Collect local and remote evidence for the native dashboard."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess

import desktop_remote
from queue_display import QUEUE_NAMES, queue_sources
import repository_view
import session_history
import work_register


def _settings():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "opdash"


def _delegations():
    setting = _settings() / "task-register-path"
    if not setting.is_file():
        return [], "No task register selected in OpDash."
    try:
        source = Path(setting.read_text(encoding="utf-8").strip())
        if not source.is_file() or source.stat().st_size > 4 * 1024 * 1024:
            raise ValueError("Choose a regular file up to 4 MiB")
        data = json.loads(source.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            raise ValueError("Expected a JSON array")
        for item in data:
            if not isinstance(item, dict) or not all(isinstance(item.get(key), str)
                                                     for key in ("workspace", "task", "state")):
                raise ValueError("A task entry is missing workspace, task or state")
            if any(not isinstance(item.get(key, ""), str) for key in
                   ("owner", "agent", "source", "evidence", "verified_at", "updated_at",
                    "blocker", "decision", "next", "from")):
                raise ValueError("A task detail must be text")
            if not work_register.valid_verified_at(item.get("verified_at", "")):
                raise ValueError("Invalid task verification time")
            release = item.get("release", {})
            if not isinstance(release, dict) or any(
                    key not in work_register.RELEASE_STAGES or not isinstance(value, str)
                    for key, value in release.items()):
                raise ValueError("Invalid task release stages")
        return data, f"Loaded {len(data)} entries from the selected register."
    except (OSError, ValueError, RecursionError) as error:
        return [], f"Task register unavailable: {error}"


def _repositories():
    setting = _settings() / "repositories.txt"
    try:
        return list(dict.fromkeys(line.strip() for line in setting.read_text(encoding="utf-8").splitlines()
                                  if line.strip())) if setting.exists() else []
    except (OSError, UnicodeError):
        return []


def _history(folder):
    """Show history only when the chosen directory owns its Git marker."""
    marker = folder / ".git"
    if not (marker.exists() or (folder / "HEAD").is_file() and (folder / "objects").is_dir()):
        return ""
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(LC_ALL="C", GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0")
    def read(*args):
        result = subprocess.run(["git", "--no-pager", "--git-dir", str(marker if marker.exists() else folder), *args], env=env,
                                capture_output=True, text=True, errors="replace", timeout=10, check=False)
        return result.stdout.strip() if result.returncode == 0 else ""
    try:
        branches = read("branch", "--format=%(refname:short)  %(objectname:short)")
        graph = read("log", "--all", "--graph", "--decorate", "--oneline", "-n", "60")
    except (OSError, subprocess.TimeoutExpired):
        return "History unavailable."
    return ((f"Branches\n{branches}\n" if branches else "")
            + (f"Recent commits\n{graph}" if graph else ""))


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def manual(items):
    fields = ("id", "revision", "title", "state", "evidence", "next_step", "workspace",
              "updated_at", "owner", "agent", "source", "verified_at", "blocker", "decision")
    return [dict(zip(fields, row), kind="Local work") for row in items]


def register_record(item, kind):
    # Exclude unknown extensions, including private fields and UI flags.
    fields = ("workspace", "state", "owner", "agent", "source", "evidence", "verified_at",
              "updated_at", "blocker", "decision", "release")
    row = {key: item[key] for key in fields if key in item}
    if kind == "Delegation":
        row.update(title=item["task"], next_step=item.get("next", ""), **{"from": item.get("from", "")})
    else:
        row.update(title=item["title"], next_step=item["next_step"])
    return dict(row, kind=kind)


def collect(profile, options, queue, local_history):
    """Read configured sources once without accessing GTK widgets."""
    poll = queue()
    rows, paths, sources_read, stamp = poll
    roots = sorted(set(paths.values()) | set(options.get("roots", [])),
                   key=lambda p: (-len(Path(p).parts), p))
    names = [Path(r).name for r in roots]
    labels = {r: name if name not in {"Unknown", "All workspaces", "", "Unassigned"}
              and names.count(name) == 1 else r for r, name in zip(roots, names)}

    def group(directory):
        path = Path(directory)
        return next((labels[r] for r in roots if path == Path(r) or Path(r) in path.parents), directory)

    remote = desktop_remote.transport(profile) == "ssh"
    host = profile["host"] if remote else "This computer"
    sources, records, repos = [], [], []
    def source(label, status, device="This computer"):
        sources.append(dict(label=label, status=status, device=device, checked=now()))

    for row in rows:
        rid = row["id"]
        record = dict(kind="Queue", requestId=rid, title=f"#{rid} · {row['title']}",
                      workspace=labels.get(paths.get(rid), "Unknown"),
                      state=row["status"], source=host, stale=not poll.available(rid),
                      next_step=f"Inspect #{rid} in Agent inbox.")
        if row["status"] == "done":
            record["next_step"] = f"Open Result for #{rid} in Agent inbox."
            code = row.get("exit_code")
            if type(code) is int and 0 <= code <= 255:
                record.update(exitCode=code, resultChecked=row["checked"])
        records.append(record)
    if not profile:
        source("Approval queue", "Not configured", host)
    else:
        for key in queue_sources(options):
            status = "Not checked"
            if key in sources_read:
                status = "Available" if sources_read[key] else "Unavailable"
            source(QUEUE_NAMES[key], status, host)
    tasks, message = _delegations()
    source("Delegations", message)
    for task in tasks:
        records.append(register_record(task, "Delegation"))

    for ssh in (False, True):
        label = "SSH history" if ssh else "Local history"
        device = host if ssh else "This computer"
        if ssh and not remote:
            continue
        if not (options.get("remote_history") if ssh else local_history):
            source(label, "Off", device)
            continue
        try:
            if ssh:
                script = Path(session_history.__file__).read_bytes()
                result = json.loads(desktop_remote.execute(profile, ["python3", "-"], payload=script))
            else:
                result = session_history.summary()
            entries = result["rows"]
            if not isinstance(entries, list) or len(entries) > 72:
                raise ValueError("Invalid history")
            batch = []
            for row in entries:
                fields = ("title", "workspace", "source", "updated_at", "agent", "evidence")
                if not all(isinstance(row[k], str) for k in fields):
                    raise ValueError("Invalid summary")
                workspace = group(row["workspace"]) if remote == ssh else row["workspace"]
                if ssh and workspace == row["workspace"] and workspace.startswith("/"):
                    workspace = f"{host} · {workspace}"
                batch.append(dict(kind="Session", title=row["title"], workspace=workspace,
                                  state="Recorded request", agent=row["agent"], updated_at=row["updated_at"],
                                  source=f"{device} · {row['source']}", evidence=row["evidence"]))
            source(label, f"{len(batch)} recorded requests · {result['coverage']}", device)
            records.extend(batch)
        except (OSError, ValueError, TypeError, KeyError, RecursionError, subprocess.SubprocessError):
            source(label, "Unavailable", device)

    root = options.get("agent_work_root")
    if root:
        try:
            entries, message = work_register.fetch(profile, root)
            records.extend(register_record(item, "Agent record") for item in entries)
            source("Agent register", message, host)
        except (OSError, ValueError, TypeError, KeyError, RecursionError, subprocess.SubprocessError):
            source("Agent register", "Unavailable", host)
    else:
        source("Agent register", "Not configured", host)

    for name in _repositories():
        folder = Path(name)
        try:
            if not folder.is_absolute() or not folder.is_dir():
                raise ValueError("Invalid directory")
            state, history = repository_view.describe(folder), _history(folder)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            state, history = "Inspection unavailable", ""
        repos.append(dict(path=name, state=state, history=history,
                          workspace=name if remote else group(name), checked=now()))
    source("Repositories", f"{len(repos)} selected" if repos else "None selected")
    return dict(records=records, repos=repos, sources=sources, names=list(labels.values()),
                online=poll.state == "online", queueConfigured=bool(profile), queueTime=stamp,
                queueState=poll.state, unavailable=[QUEUE_NAMES[k] for k, ok in sources_read.items() if not ok],
                collected=now())
