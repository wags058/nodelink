"""Opt-in, read-only monitor verification for one explicitly selected board."""

import asyncio

import pytest

from nodelink.app import load_extensions
from nodelink.core.contracts import SessionStatus
from nodelink.core.hub import DeviceHub
from tests.fakes import Recording
from tests.hardware._ble_loop import run_ble

pytestmark = pytest.mark.hardware


def test_device_reports_live_temperature_vdd_and_receiver_rssi(request):
    address = request.config.getoption("--device")

    async def scenario():
        definitions, profiles, _ = load_extensions()
        recording = Recording()
        hub = DeviceHub({d.id: d.factory() for d in definitions}, profiles, recording.events())
        try:
            await hub.scan()
            device = next(
                (d for d in hub.devices.values() if d.address.casefold() == address.casefold()),
                None,
            )
            assert device is not None, f"Selected board {address} was not discovered."
            await hub.connect(device.id)
            async with asyncio.timeout(30):
                while hub.sessions[device.id].status == SessionStatus.CONNECTING:
                    await asyncio.sleep(0.05)
            assert hub.sessions[device.id].status == SessionStatus.CONNECTED, hub.sessions[
                device.id
            ].error
            if "board.monitor" not in hub.sessions[device.id].capabilities:
                pytest.skip("Selected firmware does not expose Board Monitor telemetry.")
            deadline = asyncio.get_running_loop().time() + 20
            while asyncio.get_running_loop().time() < deadline:
                samples = [
                    state
                    for key, profile, state in recording.states
                    if key == device.id
                    and profile == "board.monitor"
                    and state.temperature_c is not None
                    and state.supply_v is not None
                    and state.rssi_dbm is not None
                ]
                if len(samples) >= 3:
                    break
                await asyncio.sleep(0.05)
            latest = [
                state
                for key, profile, state in recording.states
                if key == device.id and profile == "board.monitor"
            ]
            assert len(samples) >= 3, (
                f"Timed out waiting for complete telemetry. Latest: {latest[-1:]}"
            )
            assert samples[-1].uptime_ms > samples[0].uptime_ms
            assert samples[-1].sequence != samples[0].sequence
            for sample in samples:
                assert -40 <= sample.temperature_c <= 125
                assert 1.6 <= sample.supply_v <= 3.6
                assert -127 <= sample.rssi_dbm <= 20
            print(f"\nLive board telemetry ({len(samples)} samples): {samples[-1]}")
        finally:
            await hub.close()

    run_ble(scenario())
