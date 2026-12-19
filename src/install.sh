#!/bin/sh
set -eu
cd "$(dirname "$0")"
data=${XDG_DATA_HOME:-"$HOME/.local/share"}
case "$data" in /*) ;; *) data="$HOME/.local/share" ;; esac
legacy="$data/operator-inbox"
dest="$data/opdash/app"
bin="$HOME/.local/bin"
case "${1:-}" in
    ""|--agent-only) ;;
    *) echo "Usage: ./install.sh [--agent-only]" >&2; exit 2 ;;
esac
mkdir -p "$bin" "$data"
if [ -L "$data/opdash" ]; then
    echo "Check the OpDash data directory for symbolic links." >&2
    exit 1
fi
mkdir -p -m 700 "$data/opdash"
exec 9>"$data/.opdash-install.lock"
flock -n 9 || { printf '%s\n' "Another OpDash installation is running." >&2; exit 1; }
stage=$(mktemp -d "$data/opdash/.install.XXXXXX")
trap 'rm -rf -- "$stage"' EXIT
trap 'exit 1' HUP INT TERM
if [ -e "$dest" ] || [ -L "$dest" ]; then
    if [ ! -d "$dest" ] || [ -L "$dest" ]; then
        printf '%s\n' "The OpDash installation path must be a regular directory." >&2
        exit 1
    fi
    cp -a "$dest/." "$stage"
fi
for file in agent_store.py opdash_agent.py opdash-skill.md; do
    install -m 644 "$file" "$stage/$file"
done
if [ "${1:-}" = "--agent-only" ]; then
    if [ -f "$dest/gnome_inbox.py" ] || [ -f "$legacy/gnome_inbox.py" ]; then
        echo "Use the full installer to update an existing desktop." >&2
        exit 1
    fi
else
mkdir -p "$data/applications"
slug=$(python3 desktop_brand.py)
previous_slug=
if [ -f "$dest/desktop_brand.py" ]; then
    previous_slug=$(python3 "$dest/desktop_brand.py")
elif [ -f "$legacy/desktop_brand.py" ]; then
    previous_slug=$(python3 "$legacy/desktop_brand.py")
fi
for file in desktop_help.py user-guide.md desktop_terminal.py desktop_agents.py desktop_brand.py desktop-brand.json desktop_update.py desktop_remote.py desktop_connection.py desktop_folders.py desktop_dashboard.py native_dashboard.py dashboard_sources.py repository_view.py session_history.py work_register.py desktop_task.py work_state.py desktop_core.py gnome_inbox.py queue_display.py catalog.py storage.py README.md LICENSE; do
    install -m 644 "$file" "$stage/$file"
done
# The stage may contain files copied from a previous desktop release.
rm -f "$stage/app.py" "$stage/index.html" "$stage/style.css" "$stage/app.js"
rm -f "$stage/browser_dashboard.py" "$stage/dashboard_server.py" "$stage/dashboard.js" "$stage/dashboard.css"
# Remove the withdrawn request helper from older OpDash installations.
rm -f "$stage/information_requests.py" "$stage"/__pycache__/*.pyc
# Remove guides formerly bundled with the native Work state tab.
rm -f "$stage/homeserver-agent-work.html" "$stage/homeserver-agent-work.pdf"
# Import client records on first launch, after the previous client has closed.
install -m 755 desktop-launcher "$bin/$slug"
fi
install -m 755 opdash-agent "$bin/opdash-agent"
# Commit the complete application payload after staging its files and launchers.
if [ "${1:-}" != "--agent-only" ] && [ -f VERSION ]; then
    install -m 644 VERSION "$stage/VERSION"
fi
python3 - "$stage" "$dest" "$bin" "$data" "${1:-}" <<'PYINSTALL'
import ctypes
import os
import sys
import hashlib
from pathlib import Path

stage, dest = (os.fsencode(value) for value in sys.argv[1:3])
launchers, data = map(Path, sys.argv[3:5])
desktop = sys.argv[5] != "--agent-only"


def entry(launcher, name):
    binary = launchers / launcher
    cmd = str(binary).replace('\\', '\\\\').replace('"', '\\"').replace('$', '\\$').replace('`', '\\`').replace('%', '%%')
    cmd = cmd.replace('\\', '\\\\')
    return f'[Desktop Entry]\nType=Application\nName={name}\nExec="{cmd}"\nTerminal=false\nCategories=System;\n'


if desktop:
    from desktop_brand import brand
    name, slug = brand()
    (data / "applications" / (slug + ".desktop")).write_text(entry(slug, name))
    upgrading = (Path(sys.argv[2], "app.py").is_file() or
                 (data / "operator-inbox/app.py").is_file())


if not os.path.exists(dest):
    os.rename(stage, dest)
else:
    # Linux renameat2 exchanges two directories on the same filesystem atomically.
    rename = ctypes.CDLL(None, use_errno=True).renameat2
    rename.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
    at_fdcwd, rename_exchange = -100, 2
    if rename(at_fdcwd, stage, at_fdcwd, dest, rename_exchange):
        error = ctypes.get_errno()
        raise OSError(error, os.strerror(error), os.fsdecode(dest))
# Retire only exact matches from an earlier desktop package after a successful exchange.
if desktop and upgrading:
    launch = launchers / "operator-inbox"
    shortcut = data / "applications/operator-inbox.desktop"
    expected = entry("operator-inbox", "Operator Inbox").encode()
    known = {
        "378c6ec32321a1bf864a77890db3e4bfe3f9acf40c04cba684798796673ab551",
        "9f5461b0b93a7ad453108b63c498a56974fde3395fc10ac097a7338d7be1e640",
    }
    try:
        if launch.is_file() and not launch.is_symlink() and launch.stat().st_size < 4096:
            if hashlib.sha256(launch.read_bytes()).hexdigest() in known:
                launch.unlink()
        if (shortcut.is_file() and not shortcut.is_symlink() and shortcut.stat().st_size == len(expected)
                and shortcut.read_bytes() == expected):
            shortcut.unlink()
    except OSError as exc:
        print(f"OpDash installed. Check the previous launcher manually. {exc}", file=sys.stderr)
PYINSTALL
if [ "${1:-}" != "--agent-only" ]; then
# Keep older desktop IDs launchable for pinned shortcuts, hidden from Activities.
for old in gnome-sudo-inbox "$previous_slug"; do
    if [ -n "$old" ] && [ "$old" != "$slug" ] && [ -f "$data/applications/$old.desktop" ]; then
        sed '/^Name=/a NoDisplay=true' "$data/applications/$slug.desktop" > "$data/applications/$old.desktop" || echo "Check the pinned shortcut for $old." >&2
    fi
done
fi
