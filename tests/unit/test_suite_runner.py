import asyncio

import pytest

from nodelink.app import load_extensions
from nodelink.core.hub import DeviceHub
from nodelink.verification.results import SuiteOptions, Verdict
from nodelink.verification.runner import VerificationManager
from tests.fakes import Recording, wait_until
from tests.suite_fakes import SuiteTransport

OPTIONS = SuiteOptions(intervals=(100,), operation_timeout=0.2)


async def setup(transport=None, both=False):
    transport = transport or SuiteTransport()
    recording, updates = Recording(), []
    hub = DeviceHub({"fake": transport}, load_extensions()[1], recording.events())
    manager = VerificationManager(hub, updates.append)
    await hub.scan()
    await hub.connect("fake:a")
    if both:
        await hub.connect("fake:b")
    await wait_until(lambda: hub.profile_state("fake:a", "lumaseq.timing") is not None)
    if both:
        await wait_until(lambda: hub.profile_state("fake:b", "lumaseq.timing") is not None)
    return hub, manager, transport, updates


def test_complete_default_suite_restores_original_and_cleans_ownership():
    async def scenario():
        hub, manager, transport, updates = await setup(both=True)
        try:
            report = await manager.run("fake:a", SuiteOptions(operation_timeout=0.2), "run")
            assert report.verdict == "Pass"
            assert len(report.results) == 8
            assert all(result.verdict == Verdict.PASS for result in report.results)
            connection = transport.connections["fake:a"]
            assert (connection.mode, connection.running, connection.interval) == connection.original
            assert transport.connections["fake:b"].writes == []
            assert updates[-1].report == report
            assert not hub._command_owners
            assert not hub._listeners
            assert any(update.status == "Restoring" for update in updates)
        finally:
            await manager.close()
            await hub.close()

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "fault, expected",
    [
        ("wrong_pattern", "Fail"),
        ("timing_error_ms", "Fail"),
        ("drop_every", "Inconclusive"),
    ],
)
def test_observed_faults_and_missing_reports_have_distinct_verdicts(fault, expected):
    async def scenario():
        transport = SuiteTransport()
        setattr(
            transport,
            fault,
            30 if fault == "timing_error_ms" else 3 if fault == "drop_every" else True,
        )
        hub, manager, transport, updates = await setup(transport)
        try:
            report = await manager.run("fake:a", OPTIONS, "run")
            assert report.verdict == expected
            assert report.results[-1].verdict == Verdict.PASS
            connection = transport.connections["fake:a"]
            assert (connection.mode, connection.running, connection.interval) == connection.original
        finally:
            await manager.close()
            await hub.close()

    asyncio.run(scenario())


def test_cancel_restores_settings_and_blocks_only_the_claimed_board():
    async def scenario():
        hub, manager, transport, updates = await setup(both=True)
        gate = asyncio.Event()
        connection = transport.connections["fake:a"]
        connection.gate = gate
        try:
            task = asyncio.create_task(manager.run("fake:a", OPTIONS, "run"))
            await wait_until(lambda: connection.running and connection.interval == 100)
            with pytest.raises(RuntimeError, match="automated operation"):
                await hub.send_command("fake:a", "lumaseq", bytes([2, 0, 0]))
            await hub.send_command("fake:b", "lumaseq", bytes([2, 0, 0]))
            with pytest.raises(RuntimeError, match="already running"):
                await manager.run("fake:a", OPTIONS, "duplicate")
            await manager.cancel("fake:a")
            report = await task
            assert report.cancelled
            assert report.verdict == "Cancelled"
            assert report.results[-1].verdict == Verdict.PASS
            assert (connection.mode, connection.running, connection.interval) == connection.original
            await hub.send_command("fake:a", "lumaseq", bytes([2, 0, 0]))
            assert not hub._command_owners
        finally:
            gate.set()
            await manager.close()
            await hub.close()

    asyncio.run(scenario())


def test_command_error_aborts_and_still_confirms_restoration():
    async def scenario():
        transport = SuiteTransport()
        transport.fail_write_number = 3
        hub, manager, transport, updates = await setup(transport)
        try:
            report = await manager.run("fake:a", OPTIONS, "run")
            assert report.verdict == "Fail"
            assert "Simulated write rejection" in report.results[-2].details
            assert report.results[-1].verdict == Verdict.PASS
        finally:
            await manager.close()
            await hub.close()

    asyncio.run(scenario())


def test_disconnection_does_not_claim_restoration_or_write_to_a_new_session():
    async def scenario():
        hub, manager, transport, updates = await setup()
        original_connection = transport.connections["fake:a"]
        original_connection.gate = asyncio.Event()
        try:
            task = asyncio.create_task(manager.run("fake:a", OPTIONS, "run"))
            await wait_until(
                lambda: original_connection.running and original_connection.interval == 100
            )
            await hub.disconnect("fake:a")
            report = await task
            assert report.verdict == "Inconclusive"
            assert report.results[-1].verdict == Verdict.INCONCLUSIVE
            assert "Not restored" in report.results[-1].details
            await hub.connect("fake:a")
            await wait_until(lambda: transport.connections["fake:a"] is not original_connection)
            assert transport.connections["fake:a"].writes == []
            assert not hub._command_owners
        finally:
            await manager.close()
            await hub.close()

    asyncio.run(scenario())


def test_restoration_rejection_is_a_visible_failure():
    async def scenario():
        transport = SuiteTransport()
        transport.fail_restore = True
        hub, manager, transport, updates = await setup(transport)
        try:
            report = await manager.run("fake:a", OPTIONS, "run")
            assert report.verdict == "Fail"
            assert report.results[-1].verdict == Verdict.FAIL
            assert "restoration rejection" in report.results[-1].details
            assert not hub._command_owners
        finally:
            await manager.close()
            await hub.close()

    asyncio.run(scenario())


def test_manager_shutdown_cancels_and_restores_before_connections_close():
    async def scenario():
        hub, manager, transport, updates = await setup()
        connection = transport.connections["fake:a"]
        connection.gate = asyncio.Event()
        try:
            task = asyncio.create_task(manager.run("fake:a", OPTIONS, "run"))
            await wait_until(lambda: connection.running and connection.interval == 100)
            await manager.close()
            report = await task
            assert report.cancelled
            assert report.results[-1].verdict == Verdict.PASS
            assert connection.is_connected
            assert (connection.mode, connection.running, connection.interval) == connection.original
        finally:
            await manager.close()
            await hub.close()

    asyncio.run(scenario())


def test_two_boards_can_run_independently_including_an_originally_stopped_board():
    async def scenario():
        hub, manager, transport, updates = await setup(both=True)
        try:
            reports = await asyncio.gather(
                manager.run("fake:a", OPTIONS, "a"),
                manager.run("fake:b", OPTIONS, "b"),
            )
            assert all(report.verdict == "Pass" for report in reports)
            for connection in transport.connections.values():
                assert (
                    connection.mode,
                    connection.running,
                    connection.interval,
                ) == connection.original
            assert not hub._listeners and not hub._command_owners
        finally:
            await manager.close()
            await hub.close()

    asyncio.run(scenario())


def test_an_inflight_manual_batch_finishes_before_original_settings_are_saved():
    async def scenario():
        hub, manager, transport, updates = await setup()
        connection = transport.connections["fake:a"]
        entered, release = asyncio.Event(), asyncio.Event()
        write = connection.write

        async def delayed(channel, payload):
            if not entered.is_set():
                entered.set()
                await release.wait()
            await write(channel, payload)

        connection.write = delayed
        try:
            packets = (bytes([1, 0, 0]), bytes([3, 144, 1]), bytes([2, 1, 0]))
            manual = asyncio.create_task(hub.send_commands("fake:a", "lumaseq", packets))
            await entered.wait()
            suite = asyncio.create_task(manager.run("fake:a", OPTIONS, "run"))
            await wait_until(lambda: "fake:a" in hub._command_owners)
            release.set()
            await manual
            report = await suite
            assert report.verdict == "Pass"
            assert report.original.fields == (0, True, 400)
            assert (
                connection.mode,
                connection.running,
                connection.interval,
            ) == report.original.fields
        finally:
            release.set()
            await manager.close()
            await hub.close()

    asyncio.run(scenario())


def test_no_timing_data_produces_inconclusive_checks_and_attempts_restoration():
    async def scenario():
        transport = SuiteTransport()
        transport.no_timing = True
        hub, manager, transport, updates = await setup(transport)
        try:
            report = await manager.run("fake:a", OPTIONS, "run")
            assert report.verdict == "Inconclusive"
            checks = report.results[1:-1]
            assert len(checks) == 2
            assert all(
                result.verdict == Verdict.INCONCLUSIVE and result.sample_count == 0
                for result in checks
            )
            assert report.results[-1].verdict == Verdict.PASS
        finally:
            await manager.close()
            await hub.close()

    asyncio.run(scenario())
