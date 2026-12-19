"""Native connection preferences. Drafts live only until the dialog closes."""
import json
from pathlib import Path
import threading

from gi.repository import GLib, Gtk
import desktop_core as app
from desktop_brand import brand
import desktop_remote


def stack(spacing=6):
    return Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)


def hint(parent, text):
    label = Gtk.Label(label=text, xalign=0, wrap=True, max_width_chars=54)
    label.get_style_context().add_class("dim-label")
    parent.add(label)
    return label


def group(parent, title):
    panel = Gtk.Expander(label=title)
    body = stack()
    body.set_margin_start(18)
    body.set_margin_top(6)
    panel.add(body)
    parent.add(panel)
    return panel, body


def caption(parent, text, widget):
    label = Gtk.Label(label=text, xalign=0)
    label.set_mnemonic_widget(widget)
    parent.add(label)
    parent.add(widget)


class ConnectionForm:
    def __init__(self, dialog, scroll, profile, options):
        self.dialog = dialog
        self.profile = profile
        self.options = options
        self.drafts = {}
        self.current = None
        self.entries = {}
        self.panels = {}
        self.generation = 0
        area = stack(10)
        area.set_border_width(16)
        scroll.add(area)
        self.mode = Gtk.ComboBoxText()
        self.mode.append("local", "This computer")
        self.mode.append("ssh", "Server over SSH")
        self.mode.set_active_id(desktop_remote.transport(profile) if profile else "local")
        row = Gtk.Box(spacing=12)
        row.add(Gtk.Label(label="Queue location", xalign=0, width_chars=17))
        row.pack_start(self.mode, True, True, 0)
        area.add(row)
        self.local = hint(area, "")
        self.ssh = stack()
        area.add(self.ssh)
        columns = Gtk.Box(spacing=12, homogeneous=True)
        self.ssh.add(columns)
        for key, title, example in (("host", "SSH host or alias", "lab-server or user@host"),
                                    ("user", "Queue account", "operator")):
            column = stack(4)
            columns.add(column)
            self.field(column, key, title, example)
        hint(self.ssh, "Paste user@host to fill both fields. Test SSH checks the login without saving.")
        test_row = Gtk.Box(spacing=10)
        self.ssh.add(test_row)
        self.test = Gtk.Button(label="Test SSH", valign=Gtk.Align.START)
        self.test.set_tooltip_text("Check the remote account without saving or accessing the queue.")
        self.test.connect("clicked", self.check)
        test_row.add(self.test)
        self.result = hint(test_row, "")
        area.add(Gtk.Separator())
        self.agent = Gtk.ComboBoxText()
        for key, title in (("sudo", "Script approvals only"), ("both", "Script approvals and agent requests"),
                           ("agent", "Agent requests only · no sudo required")):
            self.agent.append(key, title)
        row = Gtk.Box(spacing=12)
        row.add(Gtk.Label(label="Agent integrations", xalign=0, width_chars=17))
        row.pack_start(self.agent, True, True, 0)
        area.add(row)
        self.description = hint(area, "")
        self.setup = Gtk.Button(label="Save and set up agent tools…", halign=Gtk.Align.START)
        self.setup.connect("clicked", lambda *_: dialog.response(Gtk.ResponseType.APPLY))
        area.add(self.setup)
        area.add(Gtk.Separator())

        self.approvals, body = group(area, "Script approval paths")
        self.field(body, "backend", "sudo-inbox executable path", panel=self.approvals)
        self.field(body, "helper", "Decision helper path (optional)", panel=self.approvals)
        spaces, body = group(area, "Workspaces and activity")
        hint(body, "Leave blank for discovery or enter one absolute folder per line on the queue computer.")
        self.roots = Gtk.TextView()
        self.roots.set_wrap_mode(Gtk.WrapMode.CHAR)
        pane = Gtk.ScrolledWindow()
        pane.set_shadow_type(Gtk.ShadowType.IN)
        pane.set_size_request(-1, 74)
        pane.add(self.roots)
        caption(body, "Workspace roots", pane)
        self.roots.set_tooltip_text("Use paths on the queue computer. Roots help group requests and history by workspace.")
        self.panels["roots"] = spaces
        self.field(body, "agent_work_root", "Agent work register directory (optional)", panel=spaces)
        self.history = Gtk.CheckButton(label="Include recent request excerpts from this SSH account")
        self.privacy = hint(body, "SSH history may contain private text. Changing the host or account clears this choice.")
        body.add(self.history)
        self.releases, body = group(area, "SSH updates")
        self.field(body, "release_dir", "Release directory on SSH server", panel=self.releases)
        hint(body, "Used when the GitHub source in Updates is blank. Save before checking for updates.")
        self.diagnostics, body = group(area, "Diagnostics delivery")
        self.field(body, "diagnostics_root", "Diagnostics workspace path on SSH host", panel=self.diagnostics)
        self.field(body, "diagnostics_dir", "Diagnostics folder name", "reports", self.diagnostics)
        self.live = Gtk.CheckButton(label="Keep diagnostics live while OpDash is open")
        body.add(self.live)
        hint(body, "Send version, system and queue status to this SSH destination on startup and after connection changes.")
        self.entries["agent_work_root"].set_tooltip_text(
            "Reads task files supplied by agents. A project folder alone does not report progress.")
        self.entries["helper"].set_tooltip_text(
            "A configured helper handles all decisions. Without one, notes are for rejections only.")
        self.live.set_tooltip_text("Replaces a single report when connection state changes. This is not a heartbeat.")
        self.error = Gtk.Label(xalign=0, wrap=True, max_width_chars=56, margin_start=12, margin_end=12)
        self.error.get_style_context().add_class("error")
        dialog.get_content_area().pack_end(self.error, False, False, 4)
        self.mode.connect("changed", self.load)
        self.agent.connect("changed", self.visibility)
        for key in ("host", "user"):
            self.entries[key].connect("changed", self.reset_check)
            self.entries[key].connect("changed", lambda *_: self.history.set_active(False))
        self.entries["host"].connect("changed", self.split_address)
        # A new destination requires explicit consent, even in an existing draft.
        for key in ("host", "user", "diagnostics_root", "diagnostics_dir"):
            self.entries[key].connect("changed", lambda *_: self.live.set_active(False))
        self.entries["host"].set_tooltip_text("Paste user@host to fill both fields.")
        self.load()
        self.original = self.values()

    def field(self, parent, key, title, example="", panel=None):
        entry = Gtk.Entry(placeholder_text=example)
        self.entries[key] = entry
        self.panels[key] = panel
        caption(parent, title, entry)

    def split_address(self, entry):
        user, separator, host = entry.get_text().strip().partition("@")
        if separator and user and host and "@" not in host:
            self.entries["user"].set_text(user)
            entry.set_text(host)
            entry.set_position(-1)

    def visibility(self, *_):
        remote = self.current == "ssh"
        self.local.set_visible(not remote)
        for widget in (self.ssh, self.releases, self.diagnostics, self.history, self.privacy):
            widget.set_visible(remote)
        mode = self.agent.get_active_id()
        self.approvals.set_visible(mode != "agent")
        self.setup.set_visible(mode != "sudo")
        self.setup.set_sensitive(mode != "sudo")
        self.description.set_text({
            "sudo": "Uses sudo-inbox. Choose a mode with agent requests for questions and sign-ins.",
            "agent": "Receive questions, manual tasks and sign-ins with the OpDash agent tools.",
            "both": "Use the OpDash agent tools for requests and sudo-inbox for script approvals."
        }[mode])

    def load(self, *_):
        if self.current:
            self.drafts[self.current] = self.values()
        self.current = self.mode.get_active_id()
        local = self.current == "local"
        if self.current in self.drafts:
            roots, data = self.drafts[self.current]
        else:
            if self.profile and desktop_remote.transport(self.profile) == self.current:
                target = self.profile
            else:
                target = desktop_remote.local_profile("/usr/local/bin/sudo-inbox") if local else app.profile()
            saved = self.options.get(json.dumps(target, sort_keys=True), {})
            roots = saved.get("roots", [])
            data = dict(backend="/usr/local/bin/sudo-inbox", release_dir="releases/" + brand()[1],
                        diagnostics_dir="reports")
            data.update(target)
            data.update(saved)
        if local:
            self.local.set_text("Queue account · " + data["user"])
        for key, entry in self.entries.items():
            entry.set_text(data.get(key, ""))
        self.roots.get_buffer().set_text("\n".join(roots))
        if not self.agent.set_active_id(data.get("agent_mode", "sudo")):
            self.agent.set_active_id("sudo")
        self.live.set_active(not local and bool(data.get("live_reports_enabled")))
        self.history.set_active(not local and bool(data.get("remote_history")))
        self.reset_check()
        self.visibility()

    def values(self):
        buf = self.roots.get_buffer()
        roots = [s.strip() for s in buf.get_text(*buf.get_bounds(), True).splitlines() if s.strip()]
        data = {k: e.get_text().strip() for k, e in self.entries.items()}
        data.update(transport=self.current, agent_mode=self.agent.get_active_id(),
                    remote_history=self.history.get_active(), live_reports_enabled=self.live.get_active())
        return roots, data

    def reset_check(self, *_):
        self.generation += 1
        self.result.set_text("Use a trusted OpenSSH host with key-based login.")
        self.error.hide()
        self.result.get_style_context().add_class("dim-label")

    def check(self, *_):
        self.result.get_style_context().remove_class("dim-label")
        _, data = self.values()
        try:
            target = app.ssh_target(data)
        except ValueError as exc:
            self.result.set_text(str(exc))
            return
        self.test.set_sensitive(False)
        self.result.set_text("Checking SSH login…")
        generation = self.generation

        def finish(message):
            if self.dialog.get_visible():
                self.test.set_sensitive(True)
                if generation == self.generation:
                    self.result.set_text(message)
            return False

        def run():
            try:
                message = desktop_remote.test_ssh(target)
            except Exception as exc:
                message = str(exc)
            GLib.idle_add(finish, message)
        threading.Thread(target=run, daemon=True).start()

    def valid(self, roots, data):
        key = "backend"
        try:
            if data["transport"] == "ssh":
                key = "host"
                app.ssh_target(data)
                key = "backend"
                app.validate_connection(data)
            else:
                desktop_remote.local_profile(data["backend"])
            for key in ("roots", "helper", "agent_work_root", "diagnostics_root"):
                paths = roots if key == "roots" else [data[key]]
                if any(path and not Path(path).is_absolute() for path in paths):
                    raise ValueError("Use absolute paths on the queue computer.")
            if data["live_reports_enabled"] and not data["diagnostics_root"]:
                raise ValueError("Set a workspace path before enabling live diagnostics.")
            key = "diagnostics_dir"
            desktop_remote.validate_folder_name(data[key])
        except ValueError as exc:
            if key == "host" and "account" in str(exc):
                key = "user"
            if self.panels[key]:
                self.panels[key].set_expanded(True)
            widget = self.roots if key == "roots" else self.entries[key]
            self.error.set_text(str(exc))
            self.error.show()
            widget.grab_focus()
            return False
        return True
