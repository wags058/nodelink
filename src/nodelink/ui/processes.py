"""Shared Python worker setup and newline-delimited JSON output.

Feature stores own their signals, cancellation and completion rules. This
module only configures the interpreter and decodes their stdout protocol.
"""

import json
import sys
from pathlib import Path

from PySide6.QtCore import QProcessEnvironment


def configure_python_process(process, *, environment=None, remove_environment=()):
    """Use console Python even when NodeLink was launched with pythonw."""
    executable = Path(sys.executable)
    if executable.name.lower() == "pythonw.exe":
        executable = executable.with_name("python.exe")
    process.setProgram(str(executable))
    env = QProcessEnvironment.systemEnvironment()
    env.insert("PYTHONUNBUFFERED", "1")
    env.insert("PYTHONIOENCODING", "utf-8")
    for name in remove_environment:
        env.remove(name)
    for name, value in (environment or {}).items():
        env.insert(name, value)
    process.setProcessEnvironment(env)


class JsonLineReader:
    """Keep partial bytes until a complete UTF-8 JSON object arrives.

    Worker stdout can include library diagnostics. Ignore non-JSON lines
    and JSON values other than objects; callers consume event dictionaries.
    Use a separate reader per process and reset it before reusing a process.
    """

    def __init__(self):
        self._buffer = b""

    def reset(self):
        self._buffer = b""

    def feed(self, data):
        lines = (self._buffer + data).split(b"\n")
        self._buffer = lines.pop()
        events = []
        for line in lines:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict):
                events.append(event)
        return events
