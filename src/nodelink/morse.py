"""Stream to a small MCU buffer while preserving device command ownership."""

import asyncio
import secrets
import time

from nodelink.protocols.morse import (
    UINT32_MASK,
    Status,
    data_packet,
    finish_packet,
    iter_chunks,
    start_packet,
    stop_packet,
)


class BoardStopped(Exception):
    pass


class MorseRunner:
    def __init__(self, hub, publish):
        self.hub = hub
        self.publish = publish
        self.runs = {}

    async def run(self, device_id, text, unit_ms=150):
        if device_id in self.runs:
            raise RuntimeError("Morse playback is already running on this board.")
        task = asyncio.current_task()
        self.runs[device_id] = task
        owner = object()
        connection = None
        started = done = False
        run_id = secrets.randbelow(UINT32_MASK) + 1
        total = sent = completed = previous_completed = 0
        last_progress = time.monotonic()
        phase, message = "error", "Could not start Morse playback."

        def emit(stage, detail, active=True):
            self.publish(
                dict(
                    device_id=device_id,
                    phase=stage,
                    message=detail,
                    active=active,
                    total=total,
                    sent=sent,
                    completed=completed,
                    run_id=run_id,
                )
            )

        async def read():
            nonlocal completed, previous_completed, last_progress
            state = await self.hub.read_profile(device_id, "morse", connection)
            if state.run_id == run_id:
                delta = (state.completed - previous_completed) & UINT32_MASK
                if delta:
                    completed += delta
                    previous_completed = state.completed
                    last_progress = time.monotonic()
                if state.status == Status.STOPPED:
                    raise BoardStopped()
                if state.status == Status.ERROR:
                    raise RuntimeError("The board rejected the Morse stream.")
                emit("playing", f"Played {completed:,} of {total:,} characters")
            return state

        async def wait_for(predicate, timeout=5):
            async with asyncio.timeout(timeout):
                while True:
                    state = await read()
                    if predicate(state):
                        return state
                    await asyncio.sleep(0.03)

        try:
            emit("preparing", "Preparing message...")
            total = await asyncio.to_thread(lambda: sum(len(c) for c in iter_chunks(text)))
            if total == 0:
                raise ValueError("Enter a message with letters, numbers, or Morse punctuation.")
            connection = await self.hub.claim_commands(device_id, owner)
            await self.hub.send_command(
                device_id, "morse", start_packet(run_id, unit_ms), owner=owner
            )
            started = True
            state = await wait_for(lambda s: s.run_id == run_id and s.active)
            for chunk in iter_chunks(text):
                while state.free < len(chunk):
                    await asyncio.sleep(0.03)
                    state = await read()
                    if state.run_id != run_id or not state.active:
                        raise RuntimeError("Morse playback was replaced or stopped.")
                    if time.monotonic() - last_progress > 60:
                        raise TimeoutError("The board stopped making Morse progress.")
                await self.hub.send_command(
                    device_id, "morse", data_packet(run_id, chunk), owner=owner
                )
                sent += len(chunk)
                expected = sent & UINT32_MASK
                state = await wait_for(
                    lambda s, expected=expected: s.run_id == run_id and s.accepted == expected
                )
            await self.hub.send_command(device_id, "morse", finish_packet(run_id), owner=owner)
            while True:
                state = await read()
                if state.run_id != run_id:
                    raise RuntimeError("Morse playback was replaced.")
                if state.status == Status.COMPLETE:
                    if completed != total:
                        raise RuntimeError("The board did not play the entire message.")
                    done = True
                    phase, message = "complete", f"Complete · {completed:,} characters played"
                    break
                if time.monotonic() - last_progress > 60:
                    raise TimeoutError("The board stopped making Morse progress.")
                await asyncio.sleep(0.1)
        except (asyncio.CancelledError, BoardStopped):
            phase, message = "stopped", "Playback stopped."
        except Exception as exc:
            phase, message = "error", str(exc) or type(exc).__name__
        finally:
            if started and not done and connection is not None and connection.is_connected:
                try:
                    async with asyncio.timeout(5):
                        await self.hub.send_command(
                            device_id, "morse", stop_packet(run_id), owner=owner
                        )
                        while True:
                            state = await self.hub.read_profile(device_id, "morse", connection)
                            if state.run_id == run_id and not state.active:
                                break
                            await asyncio.sleep(0.03)
                except (Exception, asyncio.CancelledError):
                    message += " Stop was not confirmed; check the board connection."
            self.hub.release_commands(device_id, owner)
            self.runs.pop(device_id, None)
            emit(phase, message, active=False)

    async def cancel(self, device_id):
        task = self.runs.get(device_id)
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def close(self):
        tasks = tuple(self.runs.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
