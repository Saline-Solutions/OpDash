"""Run a reviewed command in a GTK task dialog with a private controlling tty."""
import codecs
import errno
import fcntl
import os
import re
import struct
import subprocess
import sys
import termios

# Child entry point: acquire the new session's controlling tty before exec.
if __name__ == "__main__":
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)
    os.execvp(sys.argv[1], sys.argv[1:])

from gi.repository import GLib, Gtk


def run(parent, title, command):
    dialog = Gtk.Dialog(title=title, transient_for=parent, modal=True)
    dialog.set_default_size(670, 390)
    box = dialog.get_content_area()
    box.set_border_width(12)
    box.set_spacing(8)
    status = Gtk.Label(label="Running…", xalign=0)
    box.add(status)
    output = Gtk.TextView(editable=False, cursor_visible=False, monospace=True,
                          wrap_mode=Gtk.WrapMode.WORD_CHAR)
    scroll = Gtk.ScrolledWindow()
    scroll.add(output)
    box.pack_start(scroll, True, True, 0)
    controls = Gtk.Box(spacing=6)
    entry = Gtk.Entry(placeholder_text="Reply to the current prompt", visibility=False)
    entry.set_input_purpose(Gtk.InputPurpose.PASSWORD)
    send = Gtk.Button(label="Send reply")
    controls.pack_start(entry, True, True, 0)
    controls.add(send)
    box.add(controls)
    interrupt = Gtk.Button(label="Interrupt")
    dialog.get_action_area().add(interrupt)
    close = dialog.add_button("Close", Gtk.ResponseType.CLOSE)
    close.set_sensitive(False)
    master, slave = os.openpty()
    try:
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
        child = subprocess.Popen([sys.executable, __file__, *command], stdin=slave, stdout=slave,
                                 stderr=slave, start_new_session=True, env=dict(os.environ, TERM="dumb"))
    except BaseException:
        os.close(master)
        dialog.destroy()
        raise
    finally:
        os.close(slave)
    os.set_blocking(master, False)
    decoder = codecs.getincrementaldecoder("utf8")("replace")
    buffer = output.get_buffer()
    mark = buffer.create_mark(None, buffer.get_end_iter(), False)
    def append(data):
        value = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", data.replace("\r\n", "\n").replace("\r", "\n"))
        buffer.insert(buffer.get_end_iter(), value.replace("\x00", ""))
        excess = buffer.get_char_count() - 100000
        if excess > 0:
            buffer.delete(buffer.get_start_iter(), buffer.get_iter_at_offset(excess))
        output.scroll_mark_onscreen(mark)

    def poll():
        # Bound each dispatch so verbose jobs leave time for GTK input.
        for _ in range(16):
            try:
                data = os.read(master, 8192)
            except BlockingIOError:
                break
            except OSError as exc:
                if exc.errno != errno.EIO:
                    raise
                data = b""
            if not data:
                break
            append(decoder.decode(data))
        else:
            return True
        code = child.poll()
        if code is None:
            return True
        append(decoder.decode(b"", final=True))
        status.set_text("Completed successfully" if code == 0 else f"Finished with exit code {code}")
        entry.set_text("")
        controls.set_sensitive(False)
        interrupt.set_sensitive(False)
        close.set_sensitive(True)
        close.grab_focus()
        return False

    def write(data):
        if child.poll() is None:
            try:
                count = os.write(master, data)
                if count != len(data):
                    status.set_text("Only part of the reply was sent. Check the prompt.")
            except OSError as exc:
                status.set_text(str(exc))

    def reply(*_):
        data = entry.get_text()
        entry.set_text("")
        write((data + "\n").encode())

    entry.set_max_length(512)
    entry.connect("activate", reply)
    send.connect("clicked", reply)
    interrupt.connect("clicked", lambda *_: write(b"\x03"))
    dialog.connect("delete-event", lambda *_: child.poll() is None)
    source = GLib.timeout_add(45, poll)
    dialog.show_all()
    entry.grab_focus()
    try:
        while True:
            dialog.run()
            if child.poll() is not None:
                return child.returncode
    finally:
        if GLib.MainContext.default().find_source_by_id(source):
            GLib.source_remove(source)
        os.close(master)
        dialog.destroy()
