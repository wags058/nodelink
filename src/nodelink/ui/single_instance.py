"""A second launch activates the existing workbench instead of opening another."""

import getpass
import hashlib
from pathlib import Path

from PySide6.QtCore import QLockFile, QObject, QStandardPaths, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


class SingleInstance(QObject):
    activation_requested = Signal()

    def __init__(self, name=None, parent=None):
        super().__init__(parent)
        user_key = hashlib.sha256(getpass.getuser().encode()).hexdigest()[:16]
        self.name = name or f"nodelink-{user_key}"
        directory = Path(
            QStandardPaths.writableLocation(QStandardPaths.StandardLocation.TempLocation)
        )
        self.lock = QLockFile(str(directory / f"{self.name}.lock"))
        self.lock.setStaleLockTime(0)
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self.server.newConnection.connect(self._activate)
        self._owned = False

    def acquire(self):
        if not self.lock.tryLock(0):
            # The primary may still be constructing its window. Leave its lock alone.
            socket = QLocalSocket(self)
            socket.connectToServer(self.name)
            connected = socket.waitForConnected(1500)
            socket.abort()
            socket.deleteLater()
            if not connected:
                raise RuntimeError("NodeLink is already starting or running. Try again shortly.")
            return False
        self._owned = True
        # Only the lock owner can clear a stale Unix socket after a previous crash.
        QLocalServer.removeServer(self.name)
        if not self.server.listen(self.name):
            self.close()
            raise RuntimeError(f"Could not start NodeLink: {self.server.errorString()}")
        return True

    def _activate(self):
        while self.server.hasPendingConnections():
            socket = self.server.nextPendingConnection()
            socket.close()
            socket.deleteLater()
        self.activation_requested.emit()

    def close(self):
        if self._owned:
            self.server.close()
            self.lock.unlock()
            self._owned = False
