"""Main menu and offline GTK help. Only headings and paragraphs are needed."""
from pathlib import Path

from gi.repository import GLib, Gtk, Pango

from desktop_brand import brand
from desktop_update import installed


def chapters():
    result = {}
    for line in Path(__file__).with_name("user-guide.md").read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            section = line[3:]
            result[section] = []
        elif line.startswith("### "):
            paragraphs = []
            result[section].append((line[4:], paragraphs))
        elif line and not line.startswith("# "):
            paragraphs.append(line)
    return result


def matches(book, topic, query):
    terms = query.casefold().split()
    for name, blocks in book.items():
        if terms or name == topic:
            for heading, paragraphs in blocks:
                text = " ".join([name, heading, *paragraphs]).casefold()
                if all(term in text for term in terms):
                    yield name, heading, paragraphs


def guide(parent, topic):
    try:
        book = chapters()
    except (OSError, UnicodeError):
        warning = Gtk.MessageDialog(transient_for=parent, modal=True, message_type=Gtk.MessageType.ERROR,
                                    buttons=Gtk.ButtonsType.CLOSE, text="Could not open the offline guide.")
        warning.format_secondary_text("Reinstall the full desktop package to restore user-guide.md.")
        warning.run()
        warning.destroy()
        return
    dialog = Gtk.Dialog(title=brand()[0] + " User Guide", transient_for=parent, modal=True)
    dialog.set_default_size(660, 460)
    dialog.add_button("Close", Gtk.ResponseType.CLOSE)
    area = dialog.get_content_area()
    area.set_border_width(10)
    area.set_spacing(10)
    bar = Gtk.Box(spacing=8)
    topics = Gtk.ComboBoxText()
    for name in book:
        topics.append(name, name)
    topics.set_active_id(topic if topic in book else "Getting started")
    topics.get_accessible().set_name("Guide topic")
    bar.add(topics)
    search = Gtk.SearchEntry(placeholder_text="Search all topics")
    bar.pack_start(search, True, True, 0)
    area.add(bar)
    scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
    content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=9, border_width=10)
    scroll.add(content)
    area.pack_start(scroll, True, True, 0)

    def render(*_):
        for child in content.get_children():
            child.destroy()
        query = search.get_text().strip()
        topics.set_sensitive(not query)
        for name, heading, paragraphs in matches(book, topics.get_active_id(), query):
            title = (name + "  ·  " if query else "") + heading
            label = Gtk.Label(xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR)
            label.set_markup("<b>" + GLib.markup_escape_text(title) + "</b>")
            content.add(label)
            for paragraph in paragraphs:
                content.add(Gtk.Label(label=paragraph, xalign=0, selectable=True, wrap=True,
                                      wrap_mode=Pango.WrapMode.WORD_CHAR))
            content.add(Gtk.Separator())
        if not content.get_children():
            content.add(Gtk.Label(label="No matching topics. Try fewer words or clear the search.", wrap=True))
        content.show_all()
        scroll.get_vadjustment().set_value(0)

    search.connect("changed", render)
    topics.connect("changed", render)
    render()
    dialog.show_all()
    topics.grab_focus()
    try:
        dialog.run()
    finally:
        dialog.destroy()


def bind(window, commands):
    group = Gtk.AccelGroup()
    window.add_accel_group(group)
    for shortcut, _description, action in commands:
        key, mods = Gtk.accelerator_parse(shortcut)

        def run(*_, action=action):
            action()
            return True
        group.connect(key, mods, Gtk.AccelFlags.VISIBLE, run)


def shortcuts(parent, commands):
    dialog = Gtk.Dialog(title="Keyboard Shortcuts", transient_for=parent, modal=True)
    dialog.add_button("Close", Gtk.ResponseType.CLOSE)
    grid = Gtk.Grid(column_spacing=36, row_spacing=12, border_width=20)
    dialog.get_content_area().add(grid)
    for index, (shortcut, description, _) in enumerate(commands):
        key, mods = Gtk.accelerator_parse(shortcut)
        grid.attach(Gtk.Label(label=description, xalign=0), 0, index, 1, 1)
        grid.attach(Gtk.ShortcutLabel(accelerator=Gtk.accelerator_name(key, mods)), 1, index, 1, 1)
    dialog.show_all()
    dialog.run()
    dialog.destroy()


def about(parent):
    dialog = Gtk.AboutDialog(transient_for=parent, modal=True, program_name=brand()[0],
                             version=installed(), license_type=Gtk.License.APACHE_2_0,
                             comments="Review agent requests, run local scripts and check workspace activity.")
    dialog.run()
    dialog.destroy()


def main_menu(parent):
    menu = Gtk.Popover()
    actions = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, border_width=6)
    menu.add(actions)
    button = Gtk.MenuButton()
    button.set_image(Gtk.Image.new_from_icon_name("open-menu-symbolic", Gtk.IconSize.MENU))
    button.set_tooltip_text("Main Menu")
    button.get_accessible().set_name("Main Menu")
    button.set_popover(menu)

    def settings():
        if not parent.busy:
            parent.guarded(parent.settings)

    def help_page():
        topic = ("Agent inbox", "Scripts", "Dashboard")[parent.tabs.get_current_page()]
        if topic == "Dashboard" and parent.native_dashboard.stack.get_visible_child_name() == "Sources":
            topic = "Sources and activity"
        guide(parent, topic)

    def show_shortcuts():
        shortcuts(parent, commands)

    def choose(_item, action):
        menu.popdown()
        action()

    commands = [
        ("F1", "Help for this tab", help_page),
        ("F10", "Main Menu", lambda: button.set_active(True)),
        ("<Primary>comma", "Settings", settings),
        ("<Primary>question", "Keyboard Shortcuts", show_shortcuts),
    ]
    for i, name in enumerate(("Agent inbox", "Scripts", "Dashboard")):
        commands.append((f"<Alt>{i+1}", name, lambda i=i: parent.tabs.set_current_page(i)))
    bind(parent, commands)
    for title, action in (("Settings", settings), ("Help", help_page),
                          ("Keyboard Shortcuts", show_shortcuts), ("About " + brand()[0], lambda: about(parent))):
        item = Gtk.ModelButton(text=title)
        item.connect("clicked", choose, action)
        actions.add(item)
        if title == "Settings":
            parent.settings_button = item
    actions.show_all()
    return button
