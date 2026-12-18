import csv
from datetime import UTC, datetime

import pytest

from nodelink.core.contracts import DeviceInfo
from nodelink.protocols.lumaseq import SequencerMode, SequencerState
from nodelink.protocols.lumaseq_timing import LedTiming
from nodelink.verification.evaluate import evaluate_pattern
from nodelink.verification.results import (
    CheckResult,
    SuiteOptions,
    SuiteReport,
    Verdict,
    export_report_csv,
)


def capture(mode=SequencerMode.CHASE, interval=100, error=0):
    steps = (1, 2, 4, 8) if mode == SequencerMode.CHASE else (5, 10)
    return tuple(
        LedTiming(steps[i % len(steps)], True, i + 11, 2000 + i * (interval + error))
        for i in range(8)
    )


@pytest.mark.parametrize("mode", [SequencerMode.CHASE, SequencerMode.PAIRS])
def test_complete_cycle_and_each_board_interval_are_checked(mode):
    result = evaluate_pattern(
        "pattern", mode, 100, capture(mode), LedTiming(0, False, 10, 1000), SuiteOptions()
    )
    assert result.verdict == Verdict.PASS
    assert result.sample_count == 8
    assert result.mean_ms == result.min_ms == result.max_ms == 100
    assert result.max_error_ms == 0


def test_tolerance_uses_every_interval_including_boundary():
    anchor = LedTiming(0, False, 10, 1000)
    assert (
        evaluate_pattern(
            "x", SequencerMode.CHASE, 100, capture(error=20), anchor, SuiteOptions(tolerance_ms=20)
        ).verdict
        == Verdict.PASS
    )
    result = evaluate_pattern(
        "x", SequencerMode.CHASE, 100, capture(error=21), anchor, SuiteOptions(tolerance_ms=20)
    )
    assert result.verdict == Verdict.FAIL
    assert result.max_error_ms == 21


def test_missing_data_is_not_interpolated_or_counted_as_a_slow_step():
    samples = list(capture())
    samples.pop(3)
    result = evaluate_pattern(
        "x", SequencerMode.CHASE, 100, samples, LedTiming(0, False, 10, 1000), SuiteOptions()
    )
    assert result.verdict == Verdict.INCONCLUSIVE
    assert result.missing_reports == 1
    assert result.max_error_ms == 0
    incomplete = evaluate_pattern(
        "x", SequencerMode.CHASE, 100, (), LedTiming(0, False, 10, 1000), SuiteOptions()
    )
    assert incomplete.verdict == Verdict.INCONCLUSIVE


def test_wrong_observed_order_fails_even_when_some_other_data_is_missing():
    samples = list(capture())
    samples[3] = LedTiming(1, True, samples[3].sequence, samples[3].uptime_ms)
    result = evaluate_pattern(
        "x", SequencerMode.CHASE, 100, samples, LedTiming(0, False, 10, 1000), SuiteOptions()
    )
    assert result.verdict == Verdict.FAIL
    assert "LED order" in result.details
    assert (
        evaluate_pattern(
            "x",
            SequencerMode.CHASE,
            100,
            capture(),
            LedTiming(0, False, 10, 1000),
            SuiteOptions(),
            overflow=True,
        ).verdict
        == Verdict.INCONCLUSIVE
    )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"tolerance_ms": -1},
        {"tolerance_ms": float("nan")},
        {"tolerance_ms": float("inf")},
        {"intervals": ()},
        {"intervals": (100, 100)},
        {"intervals": (150,)},
        {"sample_count": 7},
        {"sample_count": 100},
        {"operation_timeout": 0},
    ],
)
def test_invalid_options_are_rejected(kwargs):
    with pytest.raises(ValueError):
        SuiteOptions(**kwargs)


def test_csv_includes_identity_tolerance_original_settings_and_escaped_details(tmp_path):
    now = datetime.now(UTC)
    report = SuiteReport(
        "run-1",
        DeviceInfo("ble:A", 'Board, "A"', "AA", "ble"),
        now,
        now,
        SuiteOptions(),
        (
            CheckResult(
                "Timing",
                Verdict.FAIL,
                'A "quote", comma\nand newline',
                8,
                0,
                100,
                125,
                125,
                125,
                25,
            ),
        ),
        SequencerState(SequencerMode.PAIRS, False, 700, 2),
    )
    path = tmp_path / "results.csv"
    export_report_csv(path, report)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert rows[0]["device_id"] == "ble:A"
    assert rows[0]["details"] == report.results[0].details
    assert rows[0]["overall"] == "Fail"
    assert rows[0]["tolerance_ms"] == "20.0"
    assert rows[0]["original_interval_ms"] == "700"
    assert rows[0]["max_error_ms"] == "25"


def test_start_must_begin_at_the_first_led_when_no_start_report_is_missing():
    samples = tuple(LedTiming((2, 4, 8, 1)[i % 4], True, 11 + i, 2000 + i * 100) for i in range(8))
    result = evaluate_pattern(
        "x", SequencerMode.CHASE, 100, samples, LedTiming(0, False, 10, 1000), SuiteOptions()
    )
    assert result.verdict == Verdict.FAIL
    assert "Start:" in result.details
