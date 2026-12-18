"""Bridge a persistent BLE asyncio worker to Qt's GUI thread."""

import asyncio
import concurrent.futures
import threading

from PySide6.QtCore import QObject, Signal, Slot

from nodelink.core.hub import DeviceHub, HubEvents
from nodelink.firmware.manager import FirmwareManager
from nodelink.morse import MorseRunner
from nodelink.ui.diagnostics import DiagnosticsStore
from nodelink.ui.firmware import FirmwareStore


class AppController(QObject):
    firmware_event = Signal(object)
    morse_progress = Signal(object)
    devices_found = Signal(object)
    session_changed = Signal(object)
    state_changed = Signal(str, str, object)
    diagnostic_event = Signal(object)
    operation_failed = Signal(str)
    scanning_changed = Signal(bool)
    stopped = Signal()

    def __init__(self, transports, profiles, parent=None):
        super().__init__(parent)
        self.firmware = FirmwareStore(self)
        self.firmware_event.connect(self.firmware.record)
        self.session_changed.connect(self.firmware.on_session)
        self.state_changed.connect(self.firmware.on_state)
        self._firmware = None
        self.diagnostics = DiagnosticsStore(self)
        self.diagnostic_event.connect(self.diagnostics.record)
        self._definitions = tuple(transports)
        self._profiles = tuple(profiles)
        self._ready = threading.Event()
        self._closing = False
        self._stopped = False
        self._hub = None
        self._loop = None
        self._thread = threading.Thread(target=self._run, name="NodeLink connections", daemon=True)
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
        self._morse = MorseRunner(self._hub, self.morse_progress.emit)
        self._firmware = FirmwareManager(self._hub, self.firmware_event.emit)
        self._ready.set()
        await self._stop.wait()
        await self._morse.close()
        await self._firmware.close()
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
        if self._wired_busy():
            return
        self._submit(self._hub.connect(device_id))

    @Slot(object)
    def reconnect_device(self, device):
        if self._wired_busy():
            return
        self._submit(self._hub.reconnect(device))

    @Slot(str)
    def disconnect_device(self, device_id):
        if self.firmware.state(device_id).active:
            self.operation_failed.emit(
                "Finish or cancel the firmware operation before disconnecting."
            )
            return
        self._submit(self._disconnect_device(device_id))

    async def _disconnect_device(self, device_id):
        # WinRT can retain a physical link after a logical GATT disconnect.
        # Confirm Morse Stop while the command channel is still available.
        await self._morse.cancel(device_id)
        await self._hub.disconnect(device_id)

    @Slot(str, str, object)
    def send_command(self, device_id, profile_id, payload):
        self._submit(self._hub.send_command(device_id, profile_id, bytes(payload)))

    @Slot(str, str, object)
    def send_commands(self, device_id, profile_id, payloads):
        packets = tuple(bytes(payload) for payload in payloads)
        self._submit(self._hub.send_commands(device_id, profile_id, packets))

    @Slot(str, str, int)
    def start_morse(self, device_id, text, unit_ms):
        self._submit(self._morse.run(device_id, text, unit_ms))

    @Slot(str)
    def stop_morse(self, device_id):
        self._submit(self._morse.cancel(device_id))

    def _wired_busy(self):
        if getattr(self, "wired", None) is not None and self.wired.active:
            self.operation_failed.emit("Wait for wired programming to finish before connecting.")
            return True
        return False

    @Slot(str)
    def inspect_firmware(self, device_id):
        if not self._closing and self.firmware.begin(device_id):
            self._submit(self._firmware.run(device_id))

    @Slot(str, str)
    def update_firmware(self, device_id, package_path):
        if not self._closing and self.firmware.begin(device_id):
            if getattr(self, "ai", None) is not None:
                self.ai.stop_recording(device_id)
                if self.ai.live_device == device_id:
                    self.ai.stop_live()
            self._submit(self._firmware.run(device_id, package_path))

    @Slot(str)
    def cancel_firmware(self, device_id):
        self._submit(self._firmware.cancel(device_id))

    @Slot()
    def shutdown(self):
        if self._closing:
            return
        self._closing = True
        if not self._stopped:
            self._loop.call_soon_threadsafe(self._stop.set)
