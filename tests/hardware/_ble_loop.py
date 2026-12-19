"""Keep asynchronous BLE checks off Qt's Windows GUI thread."""

import asyncio
from concurrent.futures import Future, ThreadPoolExecutor, wait


def run_ble(coroutine, *, timeout=180):
    # Earlier GUI checks can initialize the main thread as a COM STA.
    # Match NodeLink's ownership: a worker thread owns the BLE asyncio loop.
    ready = Future()

    async def bounded():
        ready.set_result((asyncio.get_running_loop(), asyncio.current_task()))
        async with asyncio.timeout(timeout):
            return await coroutine

    with ThreadPoolExecutor(max_workers=1) as worker:
        future = worker.submit(asyncio.run, bounded())
        try:
            while not future.done():
                # Permit the pytest worker's cooperative interrupt on Windows.
                wait((future,), timeout=0.1)
            return future.result()
        except KeyboardInterrupt:
            loop, task = ready.result()
            try:
                loop.call_soon_threadsafe(task.cancel)
            except RuntimeError:
                pass  # The worker completed and closed its loop concurrently.
            # Executor shutdown waits for the coroutine's board-restoration path.
            raise
