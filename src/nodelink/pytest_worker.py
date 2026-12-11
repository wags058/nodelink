"""Child-process entry point for pytest with cooperative cancellation."""

import _thread
import sys
import threading
from pathlib import Path


def main():
    import pytest

    cancel_file = Path(sys.argv[1])
    done = threading.Event()

    def watch():
        while not done.wait(0.1):
            if cancel_file.exists():
                _thread.interrupt_main()
                return

    thread = threading.Thread(target=watch, daemon=True)
    thread.start()
    try:
        return pytest.main(sys.argv[2:])
    finally:
        done.set()


if __name__ == "__main__":
    raise SystemExit(main())
