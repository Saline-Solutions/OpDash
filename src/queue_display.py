"""Decode human-readable sudo-inbox 0.2.0 listings and result headers."""
import re
from typing import NamedTuple


QUEUE_NAMES = {"agent": "Agent requests", "sudo": "Approval queue"}


def queue_sources(options):
    mode = options.get("agent_mode", "sudo")
    return {key: False for key in QUEUE_NAMES if mode in (key, "both")}


class QueueSnapshot(NamedTuple):
    rows: list
    paths: dict
    sources: dict
    stamp: str

    @property
    def state(self):
        if not self.sources:
            return "unknown"
        if all(self.sources.values()):
            return "online"
        return "partial" if any(self.sources.values()) else "offline"

    def available(self, rid):
        return self.sources.get("agent" if rid.startswith("A") else "sudo", False)

    def with_cached(self, previous):
        """Retain only the failed source's last seen rows. A successful empty read clears them."""
        rows = list(self.rows)
        paths = dict(self.paths)
        for row in previous.rows:
            rid = row["id"]
            if not self.available(rid):
                rows.append(row)
                if rid in previous.paths:
                    paths[rid] = previous.paths[rid]
        return self._replace(rows=rows, paths=paths)


def queue_rows(listing):
    rows = []
    for line in listing.splitlines():
        if not line.strip() or line.strip().lower() in {
            "inbox is empty.", "no entries.", "no requests."
        }:
            continue
        match = re.fullmatch(r"#(\d+)\s+(\S+)\s+(.+)", line)
        if not match:
            raise ValueError("Unrecognized queue output: " + line)
        rid, status, title = match.groups()
        rows.append(dict(id=rid, status=status, title=title))
    return sorted(rows, key=lambda row: row["status"] != "pending")


def result_exit(record):
    """Only trust the fixed backend header. Never scan script output for a status."""
    match = re.match(r"status: done\nexit_code: (0|[1-9][0-9]{0,2})\n--- output ---\n", record)
    if match and int(match[1]) <= 255:
        return int(match[1])


def carry_results(rows, previous):
    """Keep only session results that still match the same finished request."""
    known = {(r["id"], r["title"]): r for r in previous if "exit_code" in r}
    result = []
    for row in rows:
        old = known.get((row["id"], row["title"]))
        if old and row["status"] == "done":
            row = dict(row, exit_code=old["exit_code"], checked=old["checked"])
        result.append(row)
    return result


def display_status(row):
    if row["status"] != "done":
        return row["status"].capitalize()
    code = row.get("exit_code")
    if code is None:
        return "Finished · check result"
    return "Succeeded · exit 0" if code == 0 else f"Failed · exit {code}"


def result_summary(record):
    """Use only the backend header. Output and rejection reasons are free text."""
    header = record.partition("\n")[0]
    if header == "status: pending":
        return "Pending. The queue has no final result. Use Review to reject this request."
    if header == "status: running":
        return "Running. Check Result again later. Do not start a second run."
    if header == "status: interrupted (it may have run partly)":
        return "Interrupted. Check the target for partial changes before closing this request."
    if header == "status: rejected":
        return "Rejected. The queue recorded a rejection."
    code = result_exit(record)
    if code == 0:
        return "Done with exit code 0. Verify the intended effect on the target."
    if code is not None:
        return f"Failed with exit code {code}. Check the target for partial changes."
    return "Unrecognized result. Verify the queue and target before retrying."
