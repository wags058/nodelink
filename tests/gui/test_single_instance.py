from uuid import uuid4

import pytest

from nodelink.ui.single_instance import SingleInstance
from tests.gui.test_window import qt_wait

pytestmark = pytest.mark.gui


def test_second_launch_activates_primary_without_owning_another_server(qapp):
    name = f"nodelink-test-{uuid4().hex}"
    primary = SingleInstance(name)
    secondary = SingleInstance(name)
    activations = []
    primary.activation_requested.connect(lambda: activations.append(True))
    try:
        assert primary.acquire()
        assert not secondary.acquire()
        qt_wait(lambda: activations)
        assert primary.server.isListening()
        assert not secondary.server.isListening()
        secondary.close()
        assert primary.server.isListening()
    finally:
        secondary.close()
        primary.close()
    replacement = SingleInstance(name)
    try:
        assert replacement.acquire()
    finally:
        replacement.close()
