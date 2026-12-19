"""Native operator window for the workstation queue and offline script catalog."""
import fcntl
import json
import os
import platform
import sqlite3
import subprocess
import sys
import tempfile
import threading
from datetime import datetime
from pathlib import Path

import desktop_core as app
import desktop_dashboard
import desktop_update
import desktop_remote
from desktop_brand import brand
from queue_display import QueueSnapshot, queue_sources, carry_results, display_status, result_exit, result_summary

try:
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk, Pango
except (ImportError, ValueError) as exc:
    raise SystemExit("Install Python GObject bindings and the GTK 3 introspection package.") from exc


import desktop_task
import desktop_terminal
import desktop_agents
import desktop_connection
import desktop_help
import desktop_folders
import native_dashboard

OK = Gtk.ResponseType.OK
LOCAL_ACTIONS = ("Review and run", "Inspect script", "View report")
REQUEST_ACTIONS = ("Review", "Inspect", "Result", "Remove")
ACTIONS = REQUEST_ACTIONS + ("Open dashboard", "Configure dashboard", "Send file to workspace")
LABELS = {"Review": "Review…", "Remove": "Hide locally", "Open dashboard": "Dashboard"}


def matches_request(row, origin, query, state):
    if state == "Finished":
        if row["status"] not in ("done", "rejected", "completed", "failed", "cancelled"):
            return False
    elif state != "All requests" and row["status"] != state.lower():
        return False
    return any(query in value.casefold() for value in (row["id"], row["title"], origin))


def review_request(parent, title, detail, route, status, helper):
    if status not in ("pending", "interrupted"):
        return
    dialog = Gtk.Dialog(title=title, transient_for=parent, modal=True)
    dialog.set_default_size(680, 520)
    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    dialog.add_button("Reject", Gtk.ResponseType.REJECT)
    approve = dialog.add_button("Open in Terminal", OK) if status == "pending" else None
    area = dialog.get_content_area()
    area.set_border_width(12)
    area.set_spacing(8)
    area.add(Gtk.Label(label=route, xalign=0, selectable=True, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR))
    area.pack_start(text_pane(detail), True, True, 0)
    note = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR)
    prompt = "Decision note (optional)" if approve and helper else "Rejection reason (optional)"
    area.add(Gtk.Label(label=prompt, xalign=0))
    pane = Gtk.ScrolledWindow()
    pane.set_shadow_type(Gtk.ShadowType.IN)
    pane.set_size_request(-1, 66)
    pane.add(note)
    area.add(pane)
    hint = Gtk.Label(xalign=0, wrap=True)
    area.add(hint)
    buf = note.get_buffer()

    def update(*_):
        text = buf.get_text(*buf.get_bounds(), True).strip()
        if approve:
            approve.set_sensitive(not text or bool(helper))
        if approve and approve.get_sensitive():
            hint.set_text("Confirm in the terminal. Enter passwords only at a trusted prompt. Reject records your decision immediately.")
        elif approve:
            hint.set_text("Approval notes require a decision helper. Clear the reason to approve.")
        else:
            hint.set_text("Interrupted requests can only be rejected. Check the result before retrying.")
        return text

    buf.connect("changed", update)
    update()
    dialog.show_all()
    try:
        answer = dialog.run()
        text = update()
        if answer == OK and approve and approve.get_sensitive():
            return True, text
        if answer == Gtk.ResponseType.REJECT:
            return False, text
    finally:
        dialog.destroy()


def text_pane(body, edit=False):
    text = Gtk.TextView(editable=edit, cursor_visible=edit, monospace=True, wrap_mode=Gtk.WrapMode.WORD_CHAR)
    text.get_buffer().set_text(body)
    pane = Gtk.ScrolledWindow()
    pane.add(text)
    return pane


def table(box, headings, *, queue=False):
    # Keep the raw backend state for actions and a separate readable status.
    model = Gtk.ListStore(*([str] * (len(headings) + (2 if queue else 0))))
    view = Gtk.TreeView(model=model)
    for i, title in enumerate(headings):
        renderer = Gtk.CellRendererText()
        column = Gtk.TreeViewColumn(title, renderer, text=4 if queue and i == 1 else i)
        if queue and i in (2, 3):
            renderer.set_property("ellipsize", Pango.EllipsizeMode.END)
            column.set_min_width(120)
            column.set_expand(i == 2)
            if i == 3:
                column.set_sizing(Gtk.TreeViewColumnSizing.FIXED)
                column.set_fixed_width(165)
        renderer.set_property("xpad", 6)
        renderer.set_property("ypad", 4)
        view.append_column(column)
    if queue:
        view.set_tooltip_column(5)
    scroll = Gtk.ScrolledWindow()
    scroll.add(view)
    box.pack_start(scroll, True, True, 0)
    return model, view


def selected(view):
    model, pos = view.get_selection().get_selected()
    return tuple(model[pos]) if pos is not None else None


def choose(parent, title, choices, current, accept):
    dialog = Gtk.Dialog(title=title, transient_for=parent, modal=True)
    dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, accept, OK)
    dialog.set_default_size(500, 340)
    box = dialog.get_content_area()
    box.set_border_width(10)
    box.set_spacing(6)
    search = Gtk.SearchEntry(placeholder_text="Search workspaces")
    box.add(search)
    model, view = table(box, ("Workspace",))
    view.set_headers_visible(False)
    button = dialog.get_widget_for_response(OK)
    def populate(*_):
        query = search.get_text().casefold()
        model.clear()
        preferred = None
        for name in choices:
            if query in name.casefold():
                pos = model.append((name,))
                if name == current:
                    preferred = pos
        pos = preferred if preferred is not None else model.get_iter_first()
        if pos is not None:
            view.get_selection().select_iter(pos)
        button.set_sensitive(pos is not None)
    def accept_selected(*_):
        if selected(view):
            dialog.response(OK)
    search.connect("changed", populate)
    search.connect("activate", accept_selected)
    view.connect("row-activated", accept_selected)
    populate()
    dialog.show_all()
    search.grab_focus()
    answer = dialog.run()
    row = selected(view)
    dialog.destroy()
    if answer != OK or not row:
        return None
    return row[0]


class Inbox(Gtk.Window):
    def __init__(self):
        super().__init__(title=brand()[0])
        self.set_default_size(760, 460)
        self.set_border_width(12)
        self.rows = []
        self.paths = {}
        self.dashboard_queue = QueueSnapshot([], {}, {}, "")
        self.busy = False
        self.polling = False
        self.online = False
        self.live_diagnostics_running = False
        self.live_diagnostics_last_state = None
        self.profile = desktop_remote.profile()
        self.preferences = app.catalog.CONFIG / "desktop-options.json"
        self.options = json.loads(self.preferences.read_text()) if self.preferences.exists() else {}
        self.tabs = Gtk.Notebook()
        self.add(self.tabs)
        self.main_menu = desktop_help.main_menu(self)
        self.tabs.set_action_widget(self.main_menu, Gtk.PackType.END)
        self.main_menu.show_all()
        inbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, border_width=10)
        self.tabs.append_page(inbox, Gtk.Label(label="Agent inbox"))
        self.workspaces = ["All workspaces"]
        self.workspace = self.workspaces[0]
        self.filter = Gtk.Button(label=self.workspace + "  ▾")
        self.filter.set_tooltip_text("Limit the list to one workspace. Unknown means the request origin is unavailable.")
        self.filter.connect("clicked", lambda *_: self.select_workspace())
        filters = Gtk.Box(spacing=6)
        self.request_search = Gtk.SearchEntry(placeholder_text="Find a request, ID or workspace")
        self.request_state = Gtk.ComboBoxText()
        for state in ("All requests", "Pending", "Running", "Interrupted", "Finished"):
            self.request_state.append_text(state)
        self.request_state.set_active(0)
        self.request_state.set_tooltip_text("Finished includes completed and rejected requests. Read Result for the outcome.")
        filters.pack_start(self.request_search, True, True, 0)
        filters.add(self.request_state)
        self.filter.set_size_request(170, -1)
        filters.add(self.filter)
        self.reset_filters = Gtk.Button.new_from_icon_name("edit-clear-symbolic", Gtk.IconSize.BUTTON)
        self.reset_filters.set_tooltip_text("Clear all request filters")
        self.reset_filters.set_sensitive(False)
        self.reset_filters.connect("clicked", lambda *_: self.clear_request_filters())
        filters.add(self.reset_filters)
        inbox.add(filters)
        self.request_search.connect("changed", lambda *_: self.draw())
        self.request_state.connect("changed", lambda *_: self.draw())
        self.filter.get_child().set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        self.status = Gtk.Label(xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR)
        summary = Gtk.Box(spacing=8)
        summary.pack_start(self.status, True, True, 0)
        self.request_count = Gtk.Label()
        self.request_count.set_tooltip_text("Visible requests out of the loaded inbox, including recent history.")
        self.request_count.get_style_context().add_class("dim-label")
        summary.add(self.request_count)
        inbox.add(summary)
        self.model, self.view = table(inbox, ("ID", "Status", "Request", "Workspace"), queue=True)
        self.view.get_selection().connect("changed", lambda *_: self.sensitivity())
        self.view.connect("row-activated", lambda *_: self.guarded(self.action, "Inspect"))
        actions = Gtk.Box(spacing=6)
        utilities = Gtk.Box(spacing=6)
        inbox.pack_start(actions, False, False, 4)
        inbox.pack_start(Gtk.Separator(), False, False, 2)
        inbox.pack_start(utilities, False, False, 0)
        self.buttons = {}
        for label in ACTIONS:
            if label == "Configure dashboard":
                self.buttons[label] = self.configure_dashboard
                continue
            button = Gtk.Button(label=LABELS.get(label, label))
            if label == "Review":
                button.get_style_context().add_class("suggested-action")
            button.connect("clicked", lambda _, name=label: self.guarded(self.action, name))
            button.set_hexpand(True)
            if label == "Open dashboard":
                split = Gtk.Box()
                split.get_style_context().add_class("linked")
                split.add(button)
                self.dashboard_menu = Gtk.MenuButton()
                self.dashboard_menu.set_tooltip_text("Dashboard options")
                menu = Gtk.Menu()
                self.current_dashboard = Gtk.MenuItem(label="Open current workspace")
                self.current_dashboard.connect("activate", lambda *_: self.guarded(self.open_dashboard, self.workspace))
                menu.append(self.current_dashboard)
                self.configure_dashboard = Gtk.MenuItem(label="Configure dashboard")
                self.configure_dashboard.connect("activate", lambda *_: self.guarded(self.action, "Configure dashboard"))
                menu.append(self.configure_dashboard)
                menu.show_all()
                self.dashboard_menu.set_popup(menu)
                split.add(self.dashboard_menu)
            bar = actions if label in REQUEST_ACTIONS else utilities
            bar.add(split if label == "Open dashboard" else button)
            self.buttons[label] = button
        self.buttons["Remove"].set_tooltip_text("Hide a finished script here. Its original queue record is kept.")
        self.buttons["Review"].set_tooltip_text("Read the full request and see which actions are available.")
        self.live_status = Gtk.Label(xalign=0, wrap=True, no_show_all=True)
        inbox.pack_start(self.live_status, False, False, 0)
        self.catalog_tab()
        self.native_dashboard = native_dashboard.Dashboard(self)
        self.tabs.append_page(self.native_dashboard.page, Gtk.Label(label="Dashboard"))
        self.tabs.connect("switch-page", self.dashboard_page_changed)
        self.connect("delete-event", self.closing)
        self.connect("destroy", lambda *_: Gtk.main_quit())
        self.show_all()
        self.refresh()
        GLib.timeout_add_seconds(8, self.tick)
        GLib.timeout_add_seconds(30, self.script_timer)
        self.sync_scripts()
        self.update_generation = 0
        if self.options.get("auto_check_updates", False):
            self.check_update()

    def guarded(self, fn, *args):
        try:
            return fn(*args)
        except Exception as exc:
            self.message("Action failed", str(exc))

    def message(self, title, body, accept="Close", *, confirm=False, edit=False, banner="", parent=None):
        dialog = Gtk.Dialog(title=title, transient_for=parent or self, modal=True)
        if confirm or edit:
            dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button(accept, OK)
        dialog.set_default_size(650, 210 if edit else 360)
        if banner:
            dialog.get_content_area().pack_start(
                Gtk.Label(label=banner, xalign=0, wrap=True, selectable=True), False, False, 6)
        pane = text_pane(body, edit)
        buf = pane.get_child().get_buffer()
        dialog.get_content_area().pack_start(pane, True, True, 4)
        dialog.show_all()
        answer = dialog.run()
        value = buf.get_text(*buf.get_bounds(), True)
        dialog.destroy()
        return value if answer == OK else None

    def options_key(self):
        return json.dumps(self.profile, sort_keys=True)

    def extras(self):
        return dict(self.options.get(self.options_key(), {}))

    def save_option(self, key, value):
        with self.preferences.with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            options = json.loads(self.preferences.read_text()) if self.preferences.exists() else {}
            options[key] = value
            with tempfile.NamedTemporaryFile(mode="w", dir=self.preferences.parent, delete=False) as out:
                json.dump(options, out)
            os.replace(out.name, self.preferences)
            self.options = options

    def select_workspace(self):
        value = choose(self, "Choose workspace", self.workspaces, self.workspace, "Select")
        if value is not None:
            self.workspace = value
            self.filter.set_label(value + "  ▾")
            self.draw()
            self.sensitivity()

    def settings(self):
        dialog = Gtk.Dialog(title="Settings", transient_for=self, modal=True)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Save", OK)
        dialog.set_default_size(580, 520)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        pages = Gtk.Notebook()
        dialog.get_content_area().pack_start(pages, True, True, 0)
        pages.append_page(scroll, Gtk.Label(label="Connection settings"))
        updates = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, border_width=16)
        updates_scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        updates_scroll.add(updates)
        pages.append_page(updates_scroll, Gtk.Label(label="Updates"))

        def heading(title):
            updates.add(Gtk.Label(label=f"<b>{title}</b>", use_markup=True, xalign=0))

        heading("Installed on this device")
        current = Gtk.Box(spacing=8)
        version = Gtk.Label(label="OpDash " + desktop_update.installed(), xalign=0, selectable=True)
        current.pack_start(version, True, True, 0)
        check = Gtk.Button(label="Check for updates")
        check.get_style_context().add_class("suggested-action")
        current.add(check)
        updates.add(current)
        feedback = Gtk.Label(xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                             max_width_chars=50, selectable=True)
        feedback.set_no_show_all(True)
        updates.add(feedback)
        updates.add(Gtk.Separator())
        heading("When OpDash opens")
        auto = Gtk.CheckButton(label="Automatically check for updates")
        auto.set_active(self.options.get("auto_check_updates", False))
        updates.add(auto)
        desktop_connection.hint(updates, "Show new versions at startup. You decide when to install.")
        updates.add(Gtk.Separator())
        heading("Update source")
        source = Gtk.Label(xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                           max_width_chars=50, selectable=True)
        updates.add(source)

        def show_source():
            publisher = self.update_publisher()
            source.set_text("Saved source · " + publisher if publisher else
                            "Choose a GitHub source or save an SSH connection first.")

        def configure(*_):
            if self.update_source(dialog):
                show_source()
                feedback.hide()
        show_source()
        change = Gtk.Button(label="GitHub update source…", halign=Gtk.Align.START)
        change.connect("clicked", lambda *_: self.guarded(configure))
        updates.add(change)
        desktop_connection.hint(updates, "GitHub changes save immediately. To use SSH, clear the GitHub source and save an SSH connection.")

        def progress(message, *, checking=False):
            pages.set_sensitive(not checking)
            dialog.set_response_sensitive(OK, not checking)
            feedback.set_text(message)
            feedback.set_visible(bool(message))
            version.set_text("OpDash " + desktop_update.installed())
        check.connect("clicked", lambda *_: self.guarded(self.check_update, dialog, progress))
        form = desktop_connection.ConnectionForm(dialog, scroll, self.profile, self.options)
        check.set_tooltip_text("Use the saved publisher. Save changes to your SSH connection first.")
        def settings_help():
            page = pages.get_nth_page(pages.get_current_page())
            desktop_help.guide(dialog, pages.get_tab_label_text(page))

        help_button = Gtk.Button(label="Help")
        help_button.set_tooltip_text("Open the offline guide for this tab (F1)")
        actions = dialog.get_widget_for_response(Gtk.ResponseType.CANCEL).get_parent()
        actions.pack_start(help_button, False, False, 0)
        actions.set_child_secondary(help_button, True)
        help_button.connect("clicked", lambda *_: self.guarded(settings_help))
        desktop_help.bind(dialog, [("F1", "Settings help", settings_help)])

        def save_preferences(automatic):
            if self.options.get("auto_check_updates", False) != automatic:
                self.save_option("auto_check_updates", automatic)

        def open_setup():
            desktop_agents.setup(self, self.profile, self.extras()["agent_mode"], self.auto_scripts.get_active())

        dialog.show_all()
        form.visibility()
        form.error.hide()
        while True:
            response = dialog.run()
            setup_requested = response == Gtk.ResponseType.APPLY
            if response != OK and not setup_requested:
                dialog.destroy()
                return
            roots, data = form.values()
            automatic = auto.get_active()
            if form.original == (roots, data) and (self.profile or pages.get_current_page() != 0):
                dialog.destroy()
                save_preferences(automatic)
                if setup_requested:
                    open_setup()
                return
            if data["agent_mode"] == "agent" and not data["backend"]:
                data["backend"] = "/usr/local/bin/sudo-inbox"
            if not form.valid(roots, data):
                pages.set_current_page(0)
                continue
            dialog.destroy()
            break
        previous_profile = self.profile
        previous_extras = self.extras() if previous_profile else {}
        self.profile = desktop_remote.save(data)
        extras = desktop_remote.folder_options(self.extras())
        extras["roots"] = roots
        extras.update({key: data[key] for key in ("agent_mode", "helper", "release_dir", "diagnostics_root",
                                                  "diagnostics_dir", "live_reports_enabled",
                                                  "agent_work_root", "remote_history")})
        self.save_option(self.options_key(), extras)
        save_preferences(automatic)
        if self.profile != previous_profile or extras != previous_extras:
            self.live_diagnostics_last_state = None
        self.native_dashboard.clear()
        self.dashboard_queue = QueueSnapshot([], {}, {}, "")
        self.rows, self.paths, self.online = [], {}, False
        self.draw()
        self.refresh()
        self.sync_scripts()
        if setup_requested:
            open_setup()

    def background(self, work, done, failed, *, polling=False):
        if polling:
            if self.polling:
                return
            self.polling = True
        else:
            self.action_running = True
            self.busy = True
        self.sensitivity()
        def finish(callback, value):
            if polling:
                self.polling = False
            else:
                self.busy = False
                self.action_running = False
            self.sensitivity()
            self.guarded(callback, value)
            return False
        def run():
            try:
                value = work()
            except Exception as exc:
                GLib.idle_add(finish, failed, str(exc))
            else:
                GLib.idle_add(finish, done, value)
        threading.Thread(target=run, daemon=True).start()

    def closing(self, *_):
        return self.busy and getattr(self, "action_running", False)

    def tick(self):
        if self.get_visible() and not self.busy and not self.polling:
            if not any(w.get_visible() and w.get_modal() for w in Gtk.Window.list_toplevels()):
                self.refresh()
        return True

    def refresh(self):
        self.load_scripts()
        if not self.profile:
            self.set_status("Open Main Menu → Settings to connect a queue, or use Scripts offline.")
            self.sensitivity()
            return
        profile = self.profile
        queue_options = self.extras()
        def read():
            return desktop_agents.collect(profile, queue_options)
        def loaded(result):
            if self.profile != profile or self.extras() != queue_options:
                return
            rows, paths, warning, sources = result
            stamp = datetime.now().astimezone().isoformat(timespec="seconds")
            current = QueueSnapshot(carry_results(rows, self.rows), paths, sources, stamp)
            if current.state == "partial":
                current = current.with_cached(self.dashboard_queue)
                warning = "Partial results · " + warning
            self.dashboard_queue = current
            self.rows, self.paths = current.rows, current.paths
            self.online = current.state == "online"
            self.publish_live_diagnostics()
            roots = sorted(set(self.paths.values()) | set(self.extras().get("roots", [])))
            names = [self.display_root(r) for r in roots]
            options = ["All workspaces", *names]
            if any(row["id"] not in self.paths for row in self.rows):
                options.append("Unknown")
            self.workspaces = options
            if self.workspace not in options:
                self.workspace = options[0]
            self.filter.set_label(self.workspace + "  ▾")
            self.draw()
            self.set_status(" · ".join(filter(None, (self.profile["user"] + "@" + self.profile["host"], warning, "" if self.rows or warning else "The queue is empty."))))
            self.sensitivity()
        def offline(reason):
            if self.profile != profile or self.extras() != queue_options:
                return
            self.dashboard_queue = self.dashboard_queue._replace(sources=queue_sources(queue_options))
            self.online = False
            self.publish_live_diagnostics()
            stamp = self.dashboard_queue.stamp
            last = f"Last seen {stamp}" if stamp else "Queue status unknown"
            self.draw()
            self.set_status(f"{profile['user']}@{profile['host']} · Offline · {last} · {reason}")
            self.sensitivity()
        self.background(read, loaded, offline, polling=True)

    def set_status(self, text):
        self.status.set_text(text)
        self.status.set_visible(bool(text))

    def display_root(self, root):
        roots = set(self.paths.values()) | set(self.extras().get("roots", []))
        name = Path(root).name
        if name in {"Unknown", "All workspaces", "Unassigned", ""} or sum(Path(r).name == name for r in roots) > 1:
            return root
        return name

    def draw(self):
        choice = self.workspace
        query = self.request_search.get_text().strip().casefold()
        state = self.request_state.get_active_text()
        self.reset_filters.set_sensitive(bool(query or state != "All requests" or choice != "All workspaces"))
        old = selected(self.view)
        self.model.clear()
        keep = None
        for row in self.rows:
            path = self.paths.get(row["id"])
            origin = self.display_root(path) if path else "Unknown"
            if not matches_request(row, origin, query, state):
                continue
            if choice in ("All workspaces", origin):
                tooltip = GLib.markup_escape_text(row["title"] + "\n" + origin)
                status = display_status(row)
                if not self.request_available(row["id"]):
                    status = "Last seen · " + status
                pos = self.model.append((row["id"], row["status"], row["title"], origin, status, tooltip))
                if old and old[0] == row["id"]:
                    keep = pos
        count = len(self.model)
        self.request_count.set_text("No matches" if self.rows and not count else
                                    f"{count} of {len(self.rows)}" if self.rows else "")
        pos = keep if keep is not None else self.model.get_iter_first()
        if pos is not None:
            self.view.get_selection().select_iter(pos)
        self.sensitivity()

    def request_available(self, rid):
        snapshot = self.dashboard_queue
        return self.online or (snapshot.state == "partial" and snapshot.available(rid))

    def sensitivity(self):
        row = selected(self.view)
        status = row[1] if row and self.request_available(row[0]) else ""
        for label, button in self.buttons.items():
            allowed = bool(status) if label in REQUEST_ACTIONS else True
            if label == "Remove":
                allowed = status in ("done", "rejected") and not row[0].startswith("A")
            elif label == "Send file to workspace":
                allowed = bool(self.profile)
            button.set_sensitive(allowed and not self.busy)
        self.current_dashboard.set_sensitive(not self.busy and self.workspace != "All workspaces")
        self.dashboard_menu.set_sensitive(not self.busy)

        self.settings_button.set_sensitive(not self.busy)

    def dashboard_page_changed(self, _tabs, page, _number):
        if page == self.scripts_page:
            self.sync_scripts()
        if page == self.native_dashboard.page:
            self.native_dashboard.refresh()

    def open_dashboard(self, workspace=""):
        self.native_dashboard.show(workspace or None)
        self.tabs.set_current_page(self.tabs.page_num(self.native_dashboard.page))

    def configure_dashboard_sources(self):
        refresh = desktop_dashboard.show(self, self.rows, self.online, self.profile)
        if refresh:
            self.refresh()
        self.native_dashboard.clear()
        if self.tabs.get_nth_page(self.tabs.get_current_page()) == self.native_dashboard.page:
            self.native_dashboard.refresh()

    def clear_request_filters(self):
        self.workspace = "All workspaces"
        self.filter.set_label(self.workspace + "  ▾")
        self.request_search.set_text("")
        self.request_state.set_active(0)
        self.draw()

    def show_inbox_request(self, request_id):
        if not any(row["id"] == request_id for row in self.rows):
            self.message("Request unavailable", "Refresh Agent inbox and check that the request is still listed.")
            return
        self.clear_request_filters()
        for row in self.model:
            if row[0] == request_id:
                self.tabs.set_current_page(0)
                self.view.set_cursor(row.path)
                self.view.grab_focus()
                break

    def read_result(self, request, warning=""):
        # An interactive runner can exit zero after cancellation or a failed script.
        # Keep the reviewed identity even if polling has changed the selected row.
        profile = request["profile"]
        title = f"Result #{request['id']} · {profile['user']}@{profile['host']}"
        def display(summary, body, code=None):
            # Publish metadata only, never the recorded output. Replace the snapshot atomically.
            if self.profile == profile:
                rows = []
                for row in self.rows:
                    if row["id"] == request["id"]:
                        row = row.copy()
                        row.pop("exit_code", None)
                        row.pop("checked", None)
                        if code is not None:
                            row.update(exit_code=code, checked=datetime.now().astimezone().isoformat(timespec="seconds"))
                    rows.append(row)
                self.rows = rows
                self.dashboard_queue = self.dashboard_queue._replace(rows=rows)
                self.draw()
            banner = "\n".join(filter(None, (warning, summary)))
            self.message(title, body, banner=banner)
            self.refresh()
        def failed(reason):
            display("Result unavailable. Check the queue and target before retrying.", reason)
        self.background(lambda: desktop_remote.queue("result", request),
                        lambda record: display(result_summary(record), record, result_exit(record)), failed)

    def update_source(self, parent=None):
        dialog = Gtk.Dialog(title="GitHub update source", transient_for=parent or self, modal=True)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Save", OK)
        area = dialog.get_content_area()
        area.set_border_width(12)
        area.set_spacing(8)
        intro = Gtk.Label(
            label="Enter the trusted public repository that publishes OpDash releases. Leave blank to use the configured SSH release directory.",
            xalign=0, wrap=True, max_width_chars=52)
        area.add(intro)
        entry = Gtk.Entry(text=self.options.get("github_release_repository", ""),
                          placeholder_text="owner/repository")
        intro.set_mnemonic_widget(entry)
        area.add(entry)
        error = Gtk.Label(xalign=0, wrap=True)
        area.add(error)
        dialog.show_all()
        try:
            while dialog.run() == OK:
                repository = entry.get_text().strip()
                try:
                    if repository:
                        desktop_update.github_repository(repository)
                except ValueError as exc:
                    error.set_text(str(exc))
                    continue
                self.save_option("github_release_repository", repository)
                return True
            return False
        finally:
            dialog.destroy()

    def update_publisher(self):
        repository = self.options.get("github_release_repository")
        if repository:
            return "GitHub · " + repository
        if desktop_remote.transport(self.profile) == "ssh":
            directory = self.extras().get("release_dir") or "releases/" + brand()[1]
            return "SSH · " + self.profile["host"] + " · " + directory
        return ""

    def offer_restart(self, version, dialog=None):
        try:
            confirmed = desktop_update.installed() == version
        except (OSError, ValueError):
            confirmed = False
        if not confirmed:
            self.message("Check installation", "Could not confirm the installed version. "
                         "Check the installation before restarting.", parent=dialog)
            return
        name = brand()[0]
        prompt = Gtk.MessageDialog(transient_for=dialog or self, modal=True,
                                   message_type=Gtk.MessageType.INFO, text=f"{name} {version} installed")
        detail = ("Choose Later to save any unsaved settings first." if dialog is not None
                  else "Choose Later to keep this window open.")
        prompt.format_secondary_text("Restart to use the new version. " + detail)
        prompt.add_buttons("Later", Gtk.ResponseType.CANCEL, "Restart now", OK)
        prompt.set_default_response(Gtk.ResponseType.CANCEL)
        answer = prompt.run()
        prompt.destroy()
        if answer == OK:
            try:
                entry = Path(__file__).resolve()
                if not entry.is_file():
                    raise FileNotFoundError(entry)
                os.execv(sys.executable, [sys.executable, str(entry)])
            except OSError as exc:
                self.message("Restart failed", f"The update is installed. Close and reopen {name}.\n\n{exc}",
                             parent=dialog)

    def check_update(self, dialog=None, progress=None):
        # A manual check supersedes any pending startup notification.
        self.update_generation += 1
        generation = self.update_generation
        publisher = self.update_publisher()
        if not publisher:
            if progress is not None:
                progress("Set an update source before checking.")
            return
        repository = self.options.get("github_release_repository")
        profile = self.profile
        if repository:
            check = lambda: desktop_update.latest_github(repository)
            install = lambda release: desktop_update.install_github(repository, release)
        else:
            directory = self.extras().get("release_dir") or "releases/" + brand()[1]
            check = lambda: desktop_update.latest(profile, directory)
            install = lambda release: desktop_update.install(profile, directory, release)

        def report(message):
            if dialog is not None:
                dialog.set_sensitive(True)
                progress(message)

        def offer(release):
            if generation != self.update_generation or not self.get_visible():
                return False
            if dialog is None:
                if not self.options.get("auto_check_updates") or profile != self.profile or publisher != self.update_publisher():
                    return False
                if self.busy or any(w.get_visible() and w.get_modal() for w in Gtk.Window.list_toplevels()):
                    GLib.timeout_add(400, offer, release)
                    return False
            elif not dialog.get_visible():
                return False
            version = release["version"]
            current = desktop_update.installed()
            if desktop_update.version_key(version) <= desktop_update.version_key(current):
                report(f"Installed version {current} is current.")
                return False
            report(f"Version {version} is available.")
            prompt = Gtk.MessageDialog(transient_for=dialog or self, modal=True,
                                       message_type=Gtk.MessageType.INFO,
                                       text=f"{brand()[0]} {version} is available")
            prompt.format_secondary_text(f"Installed version · {current}\n{publisher}")
            prompt.add_buttons("Later", Gtk.ResponseType.CANCEL, "Install update", OK)
            prompt.set_default_response(Gtk.ResponseType.CANCEL)
            answer = prompt.run()
            prompt.destroy()
            if answer == OK:
                def finished(message, *, failed=False):
                    if dialog is not None:
                        dialog.set_deletable(True)
                    else:
                        self.tabs.set_sensitive(True)
                    report(message)
                    if failed:
                        self.message("Update failed", message, parent=dialog)
                    elif message == desktop_update.ALREADY_CURRENT:
                        self.message("Updates", message, parent=dialog)
                    else:
                        self.offer_restart(version, dialog)

                if dialog is not None:
                    progress("Downloading and installing " + version + "…")
                    dialog.set_sensitive(False)
                    dialog.set_deletable(False)
                else:
                    self.tabs.set_sensitive(False)
                self.background(lambda: install(release), finished, lambda msg: finished(msg, failed=True))
            return False

        def failed(message):
            if dialog is not None and dialog.get_visible():
                report("Update check failed. " + message)
            return False

        def run():
            try:
                release = check()
            except Exception as exc:
                GLib.idle_add(failed, str(exc))
            else:
                GLib.idle_add(offer, release)

        if dialog is not None:
            progress("Checking for updates…", checking=True)
        threading.Thread(target=run, daemon=True).start()

    def action(self, label):
        if self.busy or not self.buttons[label].get_sensitive():
            return
        extra = self.extras()
        if label == "Open dashboard":
            self.open_dashboard()
            return
        if label == "Configure dashboard":
            return self.configure_dashboard_sources()
        if label == "Send file to workspace":
            return self.send_file()
        row = selected(self.view)
        if not row or not self.request_available(row[0]):
            return
        rid = row[0]
        profile = self.profile.copy()
        target = f"{profile['user']}@{profile['host']}"
        if rid.startswith("A"):
            return desktop_agents.action(self, profile, rid, label)
        request = dict(profile=profile, id=rid)
        if label == "Result":
            return self.read_result(request)
        if label == "Remove":
            if self.message("Hide #" + rid, "Hide this request on this workstation?", "Hide locally", confirm=True) is None:
                return

            def hidden(message):
                self.message(f"Hide locally #{rid} · {target}", message or "Complete.")
                self.refresh()
            self.background(lambda: desktop_remote.queue("hide", request), hidden, lambda msg: self.message(label, msg))
            return
        if label in ("Inspect", "Review"):
            helper = extra.get("helper")
            status = row[1]
            workspace = self.paths.get(rid, "Unknown")
            def reviewed(detail):
                if self.profile != profile:
                    return
                route = f"Decision helper · {helper}" if helper else f"Queue backend · {profile['backend']}"
                banner = f"Workspace · {workspace}\n{route}"
                title = f"{label} #{rid} · {target}"
                if label == "Inspect" or status not in ("pending", "interrupted"):
                    self.message(title, detail, banner=banner)
                    return
                decision = review_request(self, title, detail, banner, status, helper)
                if decision is None:
                    return
                yes, note = decision
                if yes:
                    title = f"Approval #{rid} · {target}"
                    self.set_status(f"{title} · Continue in your terminal.")
                    def launch(cmd):
                        return desktop_terminal.run(title, cmd)
                    def finished(code):
                        self.read_result(request, f"Review session exited with code {code}." if code else "")
                    self.background(lambda: desktop_remote.decision(profile, rid, True, note, helper, launch),
                                    finished, lambda reason: self.read_result(request, str(reason)))
                    return
                self.background(lambda: desktop_remote.decision(profile, rid, False, note, helper),
                                lambda _: self.read_result(request),
                                lambda _: self.read_result(request, "The rejection command reported an error."))
            self.background(lambda: desktop_remote.queue("show", request), reviewed, lambda msg: self.message(label, msg))

    def diagnostic_report(self):
        state = app.catalog.STATE
        data = app.catalog.DATA
        profile = self.profile or {}
        gtk_version = ".".join(str(value) for value in (
            Gtk.get_major_version(), Gtk.get_minor_version(), Gtk.get_micro_version()))
        try:
            version = Path(__file__).with_name("VERSION").read_text().strip()
        except OSError:
            version = "unknown"
        return {
            "report_version": 3,
            "collected_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "opdash": {
                "installed_version": version,
                "connection_type": desktop_remote.transport(profile),
                "queue_online": self.online,
                "queue_state": self.dashboard_queue.state,
                "queue_sources": self.dashboard_queue.sources,
                "client_running_at_collection": True,
                "connection_fields_present": sorted(
                    key for key in ("host", "user", "backend") if profile.get(key)),
                "data_directory_present": data.is_dir(),
                "state_directory_present": state.is_dir(),
                "scripts_directory_present": app.SCRIPTS.is_dir(),
                "options_file_present": self.preferences.is_file(),
            },
            "runtime": {
                "python": sys.version.split()[0],
                "platform": platform.platform(),
                "gtk3": gtk_version,
                "display_available": bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")),
                "session_type": os.environ.get("XDG_SESSION_TYPE", "unset"),
            },
        }

    def save_diagnostic_report(self, name):
        reports = app.catalog.STATE / "reports"
        reports.mkdir(mode=0o700, parents=True, exist_ok=True)
        target = reports / name
        with tempfile.NamedTemporaryFile(mode="w", dir=reports, delete=False) as out:
            json.dump(self.diagnostic_report(), out, indent=2, sort_keys=True)
            out.write("\n")
        os.replace(out.name, target)
        return target

    def publish_live_diagnostics(self):
        extra = self.extras()
        root = extra.get("diagnostics_root")
        if (not extra.get("live_reports_enabled") or not root or not self.profile
                or desktop_remote.transport(self.profile) != "ssh"):
            self.live_status.hide()
            return
        state = (self.options_key(), self.dashboard_queue.sources)
        if self.live_diagnostics_running or state == self.live_diagnostics_last_state:
            return
        try:
            target = self.save_diagnostic_report("opdash-client-live.json")
        except OSError:
            self.live_status.set_text("Live diagnostics could not be saved. Check local storage.")
            self.live_status.show()
            return
        self.live_diagnostics_last_state = state
        self.live_diagnostics_running = True
        profile = self.profile.copy()
        directory = extra.get("diagnostics_dir") or "reports"
        def deliver():
            try:
                desktop_remote.upload(profile, root, target, directory, replace=True)
                result = "Live diagnostics: sent " + datetime.now().astimezone().strftime("%H:%M:%S")
            except Exception:
                result = "Live diagnostics: delivery failed; retrying shortly."
                GLib.idle_add(finish, result, False)
            else:
                GLib.idle_add(finish, result, True)
        def finish(result, delivered):
            self.live_diagnostics_running = False
            if self.live_diagnostics_last_state != state:
                self.publish_live_diagnostics()
                return False
            if not delivered:
                # Retry on the next poll, never in a tight loop.
                self.live_diagnostics_last_state = None
            self.live_status.set_text(result)
            self.live_status.show()
            if delivered:
                self.publish_live_diagnostics()
            return False
        threading.Thread(target=deliver, daemon=True).start()

    def send_file(self):
        roots = self.extras().get("roots", [])
        if roots:
            return self.choose_file_destination(roots)
        def discovered(found):
            self.choose_file_destination(sorted(set(found) | set(self.paths.values())))
        def failed(msg):
            self.message("Workspace lookup failed", msg)
            discovered([])
        self.background(lambda: desktop_remote.destinations(self.profile), discovered, failed)

    def choose_file_destination(self, roots):
        profile = self.profile.copy()
        key = self.options_key()
        destination = desktop_folders.choose(self, roots, profile, self.extras(),
                                             lambda options: self.save_option(key, options))
        if destination is None:
            return
        choice, (root, folder) = destination
        dialog = Gtk.FileChooserNative.new(f"Choose a file for {choice}", self,
                                           Gtk.FileChooserAction.OPEN, "Review", "Cancel")
        dialog.set_local_only(True)
        try:
            filename = dialog.get_filename() if dialog.run() == Gtk.ResponseType.ACCEPT else None
        finally:
            dialog.destroy()
        if filename is None:
            return
        source = Path(filename)
        identity = desktop_remote.file_identity(source.stat())
        destination = Path(choice) / source.name
        target = f"{profile['user']}@{profile['host']}"
        if self.message(f"Send file to {target}", f"From\n{source}\n\nTo\n{destination}",
                        "Send file", confirm=True) is None:
            return
        self.set_status("Sending " + source.name + "…")
        def done(_):
            self.set_status("")
            self.message("File sent", f"{target}\n{destination}")
        def failed(error):
            self.set_status("")
            self.message("Transfer unconfirmed", f"{error}\n\nCheck {destination} before trying again.")
        self.background(lambda: desktop_remote.upload_file(profile, root, source, folder, identity), done, failed)

    def catalog_tab(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_border_width(10)
        self.scripts_page = box
        self.tabs.append_page(box, Gtk.Label(label="Scripts"))
        self.sync_running = False
        sync = Gtk.Box(spacing=8)
        self.auto_scripts = Gtk.CheckButton(label="Auto-sync")
        self.auto_scripts.set_active(self.options.get("auto_receive_scripts", True))
        self.auto_scripts.set_tooltip_text("Receive scripts from the selected queue account every 30 seconds. Running them requires review.")
        self.auto_scripts.connect("toggled", lambda b: self.guarded(self.script_sync_toggled, b))
        self.sync_status = Gtk.Label(xalign=0)
        self.sync_status.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        self.sync_button = Gtk.Button(label="Sync now")
        self.sync_button.connect("clicked", lambda *_: self.guarded(self.sync_scripts, True))
        sync.add(self.auto_scripts)
        sync.pack_start(self.sync_status, True, True, 0)
        sync.add(self.sync_button)
        box.pack_start(sync, False, False, 0)
        self.script_modes = []
        modes = Gtk.Box(spacing=0, homogeneous=True)
        modes.get_style_context().add_class("linked")
        box.pack_start(modes, False, False, 0)
        self.mode = 0
        group = None
        for i, label in enumerate(("One-time tasks", "Reusable tools", "Run history")):
            button = Gtk.RadioButton.new_with_label_from_widget(group, label)
            button.set_mode(False)
            button.connect("toggled", self.set_mode, i)
            self.script_modes.append((button, label))
            modes.add(button)
            group = button
        self.script_search = Gtk.SearchEntry(placeholder_text="Find a script by title or filename")
        filters = Gtk.Box(spacing=6)
        filters.pack_start(self.script_search, True, True, 0)
        self.script_source = Gtk.ComboBoxText()
        for source in ("All sources", "Local", "Received"):
            self.script_source.append_text(source)
        self.script_source.set_active(0)
        self.script_source.set_tooltip_text("Received scripts are cached separately and can come from a previous connection.")
        self.script_source.connect("changed", lambda *_: self.guarded(self.load_scripts))
        filters.add(self.script_source)
        box.add(filters)
        self.scripts, self.script_view = table(box, ("Script", "Source", "Status", "Last started"))
        title = self.script_view.get_column(0)
        title.set_expand(True)
        title.get_cells()[0].set_property("ellipsize", Pango.EllipsizeMode.END)
        self.detail = Gtk.Label(xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
                                selectable=True, ellipsize=Pango.EllipsizeMode.END, lines=3)
        box.pack_start(self.detail, False, False, 0)
        bar = Gtk.Box(spacing=6)
        box.pack_start(bar, False, False, 0)
        self.local_buttons = []
        for label in LOCAL_ACTIONS:
            button = Gtk.Button(label=label)
            button.connect("clicked", lambda _, name=label: self.guarded(self.catalog_action, name))
            bar.add(button)
            self.local_buttons.append(button)
        self.local_buttons[0].set_tooltip_text("Read the source before running it on this computer as your desktop account.")
        self.local_buttons[0].get_style_context().add_class("suggested-action")
        folder = Gtk.Button(label="Open scripts folder")
        folder.set_tooltip_text(str(app.SCRIPTS))
        folder.connect("clicked", lambda *_: self.guarded(self.open_scripts_folder))
        bar.pack_end(folder, False, False, 0)
        self.items = []
        self.script_view.get_selection().connect("changed", lambda *_: self.script_selection())
        self.script_search.connect("changed", lambda *_: self.guarded(self.load_scripts))
        self.script_view.connect("row-activated", lambda *_: self.guarded(self.catalog_action, "Inspect script"))

    def open_scripts_folder(self):
        app.SCRIPTS.mkdir(parents=True, exist_ok=True, mode=0o700)
        Gtk.show_uri_on_window(self, app.SCRIPTS.as_uri(), Gtk.get_current_event_time())

    def script_sync_toggled(self, button):
        self.save_option("auto_receive_scripts", button.get_active())
        if button.get_active():
            self.sync_scripts()
        else:
            self.sync_status.set_text("Automatic pickup paused. Downloaded scripts stay available.")

    def script_timer(self):
        if self.get_visible() and not self.busy and self.auto_scripts.get_active():
            self.sync_scripts()
        return True

    def sync_scripts(self, manual=False):
        if self.sync_running:
            return
        profile = self.profile
        if not profile:
            self.sync_status.set_text("Choose a queue in Connection settings to receive scripts.")
            return
        if not manual and not self.auto_scripts.get_active():
            self.sync_status.set_text("Automatic pickup paused.")
            return
        origin = f"{profile['user']}@{profile['host']}"
        self.sync_running = True
        self.sync_button.set_sensitive(False)
        self.sync_status.set_text("Checking for scripts…")

        def finished(count, error):
            self.sync_running = False
            self.sync_button.set_sensitive(True)
            if self.profile != profile:
                self.sync_scripts()
                return False
            pause = "" if self.auto_scripts.get_active() else " · Auto-sync paused"
            if error:
                self.sync_status.set_text("Sync unavailable. Saved scripts still work." + pause)
                self.sync_status.set_tooltip_text(error)
            else:
                self.sync_status.set_tooltip_text(origin)
                self.sync_status.set_text(f"Last sync {datetime.now():%H:%M} · {origin}{pause}")
                if count:
                    self.load_scripts()
            return False

        def fetch():
            try:
                count = desktop_agents.pull_scripts(profile, origin)
            except Exception as exc:
                GLib.idle_add(finished, 0, str(exc))
            else:
                GLib.idle_add(finished, count, "")

        threading.Thread(target=fetch, daemon=True).start()

    def set_mode(self, button, index):
        if button.get_active():
            self.mode = index
            self.guarded(self.load_scripts)

    def script_selection(self):
        model, it = self.script_view.get_selection().get_selected()
        item = self.items[model.get_path(it).get_indices()[0]] if it is not None else None
        if item:
            detail = item["purpose"] or item["id"]
        elif self.script_search.get_text() or self.script_source.get_active():
            detail = "No matches. Clear the search or choose All sources."
        elif self.mode == 2:
            detail = "No runs recorded on this device."
        else:
            detail = "Add a .sh file to the scripts folder or sync with your queue."
        self.detail.set_text(detail)
        self.detail.set_tooltip_text(detail)
        received = item and app.catalog.RECEIVED.fullmatch(item["id"])
        for i, button in enumerate(self.local_buttons):
            button.set_sensitive(bool(item and (item["report"] if i == 2 else received or (app.SCRIPTS / item["id"]).is_file())))
        return item

    def load_scripts(self):
        data = app.script_catalog()

        def source(item):
            return "Received" if app.catalog.RECEIVED.fullmatch(item["id"]) else "Local"

        history = [dict(entry, key=entry["run_id"], started=entry["purpose"],
                        purpose=f"Run #{entry['run_id']} · {entry['title']}")
                   for entry in data["history"]]
        counts = [sum(s["status"] == kind for s in data["scripts"]) for kind in ("once", "tool")]
        for (button, label), count in zip(self.script_modes, counts + [len(history)]):
            button.set_label(f"{label} ({count})")
        mode = self.mode
        items = history
        if mode != 2:
            latest = {entry["id"]: entry for entry in reversed(history)}
            kind = ("once", "tool")[mode]
            items = []
            for s in data["scripts"]:
                if s["status"] == kind:
                    last = latest.get(s["id"], {})
                    items.append(dict(s, key=s["id"], started=last.get("started", ""), report=last.get("report"),
                                      status=last.get("status", "Ready")))
        query = self.script_search.get_text().casefold()
        selected_source = self.script_source.get_active_text()
        items = [item for item in items if (selected_source == "All sources" or source(item) == selected_source)
                 and (query in item["title"].casefold() or query in item["id"].casefold())]
        old = self.script_selection()
        self.scripts.clear()
        self.items = items
        keep = None
        for item in items:
            pos = self.scripts.append((item["title"], source(item), item["status"], item["started"]))
            if old and old["key"] == item["key"]:
                keep = pos
        pos = keep if keep is not None else self.scripts.get_iter_first()
        if pos is not None:
            self.script_view.get_selection().select_iter(pos)
        self.script_selection()

    def catalog_action(self, label):
        if not self.local_buttons[LOCAL_ACTIONS.index(label)].get_sensitive():
            return
        item = self.script_selection()
        if item and label == "View report":
            self.message("Run report", Path(item["report"]).read_text(errors="replace"))
        elif item:
            self.script(item["id"], label == "Review and run")

    def script(self, name, run):
        info = app.inspect_script(name)
        origin = info.get("origin", "")
        title = name.split("-", 1)[1] if origin else name
        review = self.message(title, info["source"], "Run on this computer" if run else "Close",
                              confirm=run, banner=origin)
        if run and review is not None:
            app.run_script(name, info["digest"], lambda cmd: desktop_task.run(self, title, cmd))
            self.load_scripts()


if __name__ == "__main__":
    os.umask(0o077)
    try:
        app.catalog.prepare()
    except (OSError, ValueError, sqlite3.Error) as exc:
        error = Gtk.MessageDialog(message_type=Gtk.MessageType.ERROR, buttons=Gtk.ButtonsType.CLOSE,
                                  text="OpDash could not open your local storage")
        error.format_secondary_text(f"{exc}\n\nKeep the original files. Resolve the problem and reopen OpDash to retry.")
        error.run()
        error.destroy()
        raise SystemExit(1)
    window = Inbox()
    if not window.profile:
        GLib.idle_add(window.guarded, window.settings)
    Gtk.main()
