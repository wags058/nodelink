import os

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import pytest
from PySide6.QtWidgets import QApplication


def pytest_addoption(parser):
    parser.addoption("--run-hardware", action="store_true", default=False)
    parser.addoption("--device", default=None, help="Exact BLE address of the test board")


def pytest_configure(config):
    if config.getoption("--run-hardware") and not config.getoption("--device"):
        raise pytest.UsageError("--run-hardware requires --device with an explicit board address")


def pytest_collection_modifyitems(config, items):
    if not config.getoption("--run-hardware"):
        skip = pytest.mark.skip(reason="Hardware tests require --run-hardware --device ADDRESS")
        for item in items:
            if "hardware" in item.keywords:
                item.add_marker(skip)


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])
