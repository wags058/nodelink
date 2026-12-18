"""LumaSeq suite lifecycle, per-device ownership, and confirmed restoration."""

import asyncio
from datetime import UTC, datetime

from nodelink.core.contracts import DeviceInfo
from nodelink.protocols.lumaseq import (
    SequencerMode,
    encode_interval,
    encode_mode,
    encode_running,
)
from nodelink.verification.evaluate import evaluate_pattern
from nodelink.verification.results import CheckResult, SuiteReport, SuiteUpdate, Verdict
from nodelink.verification.session import BoardProbe, LinkLost, SuiteCancelled

REQUIRED_CAPABILITIES = frozenset({"lumaseq.state", "lumaseq.commands", "lumaseq.timing"})


class VerificationManager:
    def __init__(self, hub, publish):
        self.hub, self.publish = hub, publish
        self.runs = {}

    async def run(self, device_id, options, run_id):
        if device_id in self.runs:
            raise RuntimeError("Automated tests are already running on this board.")
        probe = BoardProbe(self.hub, device_id, options)
        task = asyncio.current_task()
        self.runs[device_id] = (task, probe)
        try:
            return await self._execute(probe, run_id)
        finally:
            probe.release()
            self.runs.pop(device_id, None)

    async def cancel(self, device_id):
        active = self.runs.get(device_id)
        if active is not None:
            task, probe = active
            probe.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def close(self):
        active = tuple(self.runs.values())
        for task, probe in active:
            probe.cancel()
        await asyncio.gather(*(task for task, probe in active), return_exceptions=True)

    async def _execute(self, probe, run_id):
        device_id, options = probe.device_id, probe.options
        info = self.hub.sessions.get(device_id)
        device = (
            info.device
            if info
            else self.hub.devices.get(device_id, DeviceInfo(device_id, device_id, "", ""))
        )
        started = datetime.now(UTC)
        original = None
        modified = False
        cancelled = False
        results = []
        current = "Preflight"

        def publish(status, label):
            self.publish(SuiteUpdate(device_id, run_id, status, label, tuple(results)))

        def record(result):
            results.append(result)
            self.hub._diagnostic(
                device_id,
                "Test",
                f"{result.name}: {result.verdict.value}. {result.details}",
                "lumaseq",
            )

        publish("Running", current)
        try:
            if info is None or not REQUIRED_CAPABILITIES <= info.capabilities:
                raise RuntimeError(
                    "Connected LumaSeq command and timing capabilities are required."
                )
            await probe.claim()
            original = await probe.read("lumaseq")
            await probe.read("lumaseq.timing")  # Validate real timing before changing settings.
            current = "Stop / all LEDs off"
            publish("Running", current)
            modified = True  # A partially applied or timed-out write also needs restoration.
            await probe.apply(
                (original.mode, False, original.interval_ms),
                (encode_running(False),),
            )
            stopped = await probe.read("lumaseq.timing")
            if stopped.running or stopped.mask:
                raise RuntimeError("Stopped settings were reported but LEDs were not reported off.")
            record(
                CheckResult(current, Verdict.PASS, "Stop feedback and all-off LED mask verified.")
            )
            for mode in (SequencerMode.CHASE, SequencerMode.PAIRS):
                label = "Chase" if mode == SequencerMode.CHASE else "Alternating pairs"
                for interval in options.intervals:
                    current = f"{label} / {interval:,} ms"
                    publish("Running", current)
                    await probe.apply(
                        (mode, False, interval),
                        (encode_running(False), encode_mode(mode), encode_interval(interval)),
                    )
                    anchor = await probe.read("lumaseq.timing")
                    if anchor.running or anchor.mask:
                        raise RuntimeError("Could not establish an all-off capture baseline.")
                    probe.reset_capture()
                    await probe.apply((mode, True, interval), (encode_running(True),))
                    samples, overflow = await probe.capture(anchor, options.sample_count, interval)
                    record(
                        evaluate_pattern(
                            current,
                            mode,
                            interval,
                            samples,
                            anchor,
                            options,
                            overflow,
                        )
                    )
        except (SuiteCancelled, asyncio.CancelledError):
            cancelled = True
            record(
                CheckResult(
                    current, Verdict.INCONCLUSIVE, "Cancelled; this check was not completed."
                )
            )
        except LinkLost as exc:
            record(CheckResult(current, Verdict.INCONCLUSIVE, str(exc)))
        except Exception as exc:
            record(
                CheckResult(
                    current,
                    Verdict.FAIL if modified else Verdict.INCONCLUSIVE,
                    f"{type(exc).__name__}: {exc}",
                )
            )
        finally:
            probe.restoring = True
            publish("Restoring", "Restoring original settings")
            if original is not None and modified:
                try:
                    await probe.apply(
                        original.fields,
                        (
                            encode_running(False),
                            encode_mode(original.mode),
                            encode_interval(original.interval_ms),
                            encode_running(original.running),
                        ),
                    )
                    timing = await probe.read("lumaseq.timing")
                    masks = (1, 2, 4, 8) if original.mode == SequencerMode.CHASE else (5, 10)
                    if timing.running != original.running or (
                        timing.mask not in masks if original.running else timing.mask != 0
                    ):
                        raise RuntimeError("Restored settings were not confirmed by LED feedback.")
                    record(
                        CheckResult(
                            "Restore original settings",
                            Verdict.PASS,
                            f"Confirmed {original.mode.name}, {original.interval_ms} ms, "
                            f"{'running' if original.running else 'stopped'}. LED phase is not restored.",
                        )
                    )
                except LinkLost:
                    record(
                        CheckResult(
                            "Restore original settings",
                            Verdict.INCONCLUSIVE,
                            "Not restored: the original connection is no longer available.",
                        )
                    )
                except (Exception, asyncio.CancelledError) as exc:
                    record(
                        CheckResult(
                            "Restore original settings",
                            Verdict.FAIL,
                            f"Restoration could not be confirmed: {type(exc).__name__}: {exc}",
                        )
                    )
            else:
                record(
                    CheckResult(
                        "Restore original settings",
                        Verdict.PASS,
                        "No settings were changed.",
                    )
                )
            # Release before announcing completion so manual commands can resume.
            probe.release()
        report = SuiteReport(
            run_id,
            device,
            started,
            datetime.now(UTC),
            options,
            tuple(results),
            original,
            cancelled,
        )
        self.publish(
            SuiteUpdate(
                device_id,
                run_id,
                "Cancelled" if cancelled else "Completed",
                f"Suite result: {report.verdict}",
                tuple(results),
                report,
            )
        )
        return report
