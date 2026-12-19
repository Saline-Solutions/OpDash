"""Run a reviewed command in the desktop terminal, keeping its TTY private."""
import json
import os
import socket
import subprocess
import sys
import tempfile


def run(title, command):
    # Terminal launchers can return before their window opens. Wait for the
    # child itself, never infer a decision from the launcher's exit status.
    import desktop_core as app
    with tempfile.TemporaryDirectory(prefix="opdash-", dir="/tmp") as folder:
        address = os.path.join(folder, "session")
        with socket.socket(socket.AF_UNIX) as listener:
            listener.bind(address)
            listener.listen(1)
            listener.settimeout(30)
            app.terminal([sys.executable, "-I", os.path.abspath(__file__), address])
            try:
                connection, _ = listener.accept()
            except socket.timeout as exc:
                raise ValueError("Terminal did not connect. Check your desktop terminal installation.") from exc
        with connection:
            connection.settimeout(None)
            connection.sendall(json.dumps([title, command]).encode())
            connection.shutdown(socket.SHUT_WR)
            with connection.makefile("rb") as stream:
                result = stream.readline(32)
            if not result.endswith(b"\n"):
                raise ValueError("Terminal closed before reporting the outcome. Check the target before retrying.")
            return int(result)


def session(address):
    with socket.socket(socket.AF_UNIX) as connection:
        connection.connect(address)
        with connection.makefile("rb") as stream:
            title, command = json.load(stream)
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            return 1
        print("OpDash ·", title, flush=True)
        try:
            # Inherit the terminal directly. No input or output passes back
            # to the client. SSH and sudo manage their own prompts and echo.
            code = subprocess.call(command)
        except KeyboardInterrupt:
            code = 130
        except OSError as exc:
            print(exc, file=sys.stderr)
            code = 127
        connection.sendall(f"{code}\n".encode())
        return code


if __name__ == "__main__":
    sys.exit(session(sys.argv[1]))
