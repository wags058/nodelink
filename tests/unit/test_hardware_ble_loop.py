import asyncio
import threading

import pytest

from tests.hardware import _ble_loop


def test_ble_checks_own_a_separate_loop_and_close_it():
    main_thread = threading.get_ident()

    async def check():
        return threading.get_ident(), asyncio.get_running_loop()

    worker_thread, loop = _ble_loop.run_ble(check())
    assert worker_thread != main_thread
    assert loop.is_closed()


def test_timeout_runs_board_cleanup():
    cleaned = threading.Event()

    async def check():
        try:
            await asyncio.Event().wait()
        finally:
            cleaned.set()

    with pytest.raises(TimeoutError):
        _ble_loop.run_ble(check(), timeout=0.01)
    assert cleaned.is_set()


def test_interrupt_cancels_the_ble_task_and_waits_for_cleanup(monkeypatch):
    started, cleaned = threading.Event(), threading.Event()

    async def check():
        try:
            started.set()
            await asyncio.Event().wait()
        finally:
            cleaned.set()

    def interrupt(futures, timeout):
        assert started.wait(2)
        raise KeyboardInterrupt

    monkeypatch.setattr(_ble_loop, "wait", interrupt)
    with pytest.raises(KeyboardInterrupt):
        _ble_loop.run_ble(check())
    assert cleaned.is_set()
