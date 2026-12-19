"""Agent-maintained task records shared with the workstation Work state view."""

import argparse
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import tempfile


STATES = ("Registered", "In progress", "Blocked", "Reported complete",
          "Verified complete", "Parked", "Closed")
ACTIVE = {"Registered", "In progress", "Blocked", "Reported complete"}
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}\Z")
MAX_FILES = 500
MAX_BYTES = 65536
DETAILS = ("owner", "agent", "source", "verified_at", "blocker", "decision")
RELEASE_STAGES = ("source", "candidate", "private_feed", "device_installation", "public_release")


def valid_verified_at(value):
    if not value:
        return True
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return moment.tzinfo is not None and moment.utcoffset() is not None

# Runs with the configured SSH account. Only a selected directory is read;
# agents do not need to install the OpDash client on the queue host.
REMOTE_READ = """
import json, sys
from pathlib import Path
root = Path(sys.argv[1])
if not root.is_absolute() or not root.is_dir():
    raise ValueError('Agent work register must be an existing absolute directory.')
files = sorted(p for folder in root.iterdir() if folder.is_dir() and not folder.is_symlink()
               for p in folder.glob('*.json') if p.is_file() and not p.is_symlink())
if len(files) > 500:
    raise ValueError('Agent work register has too many records.')
records = []
for path in files:
    if path.stat().st_size > 65536:
        raise ValueError('Agent work record is too large: ' + path.name)
    records.append([path.parent.name, path.stem, json.loads(path.read_text(encoding='utf-8'))])
print(json.dumps(records))
"""


def _validate(raw):
    if not isinstance(raw, list) or len(raw) > MAX_FILES:
        raise ValueError("Invalid agent work register.")
    entries = []
    for folder, stem, item in raw:
        if (not NAME.fullmatch(folder) or not NAME.fullmatch(stem)
                or not isinstance(item, dict)):
            raise ValueError("Invalid agent work record path or contents.")
        required = ("workspace", "id", "title", "state", "evidence", "next_step", "updated_at")
        if not all(isinstance(item.get(key), str) for key in required):
            raise ValueError(f"Incomplete agent work record: {folder}/{stem}.")
        if (item["workspace"] != folder or item["id"] != stem
                or not item["title"].strip() or item["state"] not in STATES):
            raise ValueError(f"Invalid agent work record: {folder}/{stem}.")
        if any(not isinstance(item.get(key, ""), str) for key in DETAILS):
            raise ValueError(f"Invalid agent work details: {folder}/{stem}.")
        if not valid_verified_at(item.get("verified_at", "")):
            raise ValueError(f"Invalid verification time: {folder}/{stem}.")
        release = item.get("release", {})
        if not isinstance(release, dict) or any(
                key not in RELEASE_STAGES or not isinstance(value, str)
                for key, value in release.items()):
            raise ValueError(f"Invalid release stages: {folder}/{stem}.")
        entries.append(item)
    return sorted(entries, key=lambda item: (item["workspace"].casefold(), item["id"]))


def load_local(root):
    root = Path(root)
    if not root.is_absolute() or not root.is_dir():
        raise ValueError("Agent work register must be an existing absolute directory.")
    paths = sorted(path for folder in root.iterdir() if folder.is_dir() and not folder.is_symlink()
                   for path in folder.glob("*.json") if path.is_file() and not path.is_symlink())
    if len(paths) > MAX_FILES:
        raise ValueError("Agent work register has too many records.")
    raw = []
    for path in paths:
        if path.stat().st_size > MAX_BYTES:
            raise ValueError(f"Agent work record is too large: {path.name}.")
        raw.append([path.parent.name, path.stem, json.loads(path.read_text(encoding="utf-8"))])
    return _validate(raw)


def fetch(profile, root):
    if not root:
        return [], "Set Agent work register directory in Connection settings."
    if not Path(root).is_absolute():
        raise ValueError("Agent work register directory must be an absolute path.")
    if profile and profile.get("transport") != "local":
        import desktop_remote
        raw = json.loads(desktop_remote.execute(profile, ["python3", "-c", REMOTE_READ, root]))
        entries = _validate(raw)
    else:
        entries = load_local(root)
    return entries, f"{len(entries)} agent work items loaded."


def _write(path, record):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     prefix=".work-", delete=False) as out:
        temporary = Path(out.name)
        os.fchmod(out.fileno(), 0o600)
        json.dump(record, out, indent=2)
        out.write("\n")
    os.replace(temporary, path)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Register agent work for OpDash.")
    parser.add_argument("--root", type=Path, required=True, help="shared register directory")
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("register", "update"):
        action = sub.add_parser(command)
        action.add_argument("--workspace", required=True)
        action.add_argument("--id", required=True)
        if command == "register":
            action.add_argument("--title", required=True)
        else:
            action.add_argument("--title")
        action.add_argument("--state", choices=STATES, default="Registered" if command == "register" else None)
        action.add_argument("--evidence")
        action.add_argument("--next-step")
        for field in DETAILS:
            action.add_argument("--" + field.replace("_", "-"))
        for stage in RELEASE_STAGES:
            action.add_argument("--" + stage.replace("_", "-") + "-status")
    args = parser.parse_args(argv)
    if not NAME.fullmatch(args.workspace) or not NAME.fullmatch(args.id):
        parser.error("Workspace and ID must be simple names using letters, digits, dot, underscore or hyphen.")
    root = args.root.expanduser().resolve()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder = root / args.workspace
    folder.mkdir(mode=0o700, exist_ok=True)
    path = folder / (args.id + ".json")
    with (folder / ("." + args.id + ".lock")).open("a") as lock:
        os.fchmod(lock.fileno(), 0o600)
        fcntl.flock(lock, fcntl.LOCK_EX)
        if args.command == "register":
            if path.exists():
                parser.error("This task ID is already registered; use update.")
            record = dict(workspace=args.workspace, id=args.id, title=args.title.strip(),
                          state=args.state, evidence=args.evidence or "", next_step=args.next_step or "")
        else:
            if not path.is_file() or path.is_symlink():
                parser.error("Task ID is not registered in this workspace.")
            record = json.loads(path.read_text(encoding="utf-8"))
            if record.get("workspace") != args.workspace or record.get("id") != args.id:
                parser.error("Task record identity does not match its path.")
            for key, value in (("title", args.title), ("state", args.state),
                               ("evidence", args.evidence), ("next_step", args.next_step)):
                if value is not None:
                    record[key] = value.strip()
        for key in DETAILS:
            value = getattr(args, key)
            if value is not None:
                record[key] = value.strip()
        release = dict(record.get("release", {}))
        for stage in RELEASE_STAGES:
            value = getattr(args, stage + "_status")
            if value is not None:
                release[stage] = value.strip()
        if release:
            record["release"] = release
        if not record["title"]:
            parser.error("Task title cannot be empty.")
        if not valid_verified_at(record.get("verified_at", "")):
            parser.error("Verification time must be ISO date and time with timezone.")
        record["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        _write(path, record)
    print(path)


if __name__ == "__main__":
    main()
