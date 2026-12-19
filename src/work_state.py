"""Manually maintained work items in the current workstation workspace."""
from contextlib import closing
from datetime import datetime, timezone
import sqlite3

import catalog
from work_register import valid_verified_at


STATES = ("Open", "Confirmed", "Parked", "Closed")
DETAILS = ("owner", "agent", "source", "verified_at", "blocker", "decision")


def connect():
    catalog.STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(catalog.STATE / "work.sqlite3")
    db.execute("""CREATE TABLE IF NOT EXISTS work (
        id INTEGER PRIMARY KEY, revision INTEGER NOT NULL, title TEXT NOT NULL,
        state TEXT NOT NULL, evidence TEXT NOT NULL, next_step TEXT NOT NULL)""")
    columns = {row[1] for row in db.execute("PRAGMA table_info(work)")}
    if "workspace" not in columns:
        db.execute("ALTER TABLE work ADD COLUMN workspace TEXT NOT NULL DEFAULT ''")
    if "updated_at" not in columns:
        db.execute("ALTER TABLE work ADD COLUMN updated_at TEXT NOT NULL DEFAULT ''")
    for column in DETAILS:
        if column not in columns:
            db.execute(f"ALTER TABLE work ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
    return db


def items():
    with closing(connect()) as db:
        return db.execute(
            "SELECT id, revision, title, state, evidence, next_step, workspace, updated_at, "
            "owner, agent, source, verified_at, blocker, decision "
            "FROM work ORDER BY id DESC"
        ).fetchall()


def save(title, state, evidence, next_step, previous=None, workspace="", owner="", agent="",
         source="", verified_at="", blocker="", decision=""):
    fields = (title.strip(), state, evidence.strip(), next_step.strip(), workspace.strip(),
              datetime.now(timezone.utc).isoformat(timespec="seconds"), owner.strip(), agent.strip(),
              source.strip(), verified_at.strip(), blocker.strip(), decision.strip())
    if not fields[0] or state not in STATES:
        raise ValueError("Enter a title and choose a work state.")
    with closing(connect()) as db, db:
        if previous is None:
            db.execute("INSERT INTO work (revision,title,state,evidence,next_step,workspace,updated_at,"
                       "owner,agent,source,verified_at,blocker,decision) VALUES (1,?,?,?,?,?,?,?,?,?,?,?,?)", fields)
        else:
            changed = db.execute(
                "UPDATE work SET revision=revision+1,title=?,state=?,evidence=?,next_step=?,"
                "workspace=?,updated_at=?,owner=?,agent=?,source=?,verified_at=?,blocker=?,decision=? "
                "WHERE id=? AND revision=?", fields + previous)
            if not changed.rowcount:
                raise ValueError("This item changed in another window. Refresh and edit the latest version.")


EDIT_FIELDS = {
    "title": "Title", "workspace": "Workspace", "state": "Status",
    "owner": "Owner", "agent": "Agent or assignee", "source": "Source",
    "verified_at": "Last verified (ISO date and time)", "evidence": "Evidence",
    "blocker": "Blocker", "decision": "Decision needed", "next_step": "Next action",
}
EDIT_LIMITS = dict(title=500, workspace=120, state=40, evidence=4000, next_step=4000,
                   owner=120, agent=120, source=500, verified_at=80, blocker=2000, decision=2000)


def edit(data):
    if any(not isinstance(data.get(key), str) or len(data[key]) > limit
           for key, limit in EDIT_LIMITS.items()):
        raise ValueError("Invalid work item field or length.")
    if not valid_verified_at(data["verified_at"]):
        raise ValueError("Verification time must be ISO date and time with timezone.")
    rid, revision = data.get("id"), data.get("revision")
    if not (type(rid) is int and 0 < rid < 2**63 and
            type(revision) is int and 0 < revision < 2**63):
        raise ValueError("Editing requires an existing work item and revision.")
    save(previous=(rid, revision), **{key: data[key] for key in EDIT_FIELDS})
