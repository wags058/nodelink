import asyncio
import hashlib
import json
import struct
import zipfile
from types import SimpleNamespace

import cbor2
import pytest

from nodelink.core.contracts import SessionStatus
from nodelink.firmware.manager import FirmwareManager
from nodelink.firmware.package import SMP_CHANNEL, SMP_SERVICE, TARGET, load_package, parse_image
from nodelink.firmware.smp import SmpClient
from nodelink.profiles.firmware import PROFILE, decode


def signed_image(version=(1, 0, 1, 0), flags=0):
    body = b"firmware" * 20
    header = struct.pack("<IIHHIIBBHII", 0x96F3B83D, 0, 32, 0, len(body), flags, *version, 0)
    digest = hashlib.sha256(header + body).digest()
    tlvs = struct.pack("<BBH", 0x10, 0, 32) + digest + struct.pack("<BBH", 0x22, 0, 64) + bytes(64)
    return header + body + struct.pack("<HH", 0x6907, 4 + len(tlvs)) + tlvs


def package_file(tmp_path, *, image=None, **changes):
    image = image or signed_image()
    initial = b":00000001FF\n"
    manifest = {
        "schema": 1,
        "application": "lumaseq",
        "board": TARGET,
        "version": parse_image(image).version,
        "sha256": {
            "app.signed.bin": hashlib.sha256(image).hexdigest(),
            "initial.hex": hashlib.sha256(initial).hexdigest(),
        },
        **changes,
    }
    path = tmp_path / "firmware.nlfw"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("manifest.json", json.dumps(manifest))
        z.writestr("app.signed.bin", image)
        z.writestr("initial.hex", initial)
    return path


def test_package_validates_header_digest_and_target(tmp_path):
    package = load_package(package_file(tmp_path))
    assert package.info.version == "1.0.1+0"
    assert package.manifest["board"] == TARGET
    bad = bytearray(package.image)
    bad[40] ^= 1
    with pytest.raises(ValueError, match="digest"):
        parse_image(bad)
    with pytest.raises(ValueError, match="nRF54LM20B"):
        load_package(package_file(tmp_path, board="another-board"))


@pytest.mark.parametrize("changes", [{"sha256": []}, {"sha256": {}}, {"version": "9.0.0+0"}])
def test_package_rejects_invalid_manifest(tmp_path, changes):
    with pytest.raises(ValueError):
        load_package(package_file(tmp_path, **changes))


def test_package_rejects_extra_archive_members_and_unsigned_image(tmp_path):
    path = package_file(tmp_path)
    with zipfile.ZipFile(path, "a") as z:
        z.writestr("../escape", "data")
    with pytest.raises(ValueError, match="exactly"):
        load_package(path)
    with pytest.raises(ValueError):
        parse_image(bytes(200))


def test_firmware_identity_is_read_only_and_validated():
    assert PROFILE.notify is False
    assert (
        decode(
            json.dumps(
                {"schema": 1, "application": "lumaseq", "board": TARGET, "version": "1.0.0+0"}
            ).encode()
        ).version
        == "1.0.0+0"
    )
    with pytest.raises(ValueError):
        decode(b'{"schema":1,"version":"oops"}')


class FakeSmpConnection:
    max_write_size = 20

    def __init__(self, respond=None):
        self.buffer = bytearray()
        self.requests = []
        self.respond = respond or (
            lambda op, group, cmd, data: {"images": [{"active": True, "slot": 0}]}
        )

    async def subscribe(self, channel, callback):
        assert channel == SMP_CHANNEL
        self.callback = callback

    async def write(self, channel, data):
        assert len(data) <= self.max_write_size
        self.buffer.extend(data)
        if len(self.buffer) < 8:
            return
        op, flags, length, group, seq, command = struct.unpack_from(">BBHHBB", self.buffer)
        if len(self.buffer) < 8 + length:
            return
        request = cbor2.loads(bytes(self.buffer[8 : 8 + length]))
        self.requests.append((op, group, command, request))
        self.buffer.clear()
        response = self.respond(op, group, command, request)
        payload = cbor2.dumps(response)
        packet = struct.pack(">BBHHBB", op + 1, 0, len(payload), group, seq, command) + payload
        # Deliberately fragmented notification, including a split header.
        for i in range(0, len(packet), 7):
            self.callback(packet[i : i + 7])


def test_smp_fragmentation_and_board_errors():
    async def scenario():
        connection = FakeSmpConnection()
        client = await SmpClient(connection).start()
        assert (await client.images())[0]["active"]
        connection.respond = lambda *args: {"err": {"group": 1, "rc": 7}}
        with pytest.raises(RuntimeError, match="rejected"):
            await client.images()

    asyncio.run(scenario())


@pytest.mark.parametrize("upgrade_only", [True, False])
def test_upload_honors_resume_offset_and_cancellation(upgrade_only):
    async def scenario():
        total = 900
        resumed = False

        def respond(op, group, cmd, request):
            nonlocal resumed
            if cmd == 0:
                return {"images": [{"active": True}]}
            if not resumed:
                resumed = True
                assert request["len"] == total
                assert len(request["sha"]) == 32
                assert request["upgrade"] is upgrade_only
                return {"off": 700}
            assert request["off"] == 700
            return {"off": total, "match": True}

        connection = FakeSmpConnection(respond)
        client = await SmpClient(connection).start()
        progress = []
        await client.upload(
            bytes(total),
            lambda *args: progress.append(args),
            lambda: False,
            upgrade_only=upgrade_only,
        )
        assert progress == [(700, 900), (900, 900)]
        with pytest.raises(asyncio.CancelledError):
            await client.upload(bytes(total), lambda *args: None, lambda: True)

    asyncio.run(scenario())


def test_upload_rejects_impossible_offsets():
    async def scenario():
        client = await SmpClient(FakeSmpConnection(lambda *args: {"off": -1})).start()
        with pytest.raises(ValueError, match="offset"):
            await client.upload(bytes(900), lambda *args: None, lambda: False)

    asyncio.run(scenario())


class UpdateClient:
    def __init__(self, digest, *, fail_health=False, installed="1.0.0+0"):
        self.installed = installed
        self.upgrade_only = None
        self.digest = digest
        self.requests = []
        self.booted = False
        self.confirmed = False

    async def images(self):
        return [
            {
                "slot": 0,
                "active": True,
                "confirmed": self.confirmed if self.booted else True,
                "version": "1.0.1+0" if self.booted else self.installed,
                "hash": self.digest if self.booted else bytes(32),
            }
        ]

    async def upload(self, image, progress, cancelled, *, upgrade_only=True):
        self.upgrade_only = upgrade_only
        progress(len(image), len(image))
        return [{"slot": 1, "hash": self.digest}]

    async def request(self, op, group, command, data=None):
        self.requests.append((group, command, data))
        if group == 0:
            self.booted = True
        if data and data.get("confirm"):
            self.confirmed = True
        return {}


class UpdateHub:
    def __init__(self, installed="1.0.0+0"):
        self.installed = installed
        self.sessions = {
            "a": SimpleNamespace(
                status=SessionStatus.CONNECTED, services=(SMP_SERVICE,), device="device"
            )
        }
        self._connections = {"a": object()}
        self._tasks = {}
        self._receivers = {"a": {"firmware.info": 1, "lumaseq": 1, "board.monitor": 1}}
        self.released = False
        self.fail_health = False
        self.reads = 0

    async def claim_commands(self, device, owner):
        return self._connections[device]

    def release_commands(self, device, owner):
        self.released = True

    async def read_profile(self, device, profile, connection):
        if profile == "firmware.info":
            self.reads += 1
            return SimpleNamespace(
                application="lumaseq",
                board=TARGET,
                version=self.installed if self.reads == 1 else "1.0.1+0",
            )
        if self.fail_health:
            raise RuntimeError("Application health read failed")
        return object()

    async def reconnect(self, device):
        pass


@pytest.mark.parametrize("fail_health", [False, True])
@pytest.mark.parametrize("installed", ["1.0.0+0", "1.0.2+0"])
def test_update_confirms_only_after_successful_application_checks(
    tmp_path, monkeypatch, fail_health, installed
):
    async def scenario():
        path = package_file(tmp_path)
        package = load_package(path)
        hub, events = UpdateHub(installed), []
        hub.fail_health = fail_health
        manager = FirmwareManager(hub, events.append)
        client = UpdateClient(package.info.hash, installed=installed)

        async def get_client(*args):
            return client

        manager.client = get_client

        async def no_delay(*args):
            pass

        monkeypatch.setattr("nodelink.firmware.manager.asyncio.sleep", no_delay)
        await manager.run("a", path)
        assert hub.released
        assert client.upgrade_only is (installed == "1.0.0+0")
        assert client.confirmed is (not fail_health)
        assert events[-1]["phase"] == ("error" if fail_health else "complete")
        assert not events[-1]["active"]
        assert (1, 0, {"hash": package.info.hash, "confirm": False}) in client.requests

    asyncio.run(scenario())


@pytest.mark.parametrize("reason", ["wrong_board", "same_version", "cancel"])
def test_update_preflight_and_cancel_never_activate(tmp_path, monkeypatch, reason):
    async def scenario():
        path = package_file(tmp_path)
        package = load_package(path)
        hub, events = UpdateHub(), []
        manager = FirmwareManager(hub, events.append)
        client = UpdateClient(package.info.hash)
        if reason == "wrong_board":

            async def wrong_identity(*args):
                return SimpleNamespace(application="lumaseq", board="other", version="1.0.0+0")

            hub.read_profile = wrong_identity
        if reason == "same_version":

            async def same_images():
                return [{"slot": 0, "active": True, "confirmed": True, "version": "1.0.1+0"}]

            client.images = same_images
        if reason == "cancel":

            async def cancelled_upload(*args, **kwargs):
                await manager.cancel("a")
                return [{"slot": 1, "hash": package.info.hash}]

            client.upload = cancelled_upload

        async def get_client(*args):
            return client

        manager.client = get_client
        await manager.run("a", path)
        assert hub.released
        assert not client.requests
        assert events[-1]["phase"] == ("cancelled" if reason == "cancel" else "error")
        assert not events[-1]["active"]

    asyncio.run(scenario())


def test_fixed_rom_image_flag_is_supported_but_encryption_is_not():
    assert parse_image(signed_image(flags=0x100)).version == "1.0.1+0"
    with pytest.raises(ValueError, match="Compressed, encrypted"):
        parse_image(signed_image(flags=0x104))


def test_smp_detects_lost_connection_without_waiting_for_request_timeout():
    async def scenario():
        connection = FakeSmpConnection()
        connection.is_connected = False

        async def discard(*args):
            pass

        connection.write = discard
        client = await SmpClient(connection).start()
        with pytest.raises(ConnectionError, match="disconnected"):
            await client.images()

    asyncio.run(scenario())
