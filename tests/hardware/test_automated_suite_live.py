"""Opt-in full suite against one explicitly selected board; no flashing."""

import asyncio

import pytest

from nodelink.app import load_extensions
from nodelink.core.hub import DeviceHub
from nodelink.verification.results import SuiteOptions, Verdict
from nodelink.verification.runner import REQUIRED_CAPABILITIES, VerificationManager
from tests.fakes import Recording
from tests.hardware._ble_loop import run_ble

pytestmark = pytest.mark.hardware


def test_full_automated_suite_restores_the_selected_board(request):
    address = request.config.getoption("--device")

    async def scenario():
        definitions, profiles, _ = load_extensions()
        recording = Recording()
        hub = DeviceHub(
            {item.id: item.factory() for item in definitions}, profiles, recording.events()
        )
        manager = VerificationManager(hub, lambda update: None)
        try:
            await hub.scan()
            device = next(
                (
                    item
                    for item in hub.devices.values()
                    if item.address.casefold() == address.casefold()
                ),
                None,
            )
            assert device is not None, f"Selected board {address} was not discovered."
            await hub.connect(device.id)
            async with asyncio.timeout(30):
                while hub.profile_state(device.id, "lumaseq") is None:
                    info = hub.sessions[device.id]
                    if info.error:
                        raise AssertionError(info.error)
                    await asyncio.sleep(0.05)
            if not REQUIRED_CAPABILITIES <= hub.sessions[device.id].capabilities:
                pytest.skip("This firmware does not expose the required LED timing profile.")
            async with asyncio.timeout(15):
                while hub.profile_state(device.id, "lumaseq.timing") is None:
                    await asyncio.sleep(0.05)
            async with asyncio.timeout(180):
                report = await manager.run(device.id, SuiteOptions(), "physical-suite")
            details = "\n".join(
                f"{result.name}: {result.verdict.value}: {result.details}"
                for result in report.results
            )
            assert report.results[-1].verdict == Verdict.PASS, details
            assert report.verdict == "Pass", details
        finally:
            await manager.close()
            await hub.close()

    run_ble(scenario())
