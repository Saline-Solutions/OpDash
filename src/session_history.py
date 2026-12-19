"""Summarize recent local CLI transcripts for the private workstation dashboard."""
import heapq
import json
import os
from pathlib import Path


def summary():
    sources = (
        ("Codex", Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "sessions",
         "*/*/*/rollout-*.jsonl"),
        ("Codex", Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "archived_sessions",
         "rollout-*.jsonl"),
        ("Claude Code", Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects",
         "*/*.jsonl"),
    )
    rows = []
    scanned = skipped = 0
    for agent, root, pattern in sources:
        if not root.is_dir():
            continue
        files = ((p.stat().st_mtime, p) for p in root.glob(pattern)
                 if p.is_file() and not p.is_symlink() and root.resolve() in p.resolve().parents)
        for _, path in heapq.nlargest(24, files):
            cwd = title = stamp = plan = plan_time = ""
            try:
                with path.open("rb") as stream:
                    for line in stream:
                        try:
                            row = json.loads(line)
                        except (ValueError, RecursionError):
                            continue
                        if not isinstance(row, dict):
                            continue
                        body = row.get("payload") or {}
                        text = None
                        if agent == "Codex" and isinstance(body, dict):
                            if (row.get("type") == "response_item" and body.get("type") == "function_call"
                                    and body.get("name") == "update_plan"):
                                try:
                                    steps = json.loads(body["arguments"])["plan"]
                                    plan = next((step["step"][:180] for step in steps
                                                 if step["status"] == "in_progress"
                                                 and isinstance(step.get("step"), str)), "")
                                    plan_time = str(row.get("timestamp", ""))[:40]
                                except (TypeError, KeyError, ValueError, AttributeError):
                                    plan = ""
                            if row.get("type") == "session_meta":
                                cwd = body.get("cwd", "")
                            if row.get("type") == "event_msg" and body.get("type") == "user_message":
                                text = body.get("message")
                            if row.get("type") == "response_item" and body.get("role") == "user":
                                if not isinstance(body.get("content"), list):
                                    continue
                                parts = [part.get("text", "") for part in body["content"]
                                         if isinstance(part, dict) and part.get("type") == "input_text"]
                                text = " ".join(part for part in parts if isinstance(part, str)
                                                and not part.lstrip().startswith(("<environment_context>",
                                                                                 "# AGENTS.md instructions",
                                                                                 "<permissions instructions>")))
                        elif agent == "Claude Code":
                            cwd = row.get("cwd") or cwd
                            message = row.get("message")
                            if row.get("type") == "user" and isinstance(message, dict) and not row.get("isMeta"):
                                text = message.get("content")
                                if isinstance(text, list):
                                    text = " ".join(str(b.get("text", "")) for b in text
                                                    if isinstance(b, dict) and b.get("type") == "text"
                                                    and isinstance(b.get("text"), str))
                        if isinstance(text, str) and text.strip():
                            if text.lstrip().startswith(("<environment_context>", "# AGENTS.md instructions",
                                                         "<permissions instructions>")):
                                continue
                            plan = ""
                            title = " ".join(text.split())[:180]
                            stamp = str(row.get("timestamp", ""))[:40]
            except OSError:
                skipped += 1
                continue
            scanned += 1
            if title:
                evidence = "User message in session history"
                if plan:
                    evidence += f" · Last recorded plan step ({plan_time or 'time unknown'}): {plan}"
                rows.append(dict(title=title, workspace=str(cwd or "Unassigned"), agent=agent,
                                 state="Recorded request", source=path.name, updated_at=stamp,
                                 evidence=evidence))
    return dict(rows=rows, coverage=f"{scanned} files read, {skipped} unreadable (up to 24 per location)")


def recent_sessions():
    return summary()["rows"]


if __name__ == "__main__":
    print(json.dumps(summary()))
