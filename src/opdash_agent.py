"""Agent CLI and newline-delimited MCP stdio server. No operator decision tools."""
import argparse
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys

from agent_store import KINDS, checked, publish, request


def backend(*args, script=None):
    path = os.environ.get("OPDASH_BACKEND", "/usr/local/bin/sudo-inbox")
    if not Path(path).is_absolute():
        raise ValueError("Set OPDASH_BACKEND to an absolute path.")
    return subprocess.run([path, *args], input=script or "", capture_output=True, text=True, timeout=30)


def submit(kind, title, detail):
    if kind != "privileged":
        return request("submit", kind=kind, title=title, detail=detail)
    title = checked(title, 120)
    if title.startswith("-"):
        raise ValueError("Start the title with text.")
    checked(detail, 120000, multiline=True)
    if len(detail.encode()) > 122880:
        raise ValueError("Script too large.")
    # Preserve the exact submitted script including here-document whitespace.
    result = backend("add", title, script=detail)
    match = re.search(r"Entry #(\d+) is waiting\.", result.stdout)
    if result.returncode or not match:
        raise ValueError("Submission unconfirmed. Check Agent inbox before resubmitting.")
    return {"id": "S" + match[1], "status": "pending"}


def result(id):
    if isinstance(id, str) and re.fullmatch(r"S[0-9]+", id):
        response = backend("result", id[1:])
        header = response.stdout.splitlines()
        if response.returncode not in (0, 1, 3) or not header or not header[0].startswith("status: "):
            raise ValueError("Result unavailable. Inspect the queue before retrying.")
        return {"id": id, "status": header[0][8:], "record": response.stdout}
    return request("get", rid=id)


def schema(fields):
    return dict(type="object", properties=fields, required=list(fields), additionalProperties=False)


TOOLS = [
    dict(name="opdash_request", description="Ask the human through OpDash. Use privileged only for a reviewed sudo script. Never include secrets.",
         inputSchema=schema(dict(kind=dict(type="string", enum=[*KINDS, "privileged"]),
                                 title=dict(type="string", maxLength=120), detail=dict(type="string")))),
    dict(name="opdash_result", description="Read the recorded operator reply or script result by returned ID.",
         inputSchema=schema(dict(id=dict(type="string")))),
    dict(name="opdash_script", description="Publish a Bash script to Scripts for review on connected workstations. Never include secrets. Use # Run: once for a one-time task.",
         inputSchema=schema(dict(filename=dict(type="string"), source=dict(type="string", maxLength=131072)))),
]
ERRORS = (ValueError, OSError, sqlite3.Error, subprocess.SubprocessError)


def invoke(name, args):
    for tool, function in zip(TOOLS, (submit, result, publish)):
        if name == tool["name"]:
            if not isinstance(args, dict) or set(args) != set(tool["inputSchema"]["required"]):
                raise ValueError("Check required arguments.")
            return function(**args)
    raise ValueError("Unknown tool.")


def mcp():
    initialized = False
    ready = False
    for line in sys.stdin:
        reply = {"jsonrpc": "2.0", "id": None}
        try:
            message = json.loads(line)
            if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
                raise ValueError("Invalid request")
            method = message["method"]
            if "id" not in message:
                if method == "notifications/initialized" and initialized:
                    ready = True
                continue
            reply["id"] = message["id"]
            params = message.get("params", {})
            if not isinstance(params, dict):
                raise ValueError("Invalid parameters")
            if method == "initialize":
                version = params.get("protocolVersion")
                if version not in ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"):
                    version = "2025-06-18"
                value = dict(protocolVersion=version, capabilities={"tools": {}},
                             serverInfo={"name": "opdash", "version": "1.0"},
                             instructions="Use opdash_request for human intervention, then check opdash_result. Publish workstation scripts with opdash_script. Never send secrets.")
                initialized, ready = True, False
            elif method == "ping":
                value = {}
            elif not ready:
                raise ValueError("Initialize first")
            elif method == "tools/list":
                value = {"tools": TOOLS}
            elif method == "tools/call":
                try:
                    data = invoke(params.get("name"), params.get("arguments"))
                    value = dict(content=[dict(type="text", text=json.dumps(data))])
                except ERRORS as exc:
                    value = dict(isError=True, content=[dict(type="text", text=str(exc))])
            else:
                reply["error"] = dict(code=-32601, message="Method not found")
            if "error" not in reply:
                reply["result"] = value
        except json.JSONDecodeError:
            reply["error"] = dict(code=-32700, message="Parse error")
        except ValueError as exc:
            reply["error"] = dict(code=-32600, message=str(exc))
        print(json.dumps(reply), flush=True)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(prog="opdash-agent")
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("request")
    add.add_argument("kind", choices=(*KINDS, "privileged"))
    add.add_argument("title")
    add.add_argument("detail", nargs="?", help="Omit to read from stdin.")
    commands.add_parser("result").add_argument("id")
    script = commands.add_parser("script", help="Publish a Bash file for operator review on connected workstations.")
    script.add_argument("file", type=Path)
    commands.add_parser("mcp")
    skill = commands.add_parser("skill", help="Print or install the portable SKILL.md instructions.")
    skill.add_argument("--install", type=Path, metavar="SKILLS_DIR",
                       help="Create opdash/SKILL.md under this directory without overwriting an existing skill.")
    args = parser.parse_args()
    try:
        if args.command == "mcp":
            return mcp()
        if args.command == "skill":
            content = Path(__file__).with_name("opdash-skill.md").read_text()
            if args.install is None:
                return print(content, end="")
            folder = args.install / "opdash"
            folder.mkdir(mode=0o700, parents=True)
            target = folder / "SKILL.md"
            with target.open("x") as output:
                output.write(content)
            return print(target)
        if args.command == "script":
            if args.file.is_symlink() or not args.file.is_file():
                raise ValueError("Choose a regular script file.")
            with args.file.open("rb") as source:
                record = publish(args.file.name, source.read(131073).decode("utf-8"))
        elif args.command == "request":
            record = submit(args.kind, args.title, args.detail if args.detail is not None else sys.stdin.read())
        else:
            record = result(args.id)
        print(json.dumps(record))
    except ERRORS as exc:
        parser.exit(1, str(exc) + "\n")


if __name__ == "__main__":
    main()
