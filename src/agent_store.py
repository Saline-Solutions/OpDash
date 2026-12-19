"""Per-account requests for the native operator. Also runs on a queue host over SSH."""
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import unicodedata


KINDS = ("question", "manual", "authentication", "github-login")


def checked(value, limit, multiline=False, optional=False):
    if not isinstance(value, str) or len(value) > limit or (not optional and not value.strip()):
        raise ValueError(f"Enter text up to {limit} characters.")
    for char in value:
        if multiline and char in "\n\t":
            continue
        if unicodedata.category(char) in ("Cc", "Cf", "Cs", "Zl", "Zp"):
            raise ValueError("Unsupported control character.")
    return value.strip()


def database():
    root = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "opdash"
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(root / "requests.sqlite3")
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS requests (
        id TEXT PRIMARY KEY, kind TEXT, title TEXT, detail TEXT, workspace TEXT,
        created TEXT, status TEXT DEFAULT 'pending', reply TEXT DEFAULT '')""")
    return db


def fingerprint(item):
    return hashlib.sha256(json.dumps(item, sort_keys=True).encode()).hexdigest()


SCRIPT_NAME = re.compile(r"[a-zA-Z0-9_][a-zA-Z0-9_-]{0,95}[.]sh")
SCRIPT_BATCH = 4


def script_digest(filename, workspace, source):
    if not isinstance(filename, str) or not SCRIPT_NAME.fullmatch(filename):
        raise ValueError("Use a simple .sh filename containing letters, numbers, underscores or hyphens.")
    checked(workspace, 4096)
    if not workspace.startswith("/"):
        raise ValueError("Expected an absolute workspace path.")
    checked(source, 131072, multiline=True)
    content = source.encode("utf-8")
    if len(content) > 131072:
        raise ValueError("Scripts must fit in 128 KiB.")
    return fingerprint([filename, workspace, source])


def script_database():
    db = database()
    db.execute("""CREATE TABLE IF NOT EXISTS published_scripts (
        seq INTEGER PRIMARY KEY AUTOINCREMENT, filename TEXT, workspace TEXT,
        source TEXT, digest TEXT, UNIQUE(workspace, filename))""")
    db.execute("CREATE TABLE IF NOT EXISTS script_stream (id TEXT PRIMARY KEY)")
    return db


def publish(filename, source):
    """Only explicitly published files are offered to this account's workstations."""
    workspace = str(Path.cwd())
    digest = script_digest(filename, workspace, source)
    with closing(script_database()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        old = db.execute("SELECT digest FROM published_scripts WHERE workspace=? AND filename=?",
                         (workspace, filename)).fetchone()
        if not old or old["digest"] != digest:
            db.execute("INSERT OR REPLACE INTO published_scripts(filename,workspace,source,digest) VALUES(?,?,?,?)",
                       (filename, workspace, source, digest))
    return dict(status="published", filename=filename, workspace=workspace, digest=digest)


def scripts(stream="", after=0):
    with closing(script_database()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT id FROM script_stream").fetchone()
        if not row:
            db.execute("INSERT INTO script_stream VALUES(?)", (secrets.token_hex(16),))
            row = db.execute("SELECT id FROM script_stream").fetchone()
        if row["id"] != stream:
            after = 0
        rows = db.execute("SELECT * FROM published_scripts WHERE seq>? ORDER BY seq LIMIT ?",
                          (after, SCRIPT_BATCH))
        return dict(stream=row["id"], items=[dict(item) for item in rows])


def request(action, *, rid="", kind="", title="", detail="", reply="", expected=""):
    with closing(database()) as db, db:
        if action == "submit":
            if kind not in KINDS:
                raise ValueError("Unknown request kind.")
            title = checked(title, 120)
            detail = checked(detail, 4096, multiline=True)
            workspace = checked(str(Path.cwd()), 4096)
            db.execute("BEGIN IMMEDIATE")
            duplicate = db.execute("""SELECT id FROM requests WHERE kind=? AND title=? AND detail=?
                AND workspace=? AND status IN ('pending','running')""", (kind, title, detail, workspace)).fetchone()
            if duplicate:
                rid = duplicate["id"]
            else:
                rid = "A" + secrets.token_hex(5)
                db.execute("INSERT INTO requests(id,kind,title,detail,workspace,created) VALUES (?,?,?,?,?,?)",
                           (rid, kind, title, detail, workspace, datetime.now(timezone.utc).isoformat()))
        elif action == "list":
            return [dict(row) for row in db.execute("""SELECT id,kind,title,workspace,status FROM requests
                WHERE status IN ('pending','running') OR id IN
                (SELECT id FROM requests ORDER BY rowid DESC LIMIT 50) ORDER BY rowid DESC""")]
        elif action not in ("get", "start", "complete", "reject"):
            raise ValueError("Unknown operation.")
        if not isinstance(rid, str) or not re.fullmatch("A[0-9a-f]{10}", rid):
            raise ValueError("Invalid agent request ID.")
        if action in ("start", "complete", "reject"):
            db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM requests WHERE id=?", (rid,)).fetchone()
        if not row:
            raise ValueError("Unknown request.")
        item = dict(row)
        if action in ("get", "submit"):
            return item
        if fingerprint(item) != expected or item["status"] not in ("pending", "running"):
            raise ValueError("Request changed. Refresh and review again.")
        if action == "start" and (item["kind"] != "github-login" or item["status"] != "pending"):
            raise ValueError("This sign-in cannot be started again.")
        reply = checked(reply, 2000, multiline=True, optional=action != "complete" or item["kind"] != "question")
        status = {"start": "running", "complete": "completed", "reject": "rejected"}[action]
        db.execute("UPDATE requests SET status=?,reply=? WHERE id=?", (status, reply, rid))
        return dict(item, status=status, reply=reply)


if __name__ == "__main__":
    import sys
    os.umask(0o077)
    try:
        args = json.load(sys.stdin)
        if args.get("action") == "scripts":
            args.pop("action")
            print(json.dumps(scripts(**args)))
        else:
            print(json.dumps(request(**args)))
    except (ValueError, OSError, sqlite3.Error) as exc:
        sys.exit(str(exc))
