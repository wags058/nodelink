from types import SimpleNamespace

import pytest
from PySide6.QtCore import QProcess

from nodelink.ui import processes

pytestmark = pytest.mark.gui


@pytest.mark.parametrize(
    "name, expected",
    [
        ("pythonw.exe", "python.exe"),
        ("PYTHONW.EXE", "python.exe"),
        ("python.exe", "python.exe"),
        ("python3", "python3"),
    ],
)
def test_worker_interpreter_supports_gui_launches(qapp, monkeypatch, tmp_path, name, expected):
    monkeypatch.setattr(processes, "sys", SimpleNamespace(executable=str(tmp_path / name)))
    process = QProcess()
    processes.configure_python_process(process)
    assert process.program() == str(tmp_path / expected)


def test_python_worker_environment_and_json_output(qapp, monkeypatch):
    monkeypatch.setenv("NODELINK_REMOVED_SETTING", "parent-only")
    monkeypatch.setenv("NODELINK_WORKER_SETTING", "parent")
    process = QProcess()
    processes.configure_python_process(
        process,
        environment={"NODELINK_WORKER_SETTING": "child"},
        remove_environment=("NODELINK_REMOVED_SETTING",),
    )
    code = (
        "import json, os, sys; "
        "print(json.dumps(dict(message='Board café — ready ✓', "
        "values={k: os.getenv(k) for k in "
        "['PYTHONUNBUFFERED', 'PYTHONIOENCODING', "
        "'NODELINK_WORKER_SETTING', 'NODELINK_REMOVED_SETTING']}), ensure_ascii=False)); "
        "print('separate diagnostic', file=sys.stderr)"
    )
    process.setArguments(["-c", code])
    try:
        process.start()
        assert process.waitForFinished(10000), process.errorString()
        assert process.exitCode() == 0
        events = processes.JsonLineReader().feed(bytes(process.readAllStandardOutput()))
        assert events == [
            {
                "message": "Board café — ready ✓",
                "values": {
                    "PYTHONUNBUFFERED": "1",
                    "PYTHONIOENCODING": "utf-8",
                    "NODELINK_WORKER_SETTING": "child",
                    "NODELINK_REMOVED_SETTING": None,
                },
            }
        ]
        assert b"separate diagnostic" in bytes(process.readAllStandardError())
    finally:
        if process.state() != QProcess.ProcessState.NotRunning:
            process.kill()
            process.waitForFinished(1000)
