"""Immutable suite options, progress, results, and CSV reports."""

import csv
import math
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from nodelink.core.contracts import DeviceInfo
from nodelink.protocols.lumaseq import INTERVALS_MS, SequencerState

ACTIVE_STATUSES = frozenset({"Starting", "Running", "Restoring"})


class Verdict(str, Enum):
    PASS = "Pass"
    FAIL = "Fail"
    INCONCLUSIVE = "Inconclusive"


@dataclass(frozen=True)
class SuiteOptions:
    tolerance_ms: float = 20.0
    intervals: tuple[int, ...] = (100, 500, 1000)
    sample_count: int = 8
    operation_timeout: float = 5.0

    def __post_init__(self):
        if not math.isfinite(self.tolerance_ms) or not 0 <= self.tolerance_ms <= 1000:
            raise ValueError("Timing tolerance must be between 0 and 1000 ms.")
        if (
            not self.intervals
            or len(set(self.intervals)) != len(self.intervals)
            or any(type(value) is not int or value not in INTERVALS_MS for value in self.intervals)
        ):
            raise ValueError("Choose distinct supported step intervals.")
        if type(self.sample_count) is not int or not 8 <= self.sample_count <= 32:
            raise ValueError("Capture between 8 and 32 reports per case.")
        if not math.isfinite(self.operation_timeout) or not 0 < self.operation_timeout <= 30:
            raise ValueError("Operation timeout must be positive and at most 30 seconds.")


@dataclass(frozen=True)
class CheckResult:
    name: str
    verdict: Verdict
    details: str
    sample_count: int = 0
    missing_reports: int = 0
    expected_interval_ms: int | None = None
    mean_ms: float | None = None
    min_ms: float | None = None
    max_ms: float | None = None
    max_error_ms: float | None = None


@dataclass(frozen=True)
class SuiteReport:
    run_id: str
    device: DeviceInfo
    started_at: datetime
    finished_at: datetime
    options: SuiteOptions
    results: tuple[CheckResult, ...]
    original: SequencerState | None
    cancelled: bool = False

    @property
    def verdict(self):
        if self.cancelled:
            return "Cancelled"
        if any(result.verdict == Verdict.FAIL for result in self.results):
            return Verdict.FAIL.value
        if not self.results or any(
            result.verdict == Verdict.INCONCLUSIVE for result in self.results
        ):
            return Verdict.INCONCLUSIVE.value
        return Verdict.PASS.value


@dataclass(frozen=True)
class SuiteUpdate:
    device_id: str
    run_id: str
    status: str
    current: str
    results: tuple[CheckResult, ...] = ()
    report: SuiteReport | None = None

    @property
    def active(self):
        return self.status in ACTIVE_STATUSES


def export_report_csv(path, report):
    fields = (
        "run_id",
        "device_id",
        "device_name",
        "address",
        "started_utc",
        "finished_utc",
        "overall",
        "tolerance_ms",
        "check",
        "verdict",
        "details",
        "sample_count",
        "missing_reports",
        "expected_interval_ms",
        "mean_ms",
        "min_ms",
        "max_ms",
        "max_error_ms",
        "original_mode",
        "original_running",
        "original_interval_ms",
    )
    original = report.original
    common = dict(
        run_id=report.run_id,
        device_id=report.device.id,
        device_name=report.device.name,
        address=report.device.address,
        started_utc=report.started_at.isoformat(),
        finished_utc=report.finished_at.isoformat(),
        overall=report.verdict,
        tolerance_ms=report.options.tolerance_ms,
        original_mode=original.mode.name if original else "",
        original_running=original.running if original else "",
        original_interval_ms=original.interval_ms if original else "",
    )
    with open(path, "w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for result in report.results:
            writer.writerow(
                dict(
                    common,
                    check=result.name,
                    verdict=result.verdict.value,
                    details=result.details,
                    sample_count=result.sample_count,
                    missing_reports=result.missing_reports,
                    expected_interval_ms=result.expected_interval_ms,
                    mean_ms=result.mean_ms,
                    min_ms=result.min_ms,
                    max_ms=result.max_ms,
                    max_error_ms=result.max_error_ms,
                )
            )
