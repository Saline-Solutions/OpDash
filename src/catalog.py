"""Workstation script catalog and local execution history."""
import fcntl
import agent_store
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import storage
from storage import CONFIG, DATA, STATE

NAME = re.compile(r"[A-Za-z0-9_-]+[.]sh")


def metadata(path):
    with path.open(encoding="utf-8", errors="replace") as source:
        return headers(path, source)


def headers(path, source):
    title = path.stem.replace("-", " ").replace("_", " ").capitalize()
    kind = "tool"
    purpose = ""
    report = False
    for line in source:
        if line.strip() and not line.startswith("#"):
            break
        if line.startswith("# Title: "):
            title = line[9:].strip() or title
        if line.startswith("# Purpose: "):
            purpose = line.partition(":")[2].strip()
        if line.strip() == "# Output: report":
            report = True
        if line.strip() == "# Run: once":
            kind = "once"
    return title, kind, purpose, report


def prepare():
    storage.prepare()
    # Complete any pending split before opening either UI.
    database().close()


def database():
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(STATE / "runs.sqlite3")
    db.execute("""CREATE TABLE IF NOT EXISTS runs (
        id INTEGER PRIMARY KEY, filename TEXT, title TEXT, kind TEXT,
        started TEXT, finished TEXT, code INTEGER)""")
    db.execute("CREATE TABLE IF NOT EXISTS reports (run_id INTEGER PRIMARY KEY, path TEXT NOT NULL)")
    received = DATA / "received"
    received.mkdir(mode=0o700, parents=True, exist_ok=True)
    db.execute("ATTACH DATABASE ? AS inbox", (str(received / "scripts.sqlite3"),))
    db.execute("""CREATE TABLE IF NOT EXISTS inbox.received (
        id TEXT PRIMARY KEY, origin TEXT, workspace TEXT, filename TEXT, source TEXT,
        title TEXT, kind TEXT, purpose TEXT, active INTEGER)""")
    db.execute("""CREATE TABLE IF NOT EXISTS inbox.script_cursors (
        origin TEXT PRIMARY KEY, stream TEXT, position INTEGER)""")
    # Older releases stored snapshots and sync cursors alongside run history.
    if db.execute("SELECT 1 FROM main.sqlite_master WHERE name IN ('received','script_cursors')").fetchone():
        with db:
            db.execute("BEGIN IMMEDIATE")
            for table in ("received", "script_cursors"):
                if db.execute("SELECT 1 FROM main.sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
                    db.execute(f"INSERT INTO inbox.{table} SELECT * FROM main.{table}")
                    db.execute(f"DROP TABLE main.{table}")
    return db


def run(filename, snapshot):
    if not (NAME.fullmatch(filename) or RECEIVED.fullmatch(filename)):
        raise ValueError("Invalid script name")
    title, kind, _, produces_report = metadata(Path(snapshot))
    db = database()
    with (STATE / (filename + ".lock")).open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("This script is already running.")
            return 1
        if kind == "once" and db.execute(
            "SELECT 1 FROM runs WHERE filename=? AND code=0", (filename,)
        ).fetchone():
            print("This one-time task already completed.")
            return 1
        with db:
            row = db.execute("INSERT INTO runs(filename,title,kind,started) VALUES(?,?,?,?)",
                             (filename, title, kind, timestamp())).lastrowid
        env = os.environ.copy()
        env.pop("SUDO_INBOX_REPORT", None)
        if produces_report:
            folder = STATE / "reports"
            folder.mkdir(mode=0o700, exist_ok=True)
            fd, path = tempfile.mkstemp(prefix=f"{row}-{Path(filename).stem}-", suffix=".txt", dir=folder)
            os.close(fd)
            with db:
                db.execute("INSERT INTO reports VALUES (?,?)", (row, path))
            env["SUDO_INBOX_REPORT"] = path
        child = subprocess.Popen(["bash", "--", snapshot], env=env)
        while True:
            try:
                code = child.wait()
                break
            except KeyboardInterrupt:
                continue  # The foreground script receives the same terminal interrupt.
        if code < 0:
            code = 128 - code
        with db:
            db.execute("UPDATE runs SET code=?, finished=? WHERE id=?", (code, timestamp(), row))
        return code


def timestamp():
    return datetime.now().astimezone().isoformat(timespec="seconds")




# Received snapshots have their own namespace, separate from local files.
RECEIVED = re.compile(r"@[0-9a-f]{64}-[a-zA-Z0-9_-]{1,96}[.]sh")


def cursor(db, origin):
    return db.execute("SELECT stream,position FROM script_cursors WHERE origin=?", (origin,)).fetchone() or ("", 0)


def receive(db, origin, previous, batch):
    """Commit complete validated revisions and the per-connection cursor together."""
    stream, items = batch["stream"], batch["items"]
    if not re.fullmatch("[0-9a-f]{32}", stream) or not isinstance(items, list) or len(items) > agent_store.SCRIPT_BATCH:
        raise ValueError("Invalid script batch.")
    position = previous[1] if previous[0] == stream else 0
    if not items and previous[0] == stream:
        return 0
    with db:
        db.execute("BEGIN IMMEDIATE")
        if cursor(db, origin) != previous:
            return 0
        for item in items:
            name, workspace, source = item["filename"], item["workspace"], item["source"]
            digest = agent_store.script_digest(name, workspace, source)
            if digest != item["digest"] or type(item["seq"]) is not int or item["seq"] <= position:
                raise ValueError("Invalid script revision.")
            position = item["seq"]
            key = "@" + agent_store.fingerprint([origin, digest]) + "-" + name
            title, kind, purpose, _ = headers(Path(name), source.splitlines())
            db.execute("UPDATE received SET active=0 WHERE origin=? AND workspace=? AND filename=?",
                       (origin, workspace, name))
            db.execute("INSERT OR REPLACE INTO received VALUES(?,?,?,?,?,?,?,?,1)",
                       (key, origin, workspace, name, source, title, kind, purpose))
        db.execute("INSERT OR REPLACE INTO script_cursors VALUES(?,?,?)", (origin, stream, position))
    return len(items)


def deliveries(db, completed):
    rows = db.execute("""SELECT id,title,kind,purpose,origin,workspace,filename FROM received
                         WHERE active=1 ORDER BY rowid DESC""")
    for key, title, kind, purpose, origin, workspace, filename in rows:
        if kind == "once" and key in completed:
            continue
        location = f"From {origin} · {workspace} · {filename}"
        yield dict(id=key, title=title, status=kind, purpose="\n".join(filter(None, (location, purpose))),
                   received=True, filename=filename)


def snapshot(key, *, running=False):
    with database() as db:
        row = db.execute("SELECT source,origin,workspace,filename,active FROM received WHERE id=?", (key,)).fetchone()
    if not row:
        raise ValueError("Received script unavailable.")
    source, origin, workspace, name, active = row
    if running and not active:
        raise ValueError("This script has been replaced. Review the latest version in Scripts.")
    digest = agent_store.script_digest(name, workspace, source)
    if key != "@" + agent_store.fingerprint([origin, digest]) + "-" + name:
        raise ValueError("The cached script has changed. Sync again before review.")
    return source.encode(), f"From {origin} · {workspace} · {name}"
