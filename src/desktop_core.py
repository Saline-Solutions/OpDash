"""Native workstation connection, script catalog and reviewed task execution."""
import fcntl
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from queue_display import queue_rows
import catalog

ROOT = Path(__file__).resolve().parent
SCRIPTS = catalog.DATA/"scripts"
# Retain the historic profile and hidden-entry paths across upgrades.
PROFILE = catalog.CONFIG/"web-profile.json"


def profile():
    return json.loads(PROFILE.read_text()) if PROFILE.exists() else {}


def ssh_target(data):
    host, user = data["host"], data["user"]
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", host):
        raise ValueError("Enter an OpenSSH host alias.")
    if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*[$]?", user):
        raise ValueError("Enter the remote queue account.")
    return dict(host=host, user=user)


def validate_connection(data):
    target = ssh_target(data)
    backend = data["backend"]
    if not re.fullmatch(r"/[a-zA-Z0-9_./-]+", backend):
        raise ValueError("Enter the absolute path to the sudo-inbox executable.")
    return dict(target, backend=backend)


def save(data):
    connection = validate_connection(data)
    with tempfile.NamedTemporaryFile(mode="w", dir=PROFILE.parent, delete=False) as out:
        json.dump(connection, out)
    os.replace(out.name, PROFILE)
    return profile()


def terminal(args):
    for name, flags in [("xdg-terminal-exec", []), ("gnome-terminal", ["--"]),
                        ("x-terminal-emulator", ["-e"]), ("xterm", ["-e"])]:
        if shutil.which(name):
            subprocess.Popen([name, *flags, *args], start_new_session=True)
            return "Terminal opened."
    raise ValueError("Install xdg-terminal-exec, GNOME Terminal or xterm.")


def queue_command(profile, arguments, *, interactive=False):
    if profile.get("transport") == "local":
        return arguments
    flags = ["-tt"] if interactive else ["-o", "BatchMode=yes", "-T"]
    return ["ssh", "-S", "none", "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=8",
            "-l", profile["user"], *flags, "--", profile["host"], shlex.join(arguments)]


def remote(action, data, *, current_profile=profile):
    if action not in {"list", "show", "result", "reject", "hide"}:
        raise ValueError("Unknown queue action.")
    p = data["profile"]
    if not p or p != current_profile():
        raise ValueError("Reload your connection settings.")
    def call(args):
        result = subprocess.run(queue_command(p, [p["backend"], *args]),
                                capture_output=True, text=True, timeout=20)
        # The backend reports terminal request states through both stdout and its exit code.
        if args[0] == "result" and result.returncode in (1, 3) and result.stdout.startswith("status: "):
            return result.stdout
        if result.returncode:
            raise ValueError((result.stderr or result.stdout).strip() or "Queue command failed.")
        return result.stdout
    scope = catalog.STATE/"web-hidden"/p["host"]/p["user"]
    if p.get("transport") == "local":
        scope = catalog.STATE/"desktop-local-hidden"/p["user"]
    if action == "list":
        if not re.search(r"\b0\.2\.0\b", call(["--version"])):
            raise ValueError("This client supports sudo-inbox 0.2.0.")
        return [row for row in queue_rows(call(["list"]))
                if row["status"] not in {"done", "rejected"} or not (scope / row["id"]).exists()]
    rid = data["id"]
    if not re.fullmatch(r"[0-9]+", rid):
        raise ValueError("Invalid request number.")
    if action == "hide":
        listing = call(["list"])
        if not re.search(rf"^#{rid}\s+(done|rejected)\s", listing, re.M):
            raise ValueError("Only completed or rejected requests can be hidden.")
        scope.mkdir(parents=True, exist_ok=True)
        (scope/rid).touch()
        return "Hidden on this workstation."
    return call([action, rid] + ([data["reason"]] if action == "reject" else []))


def script_catalog():
    with catalog.database() as db:
        history = db.execute("SELECT filename,title,started,code,runs.id,path FROM runs LEFT JOIN reports ON reports.run_id=runs.id ORDER BY runs.id DESC").fetchall()
        completed = {name for name, _, _, code, _, _ in history if code == 0}
        scripts = list(catalog.deliveries(db, completed))
    for path in sorted(SCRIPTS.glob("*.sh")):
        if catalog.NAME.fullmatch(path.name) and path.is_file():
            title, kind, purpose, _ = catalog.metadata(path)
            if kind != "once" or path.name not in completed:
                scripts.append(dict(id=path.name, title=title, status=kind, purpose=purpose))
    entries = []
    for name, title, started, code, run_id, report in history:
        status = "Succeeded" if code == 0 else f"Failed ({code})"
        if code is None:
            status = "Unconfirmed"
            if catalog.NAME.fullmatch(name) or catalog.RECEIVED.fullmatch(name):
                with (catalog.STATE/(name+".lock")).open("a") as lock:
                    try:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        if name not in {e["id"] for e in entries}:
                            status = "Running"
        entries.append(dict(id=name, title=title, status=status, purpose=started, run_id=run_id, report=report))
    return dict(scripts=scripts, history=entries, folder=str(SCRIPTS))


def script_source(name, *, running=False):
    if catalog.RECEIVED.fullmatch(name):
        raw, origin = catalog.snapshot(name, running=running)
    elif catalog.NAME.fullmatch(name):
        raw, origin = (SCRIPTS/name).read_bytes(), ""
    else:
        raise ValueError("Invalid script name.")
    return raw, origin


def inspect_script(name):
    raw, origin = script_source(name)
    return dict(source=raw.decode(), digest=hashlib.sha256(raw).hexdigest(), origin=origin)


def run_script(name, digest, launch):
    raw, _ = script_source(name, running=True)
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("Script changed. Review it again.")
    with tempfile.NamedTemporaryFile(dir=catalog.STATE, delete=False) as snapshot:
        snapshot.write(raw)
    try:
        return launch([sys.executable, str(ROOT / "desktop_core.py"), "--run-dialog", name, snapshot.name])
    finally:
        Path(snapshot.name).unlink(missing_ok=True)


if __name__ == "__main__":
    os.umask(0o077)
    if len(sys.argv) != 4 or sys.argv[1] != "--run-dialog":
        raise SystemExit("Start OpDash using its desktop launcher.")
    raise SystemExit(catalog.run(sys.argv[2], sys.argv[3]))
