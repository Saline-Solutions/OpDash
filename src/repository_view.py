"""Inspect an operator-selected worktree without refreshing its index."""
import os
from pathlib import Path
import subprocess

def describe(folder):
    marker = folder / ".git"
    if not os.path.lexists(marker):
        if not ((folder / "HEAD").is_file() and (folder / "objects").is_dir()):
            return "Not a repository"
        gitdir = folder
    else:
        if marker.is_dir() and not any(marker.iterdir()):
            return "Not a repository · empty .git directory"
        if marker.is_file() and marker.stat().st_size == 0:
            return "Not a repository · empty .git file"
        gitdir = marker

    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(LC_ALL="C", GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0")
    command = ["git", "--no-pager", "-c", "core.fsmonitor=false", "-c",
               "core.untrackedCache=false", "--git-dir", str(gitdir)]
    if marker == gitdir:
        command.extend(["--work-tree", str(folder)])

    def git(*args):
        return subprocess.run([*command, *args], cwd=folder, env=env, capture_output=True,
                              timeout=20, check=False)

    branch = git("symbolic-ref", "--quiet", "--short", "HEAD")
    head = git("rev-parse", "--verify", "--short", "HEAD")
    location = " · ".join(r.stdout.decode(errors="replace").strip()
                          for r in (branch, head) if r.returncode == 0)
    if marker != gitdir:
        bare = git("rev-parse", "--is-bare-repository")
        if bare.returncode == 0 and location:
            kind = "Bare repository" if bare.stdout.strip() == b"true" else "Git metadata directory"
            return f"{kind} · {location}"

    result = git("status", "--porcelain=v1", "-z", "--untracked-files=all",
                 "--ignore-submodules=none", "--no-renames")
    if result.returncode:
        detail = result.stderr.decode(errors="replace").strip()
        return f"Repository inspection failed · {detail}"
    records = [entry[:2] for entry in result.stdout.split(b"\0") if entry]
    conflicts = {b"DD", b"AU", b"UD", b"UA", b"DU", b"AA", b"UU"}
    ordinary = [code for code in records if code not in conflicts]
    staged = sum(code[:1] not in (b" ", b"?") for code in ordinary)
    modified = sum(code[1:] not in (b" ", b"?") for code in ordinary)
    untracked = records.count(b"??")
    return (f"{location or 'Unknown HEAD'} · {'Changes' if records else 'Clean'}\n"
            f"Staged {staged}    Modified {modified}    Untracked {untracked}    Conflicts {len(records) - len(ordinary)}")


def page(parent):
    from concurrent.futures import ThreadPoolExecutor
    from gi.repository import Gio, GLib, Gtk

    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    settings = Path(GLib.get_user_config_dir()) / "opdash" / "repositories.txt"
    paths = Gtk.TextView(wrap_mode=Gtk.WrapMode.NONE)
    box.pack_start(Gtk.Label(label="Repository directories (one absolute path per line)", xalign=0),
                   False, False, 0)
    editor = Gtk.ScrolledWindow()
    editor.set_min_content_height(80)
    editor.add(paths)
    box.pack_start(editor, False, False, 0)
    button = Gtk.Button(label="Save and inspect")
    box.pack_start(button, False, False, 0)
    output = Gtk.TextView(editable=False, wrap_mode=Gtk.WrapMode.WORD_CHAR)
    scroll = Gtk.ScrolledWindow()
    scroll.add(output)
    box.pack_start(scroll, True, True, 0)
    pool = ThreadPoolExecutor(max_workers=1)
    box.connect("destroy", lambda *_: pool.shutdown(wait=False, cancel_futures=True))

    def display(message):
        if box.get_parent() is not None:
            output.get_buffer().set_text(message)
            button.set_sensitive(True)
        return False

    def inspect(names):
        rows = []
        for name in names:
            folder = Path(name)
            try:
                state = describe(folder) if folder.is_absolute() and folder.is_dir() else "Directory unavailable or path is relative"
            except (OSError, subprocess.TimeoutExpired) as error:
                state = str(error)
            rows.append(f"{name}\n{state}")
        GLib.idle_add(display, "\n\n".join(rows) or "No directories configured.")

    def refresh(save):
        buf = paths.get_buffer()
        raw = buf.get_text(*buf.get_bounds(), True)
        if save:
            try:
                settings.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                Gio.File.new_for_path(str(settings)).replace_contents(
                    raw.encode(), None, False, Gio.FileCreateFlags.PRIVATE, None)
            except (OSError, GLib.Error) as error:
                output.get_buffer().set_text(str(error))
                return
        button.set_sensitive(False)
        output.get_buffer().set_text("Inspecting directories…")
        pool.submit(inspect, list(dict.fromkeys(name for name in raw.splitlines() if name)))

    button.connect("clicked", lambda *_: refresh(True))
    try:
        paths.get_buffer().set_text(settings.read_text() if settings.exists() else "")
        refresh(False)
    except (OSError, UnicodeError) as error:
        output.get_buffer().set_text(str(error))
    return box
