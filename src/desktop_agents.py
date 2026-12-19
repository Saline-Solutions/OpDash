"""Operator-only controls for the optional per-account agent queue."""
from contextlib import closing
import json
import threading
from pathlib import Path

import agent_store
import desktop_remote
import desktop_terminal
from queue_display import queue_sources
from gi.repository import GLib, Gtk


# Resolve the installed helper in the target account's data directory.
RUN_STORE = """import os,runpy
root = os.environ.get('XDG_DATA_HOME', '')
if not os.path.isabs(root):
    root = os.path.expanduser('~/.local/share')
helper = os.path.join(root,'opdash','app','agent_store.py')
if not os.path.isfile(helper):
    helper = os.path.join(root,'operator-inbox','agent_store.py')
runpy.run_path(helper,run_name='__main__')
"""


def exchange(profile, action, **fields):
    data = json.dumps(dict(action=action, **fields)).encode()
    return json.loads(desktop_remote.execute(profile, ["python3", "-I", "-c", RUN_STORE], payload=data))


def pull_scripts(profile, origin):
    """Catch up in bounded batches without holding a local lock over SSH."""
    catalog = desktop_remote.app.catalog
    with closing(catalog.database()) as db:
        total = 0
        for _ in range(4):
            previous = catalog.cursor(db, origin)
            batch = exchange(profile, "scripts", stream=previous[0], after=previous[1])
            if profile != desktop_remote.profile():
                break
            count = catalog.receive(db, origin, previous, batch)
            total += count
            if count < agent_store.SCRIPT_BATCH:
                break
        return total


def collect(profile, options):
    mode = options.get("agent_mode", "sudo")
    rows, paths, warnings = [], {}, []
    sources = queue_sources(options)
    if mode != "sudo":
        try:
            items = exchange(profile, "list")
        except Exception as exc:
            if mode == "agent":
                raise
            warnings.append("Agent requests unavailable. Check the queue installation. " + str(exc))
        else:
            sources["agent"] = True
            for item in items:
                rid = item["id"]
                paths[rid] = item["workspace"]
                rows.append(dict(id=rid, title=f'{item["kind"].capitalize()} · {item["title"]}',
                                 status=item["status"]))
    if mode != "agent":
        try:
            scripts = desktop_remote.queue("list", {"profile": profile})
        except Exception as exc:
            if mode != "both" or warnings:
                raise
            warnings.append("Script queue unavailable. " + str(exc))
        else:
            sources["sudo"] = True
            rows.extend(scripts)
            try:
                paths.update(desktop_remote.origins(profile, options.get("roots", []), scripts))
            except Exception as exc:
                warnings.append("Workspace lookup failed. " + str(exc))
    rows.sort(key=lambda row: row["status"] not in ("pending", "running"))
    return rows, paths, " · ".join(warnings), sources


def setup(parent, profile, mode, auto_sync):
    local = desktop_remote.transport(profile) == "local"
    account = profile["user"] + (" on this computer" if local else "@" + profile["host"] + " over SSH")
    dialog = Gtk.Dialog(title="Agent integrations", transient_for=parent, modal=True)
    dialog.add_button("Close", Gtk.ResponseType.CLOSE)
    dialog.set_default_size(570, 490)
    scroll = Gtk.ScrolledWindow()
    scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    dialog.get_content_area().pack_start(scroll, True, True, 0)
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, border_width=16)
    scroll.add(box)

    def note(text):
        label = Gtk.Label(label=text, xalign=0, wrap=True, max_width_chars=58, selectable=True)
        box.add(label)
        return label

    def heading(text):
        title = note("")
        title.set_markup("<b>" + text + "</b>")

    def copy_button(label, content):
        button = Gtk.Button(label=label, halign=Gtk.Align.START)
        def copy(*_):
            clipboard = Gtk.Clipboard.get_default(dialog.get_display())
            clipboard.set_text(content(), -1)
            clipboard.store()
            button.set_label("Copied" + label[4:])
        button.connect("clicked", copy)
        return button

    heading("1   Check the queue account")
    note(account + ("  ·  Includes script approvals" if mode == "both" else "  ·  Agent requests only"))
    note("Run the agent under this account with the same storage settings. "
         "Check tools starts the helper and lists its tools without submitting a request.")
    check = Gtk.Button(label="Check tools", halign=Gtk.Align.START)
    box.add(check)
    status = note("The desktop installer includes the agent tools." if local else
                  "For a separate server, run ./install.sh --agent-only from the verified package there. "
                  "Use the full installer on a computer with OpDash installed.")
    box.add(Gtk.Separator())
    heading("2   Connect your agent")
    method = Gtk.ComboBoxText()
    method.append("skill", "Project instructions or skills")
    method.append("mcp", "MCP server (stdio)")
    method.append("cli", "Command line")
    box.add(method)
    guidance = note("")
    skill = Path(__file__).with_name("opdash-skill.md").read_text()
    config = ""
    skill_copy = copy_button("Copy skill instructions", lambda: skill)
    config_copy = copy_button("Copy MCP configuration", lambda: config)
    cli_copy = copy_button("Copy CLI help command", lambda: "~/.local/bin/opdash-agent --help")
    choices = {"skill": skill_copy, "mcp": config_copy, "cli": cli_copy}
    for button in choices.values():
        box.add(button)

    def describe(*_):
        active = method.get_active_id()
        for key, button in choices.items():
            button.set_visible(key == active)
        guidance.set_text({
            "skill": "Paste the instructions into your agent’s project rules or save them as opdash/SKILL.md "
                     "in its skills folder. Restart the agent. It needs shell access or the MCP tools.",
            "mcp": "Check tools first to get the launcher path for this account." if not config else
                   "Merge the opdash entry into your agent’s MCP settings on the queue computer. "
                   "Adapt the JSON to your host. Start in the project folder and restart the agent.",
            "cli": "Use the helper directly in a terminal or with an agent that can run shell commands. "
                   "Run the help command on the queue computer to see available commands."
        }[active])
        config_copy.set_sensitive(bool(config))

    method.connect("changed", describe)
    box.add(Gtk.Separator())
    heading("3   Try a question")
    question = '~/.local/bin/opdash-agent request question "OpDash setup" "Can you see this question?"'
    note("Run the copied command in your project on the queue computer. Keep the returned ID. "
         "In Agent inbox, choose All workspaces, select OpDash setup, then Review… and Send answer.")
    box.add(copy_button("Copy test question", lambda: question))
    note("Check your reply on the queue computer. Replace ID with the returned request ID.")
    note("~/.local/bin/opdash-agent result ID")
    note("Publish a Bash file with ~/.local/bin/opdash-agent script FILE.sh. " +
         ("Open Scripts to review it after automatic pickup." if auto_sync else
          "Auto-sync is off. Choose Scripts → Sync now to receive it."))

    def checked(value, error):
        nonlocal config
        if not dialog.get_visible():
            return False
        check.set_sensitive(True)
        if error:
            status.set_text("Check failed. " + error)
        else:
            config = value
            status.set_text("Helper ready · opdash_request, opdash_result and opdash_script are available.")
        describe()
        return False

    def start(*_):
        nonlocal config
        config = ""
        config_copy.set_label("Copy MCP configuration")
        describe()
        check.set_sensitive(False)
        status.set_text("Checking the installed helper…")
        def run():
            try:
                value = desktop_remote.agent_configuration(profile)
            except Exception as exc:
                GLib.idle_add(checked, "", str(exc))
            else:
                GLib.idle_add(checked, value, "")
        threading.Thread(target=run, daemon=True).start()

    check.connect("clicked", start)
    dialog.show_all()
    method.set_active_id("skill")
    dialog.run()
    dialog.destroy()


def request_details(item):
    """Use the same scrollable record for Inspect and Review."""
    lines = [item["title"], f'Workspace · {item["workspace"]}', f'Created · {item["created"]}',
             "", item["detail"]]
    if item["reply"]:
        lines.extend(("", "Recorded reply", item["reply"]))
    return "\n".join(lines)


def review(parent, profile, item):
    target = f"{profile['user']}@{profile['host']}"
    dialog = Gtk.Dialog(title=f"Review {item['id']} · {target}", transient_for=parent, modal=True)
    dialog.set_default_size(680, 500)
    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    dialog.add_button("Reject", Gtk.ResponseType.REJECT)
    github = item["kind"] == "github-login"
    starting = github and item["status"] == "pending"
    question = item["kind"] == "question"
    accept = dialog.add_button("Open sign-in in Terminal" if starting else
                               "Send answer" if question else "Mark complete", Gtk.ResponseType.OK)
    box = dialog.get_content_area()
    box.set_border_width(14)
    box.set_spacing(10)
    box.add(Gtk.Label(xalign=0, selectable=True, label=f"{item['kind'].upper()} · {item['status']}"))
    scroll = Gtk.ScrolledWindow()
    text = Gtk.TextView(editable=False, cursor_visible=False, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR)
    text.get_buffer().set_text(request_details(item))
    scroll.add(text)
    box.pack_start(scroll, True, True, 0)
    warning = "Treat agent text as untrusted. Never send passwords, tokens or login codes."
    if starting:
        warning += (f"\nRuns gh auth login --web for github.com as {target}. "
                    "This can save credentials on that computer, possibly in a plaintext file. "
                    "Use github.com/login/device and only the live code from GitHub CLI.")
    elif item["status"] == "running":
        warning += "\nCheck the account before recording the outcome. Rejecting cannot undo a sign-in."
    elif not question:
        warning += "\nComplete the requested step yourself before confirming."
    box.add(Gtk.Label(label=warning, xalign=0, wrap=True))
    answer = Gtk.Entry(placeholder_text="Answer" if question else "Optional note to agent", max_length=2000)
    if not starting:
        box.add(answer)
    if question:
        accept.set_sensitive(False)
        answer.connect("changed", lambda field: accept.set_sensitive(bool(field.get_text().strip())))
    dialog.show_all()
    response = dialog.run()
    reply = answer.get_text()
    dialog.destroy()
    if response == Gtk.ResponseType.REJECT:
        return "reject", reply
    if response == Gtk.ResponseType.OK:
        return ("start" if starting else "complete"), reply
    return None


def action(parent, profile, rid, label):
    target = f"{profile['user']}@{profile['host']}"

    def failed(reason):
        parent.message("Agent request unavailable", str(reason) + "\nRefresh and check the record before retrying.")
        parent.refresh()

    def saved(item):
        if item["status"] == "running":
            # No request text becomes a shell command or argument. Only the
            # operator can start this flow. Do not capture the session output.
            command = ["env", "GH_BROWSER=/bin/true", "gh", "auth", "login",
                       "--hostname", "github.com", "--git-protocol", "https", "--web"]
            parent.set_status(f"GitHub sign-in · {target} · Continue in your terminal.")
            def launch(argv):
                return desktop_terminal.run(f"GitHub sign-in · {target}", argv)
            def finished(code):
                reason = f"Terminal exited with code {code}. " if code else ""
                parent.message("Check GitHub sign-in", reason + "Verify the account, then review the running request to record the outcome.")
                parent.refresh()
            parent.background(lambda: desktop_remote.execute(profile, command, interactive=launch),
                              finished, failed)
            return
        parent.refresh()

    def opened(item):
        if parent.profile != profile or item["id"] != rid:
            return
        if label != "Review" or item["status"] not in ("pending", "running"):
            parent.message(f"{label} {rid} · {target}", request_details(item),
                           banner=f"{item['kind'].upper()} · {item['status']}")
            return
        decision = review(parent, profile, item)
        if decision:
            verb, reply = decision
            parent.background(lambda: exchange(profile, verb, rid=rid, reply=reply,
                                                expected=agent_store.fingerprint(item)), saved, failed)
    parent.background(lambda: exchange(profile, "get", rid=rid), opened, failed)
