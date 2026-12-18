"""Evaluate complete adjacent board reports without inferring missing edges."""

from statistics import mean

from nodelink.protocols.lumaseq import SequencerMode
from nodelink.protocols.lumaseq_timing import newer_timing
from nodelink.verification.results import CheckResult, Verdict


def evaluate_pattern(name, mode, interval_ms, samples, anchor, options, overflow=False):
    steps = (1, 2, 4, 8) if mode == SequencerMode.CHASE else (5, 10)
    missing = 0
    deltas = []
    failures = []
    previous = anchor
    for sample in samples:
        if not newer_timing(sample, previous):
            raise ValueError("Capture includes duplicate or out-of-order reports.")
        skipped = sample.missing_since(previous)
        missing += skipped
        if not sample.running or sample.mask not in steps:
            failures.append(f"Unexpected LED mask 0x{sample.mask:02X} or stopped playback.")
        if previous is anchor and skipped == 0 and sample.mask != steps[0]:
            failures.append(f"Start: expected LED mask 0x{steps[0]:02X}, got 0x{sample.mask:02X}.")
        # The anchor is a stopped snapshot. Do not time Start's first LED update.
        if previous is not anchor and skipped == 0:
            if previous.mask in steps and sample.mask in steps:
                expected_mask = steps[(steps.index(previous.mask) + 1) % len(steps)]
                if sample.mask != expected_mask:
                    failures.append(
                        f"LED order: expected 0x{expected_mask:02X}, got 0x{sample.mask:02X}."
                    )
            delta = sample.uptime_ms - previous.uptime_ms
            deltas.append(delta)
            if abs(delta - interval_ms) > options.tolerance_ms:
                failures.append(
                    f"Step {delta} ms is outside {interval_ms} +/- {options.tolerance_ms:g} ms."
                )
        previous = sample

    count = len(samples)
    incomplete = missing > 0 or overflow or count < options.sample_count
    if failures:
        verdict, details = Verdict.FAIL, failures[0]
    elif incomplete:
        verdict = Verdict.INCONCLUSIVE
        details = (
            f"Captured {count}/{options.sample_count} reports; {missing} missing."
            + (" Capture timed out." if count < options.sample_count else "")
            + (" Capture buffer overflowed." if overflow else "")
        )
    else:
        verdict = Verdict.PASS
        details = f"Start, LED order, and {len(deltas)} step intervals verified."
    if deltas:
        details += f" Mean {mean(deltas):.2f} ms; max error {max(abs(v - interval_ms) for v in deltas):.2f} ms."
    return CheckResult(
        name,
        verdict,
        details,
        count,
        missing,
        interval_ms,
        mean(deltas) if deltas else None,
        min(deltas) if deltas else None,
        max(deltas) if deltas else None,
        max(abs(value - interval_ms) for value in deltas) if deltas else None,
    )
