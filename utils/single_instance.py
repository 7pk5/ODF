"""
Single-instance support.

The first ODF process listens on a local socket (a named pipe on Windows, a
Unix socket elsewhere). A later launch connects, sends a command and exits:

    main.py            → "show"    bring the running window forward
    main.py --toggle   → "toggle"  show or hide it (what the hotkey runs)

This is what makes a desktop-level shortcut work on Linux/Wayland, where apps
are not allowed to listen to keys typed into other apps.
"""

import getpass
import logging

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

log = logging.getLogger(__name__)

COMMANDS = {b"show", b"toggle"}


def server_name() -> str:
    try:
        user = getpass.getuser()
    except Exception:
        user = "user"
    return f"odf-{user}"


def send_to_running(command: str, timeout_ms: int = 500) -> bool:
    """Send a command to an already-running ODF. True if one received it.
    Needs a Q(Core)Application to exist."""
    sock = QLocalSocket()
    sock.connectToServer(server_name())
    if not sock.waitForConnected(timeout_ms):
        return False
    sock.write(command.encode())
    sock.flush()
    sock.waitForBytesWritten(timeout_ms)
    sock.disconnectFromServer()
    return True


class InstanceServer(QObject):
    """Listens for commands from later launches; emits them on the GUI thread."""

    command = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.server = QLocalServer(self)
        name = server_name()
        if not self.server.listen(name):
            # a crashed ODF can leave a stale socket file behind
            QLocalServer.removeServer(name)
            if not self.server.listen(name):
                log.warning("Single-instance server failed: %s", self.server.errorString())
                return
        self.server.newConnection.connect(self._on_connection)
        log.info("Listening for launches on %s", self.server.fullServerName())

    def _on_connection(self):
        while self.server.hasPendingConnections():
            sock = self.server.nextPendingConnection()
            sock.readyRead.connect(lambda s=sock: self._read(s))
            sock.disconnected.connect(sock.deleteLater)

    def _read(self, sock):
        data = bytes(sock.readAll()).strip()
        if data in COMMANDS:
            self.command.emit(data.decode())
