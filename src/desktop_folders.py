"""Manage exact file destinations for one local or SSH queue profile."""
from pathlib import Path

from gi.repository import Gdk, Gio, GLib, Gtk

import desktop_remote as remote


def open_file_manager(uri):
    manager = Gio.AppInfo.get_default_for_type("inode/directory", False)
    if not manager or not manager.launch_uris([uri], None):
        raise ValueError("Could not open the desktop file manager. You can use this picker instead.")


def pick_folder(parent, profile, start):
    local = profile.get("transport") == "local"
    target = "this computer" if local else f"{profile['user']}@{profile['host']}"
    picker = Gtk.FileChooserDialog(title=f"Add or create a folder on {target}",
                                   transient_for=parent, modal=True, action=Gtk.FileChooserAction.SELECT_FOLDER)
    picker.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Use folder", Gtk.ResponseType.ACCEPT)
    picker.set_local_only(local)
    extra = Gtk.Box(spacing=8)
    hint = Gtk.Label(xalign=0, wrap=True)
    extra.pack_start(hint, True, True, 0)
    manager = Gtk.Button.new_from_icon_name("document-open-symbolic", Gtk.IconSize.BUTTON)
    manager.set_tooltip_text("Open this location in the default file manager")
    manager.get_accessible().set_name("Open in file manager")
    extra.add(manager)
    extra.show_all()
    picker.set_extra_widget(extra)

    def location_changed(*_):
        # A remote picker can also show local places. Only enable creation on the target.
        try:
            remote.browser_folder(profile, picker.get_current_folder_uri(), allow_root=True)
        except ValueError:
            picker.set_create_folders(False)
            manager.set_sensitive(False)
            hint.set_text(f"Browse to a folder on {target} to create a folder there.")
        else:
            picker.set_create_folders(True)
            manager.set_sensitive(True)
            hint.set_text("Select a folder or use Create Folder beside the path. Creation takes effect immediately.")

    def open_location(*_):
        try:
            uri = picker.get_current_folder_uri()
            remote.browser_folder(profile, uri, allow_root=True)
            open_file_manager(uri)
        except (ValueError, OSError, GLib.Error) as exc:
            hint.set_text(str(exc))

    picker.connect("current-folder-changed", location_changed)
    manager.connect("clicked", open_location)
    try:
        location_changed()
        picker.set_current_folder_uri(remote.browser_uri(profile, start))
        if picker.run() == Gtk.ResponseType.ACCEPT:
            return remote.browser_folder(profile, picker.get_uri())
    finally:
        picker.destroy()


def choose(parent, roots, profile, options, save):
    """Return the chosen path. List changes take effect independently of sending."""
    local = profile.get("transport") == "local"
    target = f"{profile['user']}@{profile['host']}"
    dialog = Gtk.Dialog(title="Choose workspace and folder", transient_for=parent, modal=True)
    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    accept = dialog.add_button("Choose file", Gtk.ResponseType.OK)
    dialog.set_default_size(690, 450)
    box = dialog.get_content_area()
    box.set_border_width(12)
    box.set_spacing(8)
    location = f"This computer · {profile['user']}" if local else f"SSH server · {target}"
    box.add(Gtk.Label(label=location, xalign=0, selectable=True))
    hint = ("Drag a folder here from your file manager." if local else
            "Drag an SFTP folder here from your file manager or enter a full path on this server.")
    box.add(Gtk.Label(label=hint, xalign=0, wrap=True))
    actions = Gtk.Box(spacing=6)
    box.add(actions)
    browse = Gtk.Button(label="Add or create folder…")
    remove = Gtk.Button(label="Remove from list")
    remove.set_tooltip_text("Remove only the selected destination. Files and folders stay on disk.")
    for button in (browse, remove):
        actions.add(button)
    entry = Gtk.Entry(placeholder_text=f"Full folder path on {profile['host']}")
    add = Gtk.Button(label="Add path")
    row = Gtk.Box(spacing=6)
    row.pack_start(entry, True, True, 0)
    row.add(add)
    manual = Gtk.Expander(label="Enter a full path manually")
    manual.add(row)
    box.add(manual)
    search = Gtk.SearchEntry(placeholder_text="Search destinations")
    box.add(search)
    model = Gtk.ListStore(str)
    view = Gtk.TreeView(model=model, headers_visible=False)
    view.append_column(Gtk.TreeViewColumn("Folder", Gtk.CellRendererText(), text=0))
    scroll = Gtk.ScrolledWindow()
    scroll.add(view)
    box.pack_start(scroll, True, True, 0)
    status = Gtk.Label(xalign=0, wrap=True, selectable=True)
    box.add(status)
    selection = view.get_selection()
    targets = remote.file_destinations(roots, options)

    def selected():
        _, pos = selection.get_selected()
        return model[pos][0] if pos is not None else None

    def changed(*_):
        active = selected() is not None
        remove.set_sensitive(active)
        accept.set_sensitive(active)

    def refresh(preferred=None):
        query = search.get_text().casefold()
        model.clear()
        for name in targets:
            if query in name.casefold():
                pos = model.append((name,))
                if name == preferred:
                    selection.select_iter(pos)
                    view.scroll_to_cell(model.get_path(pos), None, False, 0.0, 0.0)
        changed()

    def start():
        name = selected()
        if name:
            return targets[name][0]
        if roots:
            return roots[0]
        return str(Path.home()) if local else "/"

    def update(name, removing=False):
        nonlocal options, targets
        if not name:
            return
        updated = remote.update_folder(roots, options, name, remove=removing)
        if updated != options:
            save(updated)
        options = updated
        targets = remote.file_destinations(roots, options)
        search.set_text("")
        refresh(None if removing else name)
        if removing:
            status.set_text("Removed from this list. The folder and its files are unchanged.")
        else:
            entry.set_text("")
            status.set_text("Destination selected. No file has been sent.")

    def attempt(action):
        try:
            action()
        except (ValueError, OSError, GLib.Error) as exc:
            status.set_text(str(exc))

    def drop(_, context, x, y, data, info, timestamp):
        uris = data.get_uris() or []
        if len(uris) != 1:
            status.set_text("Drop one folder at a time.")
            return
        def check():
            name = remote.browser_folder(profile, uris[0])
            item = Gio.File.new_for_uri(uris[0])
            status.set_text("Checking folder…")
            def checked(file, result, *_):
                if not dialog.get_visible():
                    return
                def finish():
                    if file.query_info_finish(result).get_file_type() != Gio.FileType.DIRECTORY:
                        raise ValueError("Drop a folder here. Choose the file to send in the next step.")
                    update(name)
                attempt(finish)
            item.query_info_async("standard::type", Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS,
                                  GLib.PRIORITY_DEFAULT, None, checked)
        attempt(check)

    view.drag_dest_set(Gtk.DestDefaults.ALL, [], Gdk.DragAction.COPY)
    view.drag_dest_add_uri_targets()
    view.connect("drag-data-received", drop)
    selection.connect("changed", changed)
    view.connect("row-activated", lambda *_: dialog.response(Gtk.ResponseType.OK) if selected() else None)
    search.connect("changed", lambda *_: refresh(selected()))
    browse.connect("clicked", lambda *_: attempt(lambda: update(pick_folder(dialog, profile, start()))))
    add.connect("clicked", lambda *_: attempt(lambda: update(entry.get_text().strip().rstrip("/") or "/")))
    entry.connect("activate", lambda *_: add.clicked())
    remove.connect("clicked", lambda *_: attempt(lambda: update(selected(), removing=True)))
    status.set_text("List changes are saved for this connection. Removing a row keeps the folder on disk.")
    refresh()
    dialog.show_all()
    search.grab_focus()
    try:
        if dialog.run() == Gtk.ResponseType.OK and selected():
            name = selected()
            return name, targets[name]
    finally:
        dialog.destroy()
