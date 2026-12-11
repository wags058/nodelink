import pytest

from nodelink.app import load_extensions
from nodelink.core.contracts import TransportDefinition
from nodelink.core.registry import validate_plugins


def test_builtin_extensions_are_discovered():
    transports, profiles, features = load_extensions()
    assert {"ble"} <= {item.id for item in transports}
    assert {"lumaseq", "lumaseq.timing"} <= {item.id for item in profiles}
    assert {"overview", "lumaseq", "automated_tests", "diagnostics"} <= {item.id for item in features}


def test_duplicate_extensions_are_rejected():
    definition = TransportDefinition("ble", lambda: None)
    with pytest.raises(ValueError, match="duplicate"):
        validate_plugins([definition, definition], TransportDefinition)


def test_wrong_extension_type_is_rejected():
    with pytest.raises(TypeError):
        validate_plugins([object()], TransportDefinition)
