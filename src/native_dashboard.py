"""GTK dashboard for the configured workstation evidence sources."""
from datetime import datetime
import sqlite3
import threading

from gi.repository import GLib, Gtk, Pango

import dashboard_sources
import work_state


CLOSED = {"Closed", "Confirmed", "Superseded", "Parked", "Verified complete"}
RELEASE_LABELS = {"source": "Source", "candidate": "Candidate", "private_feed": "Private feed",
                  "device_installation": "Device installation", "public_release": "Public release"}


def priority(record):
    if record["kind"] == "Queue":
        needs_review = record["state"] in ("pending", "interrupted") or record.get("exitCode", 0) > 0
        return 4 if needs_review and not record["stale"] else 0
    if record["state"] in CLOSED:
        return 0
    if record.get("blocker") or record["state"] == "Blocked":
        return 3
    if record.get("decision"):
        return 2
    return int(record["state"] == "Reported complete")


SUMMARY = {
    "Needs attention": "Requests to review, blockers, decisions and reported completions awaiting verification.",
    "In progress": "Recorded progress and running requests. Check the source for current activity.",
    "Completed": "Confirmed work, verified completions, completed requests and checked successful scripts.",
    "Problems": "Open blockers, interrupted requests and checked failures. Check Sources for collection errors.",
}


def summary_groups(records):
    groups = {name: [] for name in SUMMARY}
    for record in records:
        state = record["state"]
        queue = record["kind"] == "Queue"
        if record["kind"] == "Session" or (queue and record["stale"]):
            continue
        rank = priority(record)
        if rank:
            groups["Needs attention"].append(record)
        if queue:
            if state == "running":
                groups["In progress"].append(record)
            elif state == "completed" or (state == "done" and record.get("exitCode") == 0):
                groups["Completed"].append(record)
            elif state == "interrupted" or record.get("exitCode", 0) > 0:
                groups["Problems"].append(record)
        elif rank == 3:
            groups["Problems"].append(record)
        elif state in ("In progress", "Picked up"):
            groups["In progress"].append(record)
        elif state in ("Confirmed", "Verified complete"):
            groups["Completed"].append(record)
    groups["Needs attention"].sort(key=priority, reverse=True)
    return groups


def status(record):
    state = record["state"]
    if record["kind"] == "Queue":
        if state == "done":
            code = record.get("exitCode")
            state = ("Finished · check result" if code is None else
                     "Succeeded · exit 0" if code == 0 else f"Failed · exit {code}")
        else:
            state = state.capitalize()
        return f"Last seen · {state}" if record["stale"] else state
    if record["kind"] == "Session":
        return "Request recorded"
    return {3: "Blocked", 2: "Decision needed", 1: "Review needed"}.get(priority(record), state)


def local_time(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone()
    except (ValueError, OverflowError, OSError):
        return None


def timestamp(value):
    stamp = local_time(value)
    return stamp.timestamp() if stamp else float("-inf")


def date(value):
    stamp = local_time(value)
    return stamp.strftime("%x %X") if stamp else value or "Time unknown"


def latest_activity(records):
    """Use the source time only. Poll, result check and verification times are separate."""
    latest = None
    when = None
    for record in records:
        stamp = local_time(record.get("updated_at"))
        if stamp and (when is None or stamp > when):
            when, latest = stamp, record
    if latest is None:
        return "No dated activity" if records else "No records in this snapshot"
    kind = "Recorded request" if latest["kind"] == "Session" else latest["kind"]
    title = " ".join(latest["title"].split()) or "Untitled"
    return f"{when:%Y-%m-%d %H:%M} · {kind} · {title}"


def label(text, *, heading=False):
    widget = Gtk.Label(label=text, xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR)
    if heading:
        attributes = Pango.AttrList()
        attributes.insert(Pango.attr_weight_new(Pango.Weight.BOLD))
        widget.set_attributes(attributes)
    return widget


def button(text, call):
    widget = Gtk.Button(label=text)
    widget.connect("clicked", lambda *_: call())
    return widget


class Dashboard:
    def __init__(self, parent):
        self.parent = parent
        self.snapshot = None
        self.generation = 0
        self.workspace = None
        self.workspace_search = ""
        self.attention_only = False
        self.summary_filter = "Needs attention"
        self.records = []
        self.page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, border_width=8)
        bar = Gtk.Box(spacing=6)
        self.page.pack_start(bar, False, False, 0)
        self.stack = Gtk.Stack()
        switcher = Gtk.StackSwitcher(stack=self.stack)
        bar.pack_start(switcher, False, False, 0)
        self.refresh_button = button("Refresh", self.refresh)
        configure = button("Configure…", lambda: parent.guarded(parent.configure_dashboard_sources))
        bar.pack_end(configure, False, False, 0)
        bar.pack_end(self.refresh_button, False, False, 0)
        self.refresh_button.set_tooltip_text("Collect sources again using the latest inbox poll. Configure… can request a fresh poll.")
        self.notice = label("Open Dashboard to collect sources.")
        self.notice.set_tooltip_text("Collected dates this snapshot. Last poll dates the last successful inbox read.")
        self.page.pack_start(self.notice, False, False, 0)
        self.page.pack_start(self.stack, True, True, 0)
        self.sections = {}
        for name in ("Workspaces", "Queue", "Sources"):
            content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, border_width=4)
            scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
            scroll.add(content)
            self.sections[name] = (scroll, content)
            self.stack.add_titled(scroll, name, name)

    def clear(self):
        self.generation += 1
        self.workspace = None
        self.workspace_search = ""
        self.attention_only = False
        self.summary_filter = "Needs attention"
        self.refresh_button.set_sensitive(True)
        self.snapshot = None
        self.records = []
        self.notice.set_text("Refresh to check the configured sources.")
        self.render()

    def show(self, workspace=None):
        self.workspace = workspace
        self.stack.set_visible_child_name("Workspaces")
        self.render_workspaces()

    def refresh(self):
        if not self.refresh_button.get_sensitive():
            return
        self.generation += 1
        request = self.generation
        profile = self.parent.profile
        options = self.parent.extras()
        local_history = self.parent.options.get("local_history", False)
        queue = self.parent.dashboard_queue
        self.notice.set_text("Refreshing sources… Previous results are shown." if self.snapshot
                             else "Checking sources…")
        self.refresh_button.set_sensitive(False)

        def finish(snapshot, records):
            if request != self.generation:
                return False
            self.snapshot = snapshot
            self.records = records
            self.refresh_button.set_sensitive(True)
            self.notice.set_text(self.summary() if snapshot else "Could not read dashboard sources. Try Refresh.")
            self.render()
            return False

        def collect():
            try:
                snapshot = dashboard_sources.collect(profile, options, lambda: queue, local_history)
                records = dashboard_sources.manual(work_state.items()) + snapshot["records"]
            except Exception:
                snapshot, records = None, []
            GLib.idle_add(finish, snapshot, records)

        threading.Thread(target=collect, daemon=True, name="opdash-native-dashboard").start()

    def summary(self):
        data = self.snapshot
        if not data["queueConfigured"]:
            queue = "Queue not configured"
        elif data.get("queueState") == "partial":
            queue = "Partial results · Unavailable: " + ", ".join(data["unavailable"])
        elif data["online"]:
            queue = "Queue connected at collection"
        elif data["queueTime"] or data.get("queueState") == "offline":
            queue = "Queue unavailable"
        else:
            queue = "Queue status unknown"
        stamp = " · Last poll " + date(data["queueTime"]) if data["queueTime"] else ""
        return "Collected " + date(data["collected"]) + " · " + queue + stamp

    def content(self, name):
        scroll, page = self.sections[name]
        scroll.get_vadjustment().set_value(0)
        for child in page.get_children():
            child.destroy()
        return page

    def render(self):
        self.render_workspaces()
        self.render_queue()
        self.render_sources()

    def render_workspaces(self):
        page = self.content("Workspaces")
        if self.snapshot is None:
            return
        grouped = {}
        for record in self.records:
            grouped.setdefault(record.get("workspace") or "Unassigned", []).append(record)
        names = set(self.snapshot["names"]) | grouped.keys() | {repo["workspace"] for repo in self.snapshot["repos"]}
        if self.workspace:
            page.add(button("Back to workspaces", lambda: self.show()))
            page.add(label(self.workspace, heading=True))
            records = grouped.get(self.workspace, [])
            self.add_records(page, records, "Recent records", inside_workspace=True)
            if not records:
                page.add(label("No work records in this snapshot."))
            repos = [repo for repo in self.snapshot["repos"] if repo["workspace"] == self.workspace]
            if repos:
                page.add(label("Repositories", heading=True))
            for repo in repos:
                box = Gtk.Expander(label=repo["path"])
                box.add(label("\n\n".join(filter(None, ("Checked " + date(repo["checked"]),
                                                        repo["state"], repo["history"])))))
                page.add(box)
        else:
            self.overview(page)
            if not names:
                page.add(label("No workspaces in this snapshot. Check Sources for setup."))
            else:
                page.add(Gtk.Separator())
                page.add(label(f"Browse workspaces ({len(names)})", heading=True))
                search = Gtk.SearchEntry(placeholder_text="Find a workspace")
                search.set_text(self.workspace_search)
                page.add(search)
                entries = []
                for name in sorted(names, key=str.casefold):
                    item = self.workspace_button(name, grouped.get(name, []))
                    page.add(item)
                    entries.append((name.casefold(), item))
                empty = label("No matching workspaces.")
                page.add(empty)

                def filter_names(*_):
                    self.workspace_search = search.get_text()
                    term = self.workspace_search.strip().casefold()
                    for name, item in entries:
                        item.set_visible(term in name)
                    empty.set_visible(not any(item.get_visible() for _, item in entries))

                search.connect("changed", filter_names)
                page.show_all()
                filter_names()
                return
        page.show_all()

    def workspace_button(self, name, records):
        flagged = sum(bool(priority(record)) for record in records)
        count = f"{len(records)} record" + ("" if len(records) == 1 else "s")
        if flagged:
            count += f" · {flagged} for review"
        item = Gtk.Button()
        item.connect("clicked", lambda _: self.show(name))
        row = Gtk.Box(spacing=12)
        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        info.add(Gtk.Label(label=name, xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE))
        preview = latest_activity(records)
        detail = Gtk.Label(label=preview, xalign=0, ellipsize=Pango.EllipsizeMode.END)
        detail.get_style_context().add_class("dim-label")
        info.add(detail)
        row.pack_start(info, True, True, 0)
        row.add(label(count, heading=bool(flagged)))
        row.add(Gtk.Image.new_from_icon_name("go-next-symbolic", Gtk.IconSize.MENU))
        item.add(row)
        item.set_tooltip_text(f"{name}\n{preview}\nLatest dated entry in local time. Counts include all records.")
        return item

    def overview(self, page):
        groups = summary_groups(self.records)
        controls = Gtk.Box()
        controls.get_style_context().add_class("linked")
        page.add(controls)
        listing = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        page.add(listing)

        def populate(name):
            self.summary_filter = name
            for child in listing.get_children():
                child.destroy()
            explanation = label(SUMMARY[name])
            explanation.get_style_context().add_class("dim-label")
            listing.add(explanation)
            rows = groups[name]
            for record in rows[:5]:
                listing.add(self.record(record))
            if len(rows) > 5:
                more = Gtk.Expander(label=f"Show {len(rows) - 5} more")
                extra = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
                for record in rows[5:]:
                    extra.add(self.record(record))
                more.add(extra)
                listing.add(more)
            if not rows:
                listing.add(label("No matching entries in this snapshot. Check Sources for coverage."))
            listing.show_all()

        def changed(control, name):
            if control.get_active():
                populate(name)

        group = None
        for name, hint in SUMMARY.items():
            control = Gtk.RadioButton.new_with_label_from_widget(group, f"{name} ({len(groups[name])})")
            control.set_mode(False)
            control.set_tooltip_text(hint)
            if name == self.summary_filter:
                control.set_active(True)
            control.connect("toggled", changed, name)
            controls.pack_start(control, True, True, 0)
            group = control
        populate(self.summary_filter)

    def add_records(self, page, records, history_label, *, inside_workspace=False):
        for title, subset in (
                ("Needs attention", sorted(filter(priority, records), key=priority, reverse=True)),
                (history_label, sorted((record for record in records if not priority(record)),
                                       key=lambda record: timestamp(record.get("updated_at", "")), reverse=True))):
            if subset:
                page.add(label(f"{title} ({len(subset)})", heading=True))
            for record in subset:
                page.add(self.record(record, inside_workspace=inside_workspace))

    def render_queue(self):
        page = self.content("Queue")
        if not self.snapshot:
            return
        records = [record for record in self.records if record["kind"] == "Queue"]
        if not self.snapshot["queueConfigured"]:
            page.add(label("Choose a queue in Connection settings, then refresh."))
        elif self.snapshot.get("queueState") == "partial":
            missing = ", ".join(self.snapshot["unavailable"])
            page.add(label(f"Partial results · {missing} unavailable. Last seen requests may have changed."))
        elif not self.snapshot["online"]:
            page.add(label("Queue unavailable. Last seen requests may have changed."))
        elif not records:
            page.add(label("No requests in this snapshot."))
        if records:
            bar = Gtk.Box(spacing=8)
            bar.pack_start(label(f"Requests in snapshot ({len(records)})", heading=True), True, True, 0)
            toggle = Gtk.CheckButton(label="Needs attention only", active=self.attention_only)
            bar.add(toggle)
            page.add(bar)
            listing = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            page.add(listing)

            def populate(*_):
                self.attention_only = toggle.get_active()
                for child in listing.get_children():
                    child.destroy()
                visible = list(filter(priority, records)) if self.attention_only else records
                if visible:
                    self.add_records(listing, visible, "Last seen requests" if self.snapshot.get("queueState") == "offline" else "Other requests")
                else:
                    listing.add(label("No requests flagged in this snapshot. Clear the filter to see all requests."))
                listing.show_all()

            toggle.connect("toggled", populate)
            populate()
        page.show_all()

    def render_sources(self):
        page = self.content("Sources")
        if not self.snapshot:
            return
        sources = self.snapshot["sources"]
        page.add(label(f"Sources checked ({len(sources)})", heading=True))
        page.add(label("Checked is the time of the last attempt. Off and unavailable sources are included."))
        descriptions = {
            "Approval queue": "Script approvals and checked results from the queue account.",
            "Agent requests": "Questions, tasks and sign-ins from the queue account.",
            "Delegations": "Incoming and outgoing assignments from a local JSON file.",
            "Local history": "Recent request excerpts on this computer. Session history cannot confirm progress.",
            "SSH history": "Recent request excerpts from the SSH account, including potentially private text.",
            "Agent register": "Task files written by agents or operators in the configured directory.",
            "Repositories": "Local Git status and recent commits, even when the queue uses SSH.",
        }
        for source in sources:
            page.add(Gtk.Separator())
            page.add(label(f"{source['label']} · {source['device']}", heading=True))
            if source["label"] in descriptions:
                page.add(label(descriptions[source["label"]]))
            page.add(label(source["status"] + " · Checked " + date(source["checked"])))
        page.add(label("Set up local history and repositories under Configure. Manage SSH history in Connection settings."))
        page.show_all()

    def record(self, record, *, inside_workspace=False):
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        workspace = record.get("workspace") or "Unassigned"
        prefix = status(record) if inside_workspace else f"{status(record)} · {workspace}"
        expander = Gtk.Expander(label=prefix + " · " + record["title"])
        title = expander.get_label_widget()
        title.set_ellipsize(Pango.EllipsizeMode.END)
        title.set_tooltip_text(prefix + " · " + record["title"])
        card.add(expander)
        hint = record.get("blocker") or record.get("decision") or record.get("next_step")
        if priority(record) and hint and record["kind"] != "Queue":
            card.add(label(hint))
        details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, border_width=8)
        expander.add(details)
        fields = [
            ("Workspace", workspace), ("Source", record.get("source") or record["kind"]),
            ("Owner", record.get("owner")), ("Agent", record.get("agent")), ("From", record.get("from")),
            ("Source time", date(record.get("updated_at", "")) if record.get("updated_at") else None),
            ("Last verified", date(record["verified_at"]) if record.get("verified_at") else
             "Unverified or not recorded" if record["kind"] != "Queue" else None),
            ("Result checked", date(record["resultChecked"]) if record.get("resultChecked") else None),
            ("Blocker", record.get("blocker")), ("Decision needed", record.get("decision")),
            ("Next action", record.get("next_step")),
            ("Evidence", None if record["kind"] == "Queue" else record.get("evidence") or "Not recorded"),
        ]
        for name, value in record.get("release", {}).items():
            fields.append((RELEASE_LABELS[name], value))
        for name, value in fields:
            if value:
                detail = label(f"{name}\n{value}")
                detail.set_selectable(True)
                details.add(detail)
        if record["kind"] == "Local work":
            details.add(button("Edit item…", lambda: self.edit_item(record)))
        if record["kind"] == "Queue":
            details.add(button("Select in Agent inbox",
                               lambda: self.parent.guarded(self.parent.show_inbox_request, record["requestId"])))
        if not inside_workspace:
            details.add(button("Open workspace", lambda: self.show(workspace)))
        return card

    def edit_item(self, record):
        dialog = Gtk.Dialog(title="Edit local work item", transient_for=self.parent, modal=True)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Save", Gtk.ResponseType.OK)
        dialog.set_default_size(620, 480)
        scroll = Gtk.ScrolledWindow()
        dialog.get_content_area().pack_start(scroll, True, True, 0)
        grid = Gtk.Grid(column_spacing=12, row_spacing=8, border_width=12)
        scroll.add(grid)
        entries = {}
        error = label("")
        for index, (key, title) in enumerate(work_state.EDIT_FIELDS.items()):
            if key == "state":
                widget = Gtk.ComboBoxText()
                for state in work_state.STATES:
                    widget.append(state, state)
                widget.set_active_id(record[key])
                getter = widget.get_active_id
            elif key in ("evidence", "next_step", "blocker", "decision"):
                widget = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR)
                buf = widget.get_buffer()
                buf.set_text(record[key])
                getter = lambda buf=buf: buf.get_text(*buf.get_bounds(), True)
            else:
                widget = Gtk.Entry(text=record[key], max_length=work_state.EDIT_LIMITS[key])
                getter = widget.get_text
            widget.set_hexpand(True)
            title_label = label(title)
            title_label.set_mnemonic_widget(widget)
            grid.attach(title_label, 0, index, 1, 1)
            grid.attach(widget, 1, index, 1, 1)
            entries[key] = getter
        dialog.get_content_area().add(error)
        dialog.show_all()
        try:
            while dialog.run() == Gtk.ResponseType.OK:
                values = {key: getter() for key, getter in entries.items()}
                try:
                    work_state.edit(dict(values, id=record["id"], revision=record["revision"]))
                except (ValueError, OSError, sqlite3.Error) as exc:
                    error.set_text(str(exc))
                    continue
                self.show(values["workspace"].strip() or "Unassigned")
                self.refresh()
                break
        finally:
            dialog.destroy()
