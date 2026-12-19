"""Per-user OpDash paths and one-time import of earlier workstation records."""
from contextlib import closing
import fcntl
import filecmp
import hashlib
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile


def xdg(name, default):
    value = Path(os.environ.get(name, ""))
    return value if value.is_absolute() else Path.home() / default


HOME = Path.home().resolve()
WORKSPACE = Path(os.environ.get("OPDASH_WORKSPACE") or
                 os.environ.get("SUDO_INBOX_WORKSPACE") or HOME).resolve()
SCOPE = hashlib.sha256(os.fsencode(WORKSPACE)).hexdigest()[:20]
ROOT = Path("opdash") if WORKSPACE == HOME else Path("opdash/workspaces") / SCOPE
SHARE = xdg("XDG_DATA_HOME", ".local/share")
VAR = xdg("XDG_STATE_HOME", ".local/state")
DATA = SHARE / ROOT
STATE = VAR / ROOT
CONFIG = xdg("XDG_CONFIG_HOME", ".config") / ROOT


def directory(path):
    if path.is_symlink():
        raise ValueError(f"Refusing to migrate through a symbolic link: {path}")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)


def legacy(base):
    old = base / "sudo-inbox"
    scoped = old / SCOPE
    if old.is_symlink() or scoped.is_symlink():
        raise ValueError(f"Check the old storage location for symbolic links: {old}")
    # Only the default workspace may inherit an unscoped installation.
    return scoped if scoped.exists() or WORKSPACE != HOME else old


def backup_database(source, target):
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as old, \
            closing(sqlite3.connect(target)) as new:
        old.backup(new)
        if source.name == "runs.sqlite3" and new.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='reports'").fetchone():
            with new:
                for run, name in new.execute("SELECT run_id,path FROM reports").fetchall():
                    path = Path(name)
                    if path.parent in (source.parent / "reports", VAR / "sudo-inbox/reports"):
                        migrated = STATE / "reports" / path.name
                        original = source.parent / "reports" / path.name
                        if (migrated.is_file() and not migrated.is_symlink()
                                and original.is_file() and not original.is_symlink()
                                and not original.parent.is_symlink()
                                and filecmp.cmp(original, migrated, shallow=False)):
                            new.execute("UPDATE reports SET path=? WHERE run_id=?", (str(migrated), run))


def copy_once(source, target, *, database=False):
    # Leave links, sockets and device files in the old tree. Never follow them.
    if source.is_symlink() or not source.exists():
        return
    if target.is_symlink():
        raise ValueError(f"Check the OpDash destination for symbolic links: {target}")
    if source.is_dir() and not database:
        directory(target)
        for entry in source.iterdir():
            copy_once(entry, target / entry.name)
    elif source.is_file() and not target.exists():
        # Stage on the destination filesystem. A retry can safely skip complete files.
        with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
            staged = Path(tmp) / "import"
            if database:
                backup_database(source, staged)
            else:
                shutil.copyfile(source, staged)
            staged.chmod(0o600 | (source.stat().st_mode & 0o100))
            os.link(staged, target)


def check_idle(state):
    # A snapshot of an active run could let a one-time task run twice.
    for path in state.glob("*.sh.lock"):
        if path.is_symlink() or not path.is_file():
            continue
        with path.open("rb") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise ValueError("Finish scripts in the previous client before reopening OpDash.") from exc


def prepare():
    """Called before either UI reads settings, after the old application exits."""
    for folder in (DATA, STATE, CONFIG, DATA / "scripts", DATA / "received"):
        directory(folder)
    marker = STATE / ".client-import-v1"
    if marker.exists():
        return
    with (STATE / ".client-import.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if marker.exists():
            return
        data, state = legacy(SHARE), legacy(VAR)
        check_idle(state)
        copy_once(data / "scripts", DATA / "scripts")
        for name in ("web-profile.json", "desktop-options.json", "desktop-local.json"):
            copy_once(state / name, CONFIG / name)
        for name in ("reports", "web-hidden", "desktop-local-hidden"):
            copy_once(state / name, STATE / name)
        for name in ("runs.sqlite3", "work.sqlite3"):
            try:
                copy_once(state / name, STATE / name, database=True)
            except sqlite3.Error as exc:
                raise ValueError(f"Could not import {state / name}. {exc}") from exc
        marker.touch(mode=0o600, exist_ok=False)
