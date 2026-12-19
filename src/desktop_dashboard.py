"""Configure native dashboard sources and refresh the inbox queue."""
import json
import os
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk
import repository_view


TASK_STATES = ("Posted", "Awaiting pickup", "Picked up", "Blocked", "Reported complete",
               "Verified complete", "Superseded")


def task_register_page(parent):
    page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    setting = config / "opdash" / "task-register-path"
    chooser = Gtk.FileChooserButton(title="Choose local task register",
                                    action=Gtk.FileChooserAction.OPEN)
    page.pack_start(chooser, False, False, 0)
    selector = Gtk.ComboBoxText()
    page.pack_start(selector, False, False, 0)
    cached = []

    def render(*_):
        selected = selector.get_active_text() if selector.get_active() > 0 else None
        entries = []
        opened = 0
        for task in cached:
            owner = task["workspace"]
            sender = task.get("from")
            if selected and selected not in (owner, sender):
                continue
            direction = ("Incoming" if owner == selected else "Outgoing") if selected else "Assignment"
            opened += task["state"] not in ("Reported complete", "Verified complete", "Superseded")
            entries.append(f"{direction} · {task['state']}\n{task['task']}\nOwner: {owner}"
                           + (f" · From: {sender}" if sender else "")
                           + f"\nNext: {task.get('next') or 'None recorded'}"
                           + f"\nEvidence: {task.get('evidence') or 'None recorded'}")
        details.get_buffer().set_text(f"{opened} open\n\n" + "\n\n".join(entries))

    selector.connect("changed", render)
    details = Gtk.TextView(editable=False, wrap_mode=Gtk.WrapMode.WORD_CHAR)
    scroll = Gtk.ScrolledWindow()
    scroll.add(details)
    page.pack_start(scroll, True, True, 0)

    def refresh(*_, save=False):
        filename = chooser.get_filename()
        try:
            if save and filename:
                setting.parent.mkdir(parents=True, exist_ok=True)
                setting.write_text(filename, encoding="utf-8")
            if filename:
                tasks = json.loads(Path(filename).read_text(encoding="utf-8"))
                if not isinstance(tasks, list):
                    raise ValueError("Expected a JSON array of tasks.")
                names = set()
                for index, task in enumerate(tasks, 1):
                    fields = ("workspace", "task", "state")
                    if not isinstance(task, dict) or not all(
                            isinstance(task.get(key), str) and task[key].strip() for key in fields):
                        raise ValueError(f"Task {index} requires workspace, task and state.")
                    if task["state"] not in TASK_STATES:
                        raise ValueError(f"Task {index} state must be one of " + ", ".join(TASK_STATES))
                    names.add(task["workspace"])
                    sender = task.get("from")
                    if sender:
                        if not isinstance(sender, str):
                            raise ValueError(f"Task {index} sender must be a workspace name.")
                        names.add(sender)
                selected = selector.get_active_text()
                cached[:] = tasks
                selector.remove_all()
                choices = ["All workspaces", *sorted(names)]
                for choice in choices:
                    selector.append_text(choice)
                selector.set_active(choices.index(selected) if selected in choices else 0)
                render()
                return
            else:
                message = "Choose a local JSON task register."
        except (ValueError, OSError) as error:
            message = f"Task register unavailable: {error}"
        cached.clear()
        selector.remove_all()
        details.get_buffer().set_text(message)

    if setting.is_file():
        try:
            chooser.set_filename(setting.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    chooser.connect("file-set", lambda *_: refresh(save=True))
    reload_button = Gtk.Button(label="Reload register")
    reload_button.connect("clicked", refresh)
    page.pack_start(reload_button, False, False, 0)
    refresh()
    return page


def show(parent, rows, online, profile):
    dialog = Gtk.Dialog(title="Configure dashboard", transient_for=parent, modal=True)
    dialog.add_button("Close", Gtk.ResponseType.CLOSE)
    dialog.add_button("Refresh queue", Gtk.ResponseType.APPLY)
    dialog.set_default_size(620, 500)
    area = dialog.get_content_area()
    area.set_border_width(12)
    area.set_spacing(8)

    tabs = Gtk.Notebook()
    area.pack_start(tabs, True, True, 0)
    area = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    tabs.append_page(area, Gtk.Label(label="Overview"))
    tabs.append_page(task_register_page(dialog), Gtk.Label(label="Delegations"))
    tabs.append_page(repository_view.page(dialog), Gtk.Label(label="Repositories"))

    connection = (f"Queue · {profile['user']}@{profile['host']}"
                  if profile else "Queue · not configured")
    area.pack_start(Gtk.Label(label=connection, xalign=0), False, False, 0)

    history = Gtk.CheckButton(label="Include recent local Codex and Claude Code requests")
    history.set_active(bool(parent.options.get("local_history")))
    area.add(history)
    area.add(Gtk.Label(label="Excerpts may contain private text. Reopen Dashboard after changes.", xalign=0))
    partial = parent.dashboard_queue.state == "partial"
    if partial:
        area.add(Gtk.Label(label="Partial results. Counts include only available queues.", xalign=0))
        rows = [row for row in rows if parent.dashboard_queue.available(row["id"])]
    counts = {name: 0 for name in ("pending", "interrupted", "done", "rejected")}
    for item in rows:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    grid = Gtk.Grid(column_spacing=12, row_spacing=6)
    area.pack_start(grid, False, False, 0)
    for index, (name, count) in enumerate(counts.items()):
        label = Gtk.Label(label=f"{name.title()}\n{count}", xalign=0)
        label.set_selectable(True)
        grid.attach(label, index % 2, index // 2, 1, 1)

    sections = []
    if rows:
        sections.append("Queue\n" + "\n".join(
            f"#{item['id']} · {item['status']} · {item['title']}" for item in rows[:12]))
    elif partial:
        sections.append("Queue\nSome requests could not be checked.")
    elif online:
        sections.append("Queue\nNo queued requests.")
    else:
        sections.append("Queue\nQueue status is unavailable. Configure the connection and refresh the inbox.")
    details = Gtk.TextView(editable=False, cursor_visible=False, wrap_mode=Gtk.WrapMode.WORD_CHAR)
    details.get_buffer().set_text("\n\n".join(sections))
    scroll = Gtk.ScrolledWindow()
    scroll.set_min_content_height(240)
    scroll.add(details)
    area.pack_start(scroll, True, True, 0)
    dialog.show_all()
    response = dialog.run()
    enabled = history.get_active()
    dialog.destroy()
    if enabled != parent.options.get("local_history", False):
        parent.save_option("local_history", enabled)
    return response == Gtk.ResponseType.APPLY
