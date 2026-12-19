"""Native queue connections and integrations for local and SSH profiles."""
import base64
import json
import os
import pwd
import re
import stat
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

import desktop_core as app


LOCAL_PROFILE = app.catalog.CONFIG / "desktop-local.json"


def local_profile(backend):
    if not Path(backend).is_absolute():
        raise ValueError("Enter the absolute path to the sudo-inbox executable.")
    return dict(transport="local", host="This computer", user=pwd.getpwuid(os.getuid()).pw_name,
                backend=backend)


def transport(connection):
    """Legacy SSH profiles omit transport. Leave persisted preference keys intact."""
    return connection.get("transport", "ssh") if connection else "unset"


def profile():
    try:
        backend = json.loads(LOCAL_PROFILE.read_text())["backend"]
    except FileNotFoundError:
        return app.profile()
    return local_profile(backend)


def test_ssh(target):
    connection = app.ssh_target(target)
    command = app.queue_command(connection, ["id", "-un"])
    try:
        result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=12)
    except subprocess.TimeoutExpired:
        return "SSH timed out. Check the host and network."
    except FileNotFoundError:
        return "OpenSSH client unavailable. Install it to test SSH."
    if result.returncode:
        error = result.stderr.lower()
        if b"host key" in error or b"host identification" in error:
            return "Host key unverified or changed. Verify its fingerprint before connecting."
        if b"permission denied" in error:
            return "Login denied. Check the queue account and SSH key."
        return "SSH failed. Check the alias, network and OpenSSH configuration."
    if result.stdout.strip() != connection["user"].encode():
        return "SSH connected but the queue account could not be verified."
    return f'SSH login verified for {connection["user"]}@{connection["host"]}.'


def save(data):
    if data["transport"] == "local":
        current = local_profile(data["backend"])
        with tempfile.NamedTemporaryFile(mode="w", dir=LOCAL_PROFILE.parent, delete=False) as out:
            json.dump({"backend": current["backend"]}, out)
        os.replace(out.name, LOCAL_PROFILE)
        return current
    current = app.save(data)
    LOCAL_PROFILE.unlink(missing_ok=True)
    return current


def queue(action, data):
    return app.remote(action, data, current_profile=profile)


def execute(connection, arguments, *, payload=None, interactive=None, binary=False):
    if not connection or connection != profile():
        raise ValueError("Connection settings changed. Refresh the inbox.")
    command = app.queue_command(connection, arguments, interactive=bool(interactive))
    if interactive:
        return interactive(command)
    result = subprocess.run(command, input=payload, capture_output=True, timeout=45)
    if result.returncode:
        raise ValueError(result.stderr.decode(errors="replace").strip() or "Queue host operation failed.")
    return result.stdout if binary else result.stdout.decode()


# Resolve HOME on the queue computer. Ask the installed launcher for its
# advertised capabilities using stdio, without making any tools/call request.
AGENT_PROBE = """import json, os, sys
path = os.path.expanduser('~/.local/bin/opdash-agent')
if not os.path.isfile(path) or not os.access(path, os.X_OK):
    sys.exit('Agent helper missing or not executable. Install the verified OpDash tools for this account.')
print(json.dumps(path), flush=True)
os.execv(path, [path, 'mcp'])
"""


def agent_configuration(connection):
    messages = [
        dict(jsonrpc="2.0", id=1, method="initialize",
             params=dict(protocolVersion="2025-06-18", capabilities={},
                         clientInfo=dict(name="OpDash", version="1"))),
        dict(jsonrpc="2.0", method="notifications/initialized"),
        dict(jsonrpc="2.0", id=2, method="tools/list"),
    ]
    payload = "".join(json.dumps(item) + "\n" for item in messages).encode()
    output = execute(connection, ["python3", "-I", "-c", AGENT_PROBE], payload=payload)
    try:
        path, hello, reply = map(json.loads, output.splitlines())
        if (not isinstance(path, str) or not Path(path).is_absolute()
                or not path.endswith("/.local/bin/opdash-agent")
                or hello["id"] != 1 or hello["result"]["serverInfo"]["name"] != "opdash"
                or reply["id"] != 2):
            raise ValueError
        names = {tool["name"] for tool in reply["result"]["tools"]}
    except (ValueError, TypeError, KeyError) as exc:
        raise ValueError("Unexpected helper response. Check the account and installed OpDash version.") from exc
    missing = {"opdash_request", "opdash_result", "opdash_script"} - names
    if missing:
        raise ValueError("Update the agent tools on the queue computer. Missing " + ", ".join(sorted(missing)))
    return json.dumps({"mcpServers": {"opdash": {"command": path, "args": ["mcp"]}}}, indent=2)


# Resolve request working directories on the remote machine. With the default
# layout a workspace is the first directory under the queue account's home.
ORIGINS = """
import json, os, sys
from pathlib import Path
home = Path.home()
roots = [Path(p) for p in json.loads(sys.argv[1])]
entries = Path(os.environ.get("XDG_STATE_HOME") or home / ".local/state") / "sudo-inbox/entries"
result = {}
for rid in sys.argv[2:]:
    try:
        cwd = Path((entries / rid / "cwd").read_text().strip()).resolve(strict=True)
        matches = [p for p in roots if p == cwd or p in cwd.parents]
        if matches:
            result[rid] = str(max(matches, key=lambda p: len(p.parts)))
        elif not roots:
            part = cwd.relative_to(home).parts[0]
            if not part.startswith("."):
                result[rid] = str(home / part)
    except (ValueError, OSError, IndexError):
        pass
print(json.dumps(result))
"""


def origins(profile, roots, rows):
    if not rows:
        return {}
    return json.loads(execute(profile, ["python3", "-c", ORIGINS, json.dumps(roots),
                                    *(row["id"] for row in rows)]))


DISCOVER = """
import json, os
from pathlib import Path
roots = []
for top in Path.home().iterdir():
    if top.name.startswith(".") or top.is_symlink() or not top.is_dir():
        continue
    for current, dirs, files in os.walk(top):
        if ".git" in dirs or ".git" in files:
            roots.append(str(top))
            break
        dirs[:] = [name for name in dirs if not name.startswith(".")
                   and name not in {"node_modules", "venv", "__pycache__"}]
print(json.dumps(roots))
"""


def destinations(profile):
    return json.loads(execute(profile, ["python3", "-c", DISCOVER]))


def decision(profile, rid, yes, note, helper, launch=None):
    if not re.fullmatch(r"[0-9]+", rid):
        raise ValueError("Invalid request number.")
    if yes and launch is None:
        raise ValueError("Approval needs an interactive review window.")
    if helper:
        encoded = base64.b64encode(note.encode()).decode()
        return execute(profile, [helper, "decide", rid, "yes" if yes else "no", encoded], interactive=launch if yes else None)
    if yes and note:
        raise ValueError("Set a decision helper in Connection settings to append approval messages.")
    if yes:
        return execute(profile, [profile["backend"], "run", rid], interactive=launch)
    return queue("reject", dict(profile=profile, id=rid, reason=note))


UPLOAD = """
import os, sys, tempfile
from pathlib import Path
root = Path(sys.argv[1]).resolve(strict=True)
name = sys.argv[4]
mode = sys.argv[5]
parts = name.split("/")
if any(part in {"", ".", ".."} for part in parts) or chr(92) in name:
    raise ValueError("Invalid destination path.")
if mode not in {"unique", "replace"}:
    raise ValueError("Invalid upload mode.")
# Pin each directory before descending so a replaced link cannot redirect a write.
os.chdir(root)
for part in parts:
    try:
        os.mkdir(part, 0o700)
    except FileExistsError:
        if os.path.islink(part):
            sys.exit("Destination directory is a symbolic link.")
    fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fchdir(fd)
    finally:
        os.close(fd)
out = tempfile.NamedTemporaryFile(dir=".", delete=False)
tmp = Path(out.name).name
try:
    with out:
        import shutil
        shutil.copyfileobj(sys.stdin.buffer, out)
    if os.stat(tmp).st_size != int(sys.argv[3]):
        raise ValueError("Incomplete upload.")
    target = sys.argv[2]
    if mode == "replace":
        os.replace(tmp, target)
    else:
        try:
            os.link(tmp, target)
        except FileExistsError:
            sys.exit("A file with this name already exists. Choose another folder or rename the local copy.")
finally:
    Path(tmp).unlink(missing_ok=True)
"""


def validate_folder_name(name):
    if (not isinstance(name, str) or not name or name in {".", ".."}
            or "/" in name or "\\" in name or "\x00" in name):
        raise ValueError("Enter one destination folder name, without a path.")
    return name


def file_paths(options):
    """Read saved paths, including the single folder used by earlier versions."""
    if "file_paths" in options:
        return options["file_paths"]
    folder = options.get("file_dir", options.get("screenshot_dir", ""))
    return [folder] if folder else []


def parse_file_paths(lines):
    paths = {}
    for number, line in enumerate(lines, 1):
        name = line.strip()
        if not name:
            continue
        path = Path(name)
        if (not path.name or ".." in path.parts or name.startswith(("~", "//"))
                or "\\" in name or not name.isprintable()):
            raise ValueError(f"Line {number} needs a folder path without '..', '~' or backslashes.")
        paths[str(path)] = None
    return list(paths)


def file_destinations(roots, options):
    """Map each displayed destination to an existing base and folders to create."""
    paths = parse_file_paths(file_paths(options))
    relative = ["Uploads", *(name for name in paths if not Path(name).is_absolute())]
    targets = {str(Path(root) / name): (root, name) for root in roots for name in relative}
    for name in paths:
        path = Path(name)
        if path.is_absolute():
            targets.setdefault(name, (str(path.parent), path.name))
    for name in options.get("hidden_destinations", []):
        targets.pop(name, None)
    return targets


def folder_options(options):
    """Preserve per-connection destinations when saving unrelated settings."""
    return dict(file_paths=file_paths(options),
                hidden_destinations=options.get("hidden_destinations", []))


def update_folder(roots, options, name, *, remove=False):
    """Change one exact destination. Generated rows need a per-workspace exclusion."""
    path = Path(name)
    if not remove and (not path.is_absolute() or parse_file_paths([name]) != [name]):
        raise ValueError("Enter a full folder path on the destination computer.")
    paths = [item for item in parse_file_paths(file_paths(options)) if item != name]
    hidden = set(options.get("hidden_destinations", []))
    hidden.discard(name)
    generated = name in file_destinations(roots, {"file_paths": paths})
    if remove:
        hidden.add(name)
    elif not generated:
        paths.append(name)
    return dict(options, file_paths=paths, hidden_destinations=sorted(hidden))


def browser_uri(connection, folder):
    if connection.get("transport") == "local":
        return Path(folder).as_uri()
    return f"sftp://{quote(connection['user'], safe='')}@{connection['host']}{quote(str(folder))}"


def browser_folder(connection, uri, *, allow_root=False):
    """Do not reinterpret a notebook path as a folder on the SSH account."""
    if not uri or not uri.isprintable():
        raise ValueError("Choose a folder with a valid location.")
    location = urlsplit(uri)
    if location.query or location.fragment or location.password is not None:
        raise ValueError("Choose a folder without credentials, a query or a fragment.")
    if connection.get("transport") == "local":
        if location.scheme != "file" or location.netloc not in ("", "localhost"):
            raise ValueError("Choose a folder on this computer.")
    elif (location.scheme != "sftp" or location.hostname != connection["host"].lower()
          or location.port is not None
          or unquote(location.username or "") != connection["user"]):
        raise ValueError("Choose an SFTP folder on the displayed account and host, or enter its full path.")
    if allow_root and location.path == "/":
        return "/"
    name = unquote(location.path, errors="strict").rstrip("/")
    if not Path(name).is_absolute() or parse_file_paths([name]) != [name]:
        raise ValueError("Choose a folder below the filesystem root.")
    return name


def upload(profile, root, path, directory, *, replace=False):
    directory = validate_folder_name(directory)
    validate_folder_name(path.name)
    data = path.read_bytes()
    execute(profile, ["python3", "-c", UPLOAD, root, path.name, str(len(data)), directory,
                      "replace" if replace else "unique"], payload=data)


def file_identity(info):
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("Choose a regular local file.")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def upload_file(connection, root, path, directory, identity):
    """Stream a user-selected file to a workspace without loading it into memory."""
    if not connection or connection != profile():
        raise ValueError("Connection settings changed. Refresh the inbox.")
    if Path(directory).is_absolute() or parse_file_paths([directory]) != [directory]:
        raise ValueError("Choose a folder inside the destination root.")
    validate_folder_name(path.name)
    # A replacement FIFO must not stall the worker while it checks the selected file.
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK), "rb") as source:
        info = os.fstat(source.fileno())
        if file_identity(info) != identity:
            raise ValueError("The selected file changed. Choose it again.")
        command = app.queue_command(connection, ["python3", "-c", UPLOAD, root, path.name,
                                                  str(info.st_size), directory, "unique"])
        try:
            result = subprocess.run(command, stdin=source, capture_output=True, timeout=300)
        except subprocess.TimeoutExpired:
            raise ValueError("The transfer timed out.") from None
    if result.returncode:
        raise ValueError(result.stderr.decode(errors="replace").strip() or "File transfer failed.")


def ssh(profile, arguments, **kwargs):
    """SSH entry point used by release discovery and existing bootstrap scripts."""
    if profile.get("transport") == "local":
        raise ValueError("Automatic release discovery requires an SSH connection.")
    return execute(profile, arguments, **kwargs)
