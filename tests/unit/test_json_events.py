import json

import pytest

from nodelink.ui.processes import JsonLineReader


def test_worker_events_survive_every_possible_utf8_chunk_boundary():
    events = [{"message": "Board café — ready ✓"}, {"progress": 100}]
    payload = ("\n".join(json.dumps(event, ensure_ascii=False) for event in events) + "\n").encode()
    for split in range(len(payload) + 1):
        reader = JsonLineReader()
        assert reader.feed(payload[:split]) + reader.feed(payload[split:]) == events


def test_reader_waits_for_complete_lines_and_keeps_processes_separate():
    first, second = JsonLineReader(), JsonLineReader()
    assert first.feed(b'{"progress":') == []
    assert second.feed(b'{"message":"ready"}\r\n') == [{"message": "ready"}]
    assert first.feed(b'20}\n{"progress":30}') == [{"progress": 20}]
    assert first.feed(b"\n") == [{"progress": 30}]


@pytest.mark.parametrize(
    "noise",
    [
        b"library diagnostics",
        b"{malformed",
        b"null",
        b"[]",
        b"42",
        b'"text"',
        b'{"message":"\xff"}',
        b"",
    ],
)
def test_reader_ignores_non_event_output_and_recovers(noise):
    reader = JsonLineReader()
    assert reader.feed(noise + b'\n{"complete":true}\n') == [{"complete": True}]


def test_reset_discards_partial_output_before_another_run():
    reader = JsonLineReader()
    assert reader.feed(b'{"old":') == []
    reader.reset()
    assert reader.feed(b'{"new":true}\n') == [{"new": True}]
