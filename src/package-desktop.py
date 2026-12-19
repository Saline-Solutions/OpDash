"""Build an explicitly listed, rebrandable source archive beside the chosen output."""
import argparse
import gzip
import hashlib
import json
import os
import tempfile
import io
import tarfile
from pathlib import Path

from desktop_brand import brand
from desktop_update import version_key

FILES = ("VERSION", "opdash-agent", "opdash_agent.py", "agent_store.py", "desktop_agents.py", "desktop_help.py", "user-guide.md", "desktop_terminal.py", "opdash-skill.md", "desktop_update.py", "desktop-brand.json", "desktop_brand.py", "desktop-launcher", "desktop_remote.py", "desktop_connection.py", "desktop_folders.py", "desktop_dashboard.py", "native_dashboard.py", "dashboard_sources.py", "repository_view.py", "session_history.py", "work_register.py", "desktop_task.py",
         "work_state.py", "gnome_inbox.py", "desktop_core.py", "catalog.py", "storage.py", "queue_display.py",
         "install.sh", "README.md", "LICENSE", "package-desktop.py")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version")
    parser.add_argument("output_directory", type=Path)
    args = parser.parse_args()
    version_key(args.version)
    prefix = brand()[1] + "-" + args.version
    dest = args.output_directory / (prefix + ".tar.gz")
    source = Path(__file__).resolve().parent
    with dest.open("xb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w") as archive:
            for name in FILES:
                data = ((args.version + "\n").encode() if name == "VERSION" else (source / name).read_bytes())
                info = tarfile.TarInfo(prefix + "/" + name)
                info.mode = 0o755 if name in {"install.sh", "desktop-launcher", "opdash-agent"} else 0o644
                info.size = len(data)
                archive.addfile(info, io.BytesIO(data))
    index = args.output_directory / (brand()[1] + "-latest.json")
    if not index.exists() or version_key(json.loads(index.read_text())["version"]) <= version_key(args.version):
        release = dict(product=brand()[1], version=args.version, sha256=hashlib.sha256(dest.read_bytes()).hexdigest())
        with tempfile.NamedTemporaryFile(mode="w", dir=args.output_directory, delete=False) as out:
            json.dump(release, out, indent=2)
            out.write("\n")
        os.chmod(out.name, 0o644)
        os.replace(out.name, index)
    print(dest)


if __name__ == "__main__":
    main()
