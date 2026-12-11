"""Bridge a persistent BLE asyncio worker to Qt's GUI thread."""

import asyncio
import concurrent.futures
import threading
from uuid import uuid4

from PySide6.QtCore import QObject, Signal, Slot

from nodelink.core.hub import DeviceHub, HubEvents
from nodelink.ui.diagnostics import DiagnosticsStore
from nodelink.ui.verification import VerificationStore
from nodelink.verification.runner import VerificationManager


class AppController(QObject):
    devices_found = Signal(object)
    session_changed = Signal(object)
    state_changed = Signal(str, str, object)
    diagnostic_event = Signal(object)
    verification_event = Signal(object)
    operation_failed = Signal(str)
    scanning_changed = Signal(bool)
    stopped = Signal()

    def __init__(self, transports, profiles, parent=None):
        super().__init__(parent)
        self.diagnostics = DiagnosticsStore(self)
        self.diagnostic_event.connect(self.diagnostics.record)
        self.verifications = VerificationStore(self)
        self.verification_event.connect(self.verifications.record)
        self._verifier = None
        self._definitions = tuple(transports)
        self._profiles = tuple(profiles)
        self._ready = threading.Event()
        self._closing = False
        self._stopped = False
        self._hub = None
        self._loop = None
        self._thread = threading.Thread(
            target=self._run, name="NodeLink connections", daemon=True
        )
        self._thread.start()
        if not self._ready.wait(5) or self._hub is None:
            raise RuntimeError("Could not start the connection worker.")

    @property
    def is_stopped(self):
        return self._stopped

    def _run(self):
        try:
            asyncio.run(self._serve())
        except Exception as exc:
            self.operation_failed.emit(f"Connection worker failed: {exc}")
        finally:
            self._stopped = True
            self._ready.set()
            self.stopped.emit()

    async def _serve(self):
        self._loop = asyncio.get_running_loop()
        self._stop = asyncio.Event()
        events = HubEvents(
            devices=self.devices_found.emit,
            session=self.session_changed.emit,
            state=self.state_changed.emit,
            error=self.operation_failed.emit,
            scanning=self.scanning_changed.emit,
            diagnostic=self.diagnostic_event.emit,
        )
        self._hub = DeviceHub(
            {definition.id: definition.factory() for definition in self._definitions},
            self._profiles,
            events,
        )
        self._verifier = VerificationManager(self._hub, self.verification_event.emit)
        self._ready.set()
        await self._stop.wait()
        await self._verifier.close()
        await self._hub.close()

    def _submit(self, coroutine):
        if self._closing or self._stopped:
            coroutine.close()
            return
        future = asyncio.run_coroutine_threadsafe(coroutine, self._loop)
        future.add_done_callback(self._completed)

    def _completed(self, future):
        try:
            future.result()
        except concurrent.futures.CancelledError:
            pass
        except Exception as exc:
            self.operation_failed.emit(str(exc))

    @Slot()
    def scan(self):
        self._submit(self._hub.scan())

    @Slot(str)
    def connect_device(self, device_id):
        self._submit(self._hub.connect(device_id))

    @Slot(object)
    def reconnect_device(self, device):
        self._submit(self._hub.reconnect(device))

    @Slot(str)
    def disconnect_device(self, device_id):
        self._submit(self._disconnect_after_tests(device_id))

    async def _disconnect_after_tests(self, device_id):
        await self._verifier.cancel(device_id)
        await self._hub.disconnect(device_id)

    @Slot(str, object)
    def start_verification(self, device_id, options):
        if self._closing or self._stopped:
            return
        run_id = uuid4().hex
        if self.verifications.begin(device_id, run_id):
            self._submit(self._verifier.run(device_id, options, run_id))

    @Slot(str)
    def cancel_verification(self, device_id):
        self._submit(self._verifier.cancel(device_id))

    @Slot(str, str, object)
    def send_command(self, device_id, profile_id, payload):
        self._submit(self._hub.send_command(device_id, profile_id, bytes(payload)))

    @Slot(str, str, object)
    def send_commands(self, device_id, profile_id, payloads):
        packets = tuple(bytes(payload) for payload in payloads)
        self._submit(self._hub.send_commands(device_id, profile_id, packets))

    @Slot()
    def shutdown(self):
        if self._closing:
            return
        self._closing = True
        if not self._stopped:
            self._loop.call_soon_threadsafe(self._stop.set)
