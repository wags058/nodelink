"""Validate a bounded NodeLink package before touching a board."""

import hashlib
import json
import re
import struct
import zipfile
from dataclasses import dataclass
from pathlib import Path

INFO_SERVICE = "8e7b0020-6c3a-4d2f-9b51-2e8f0a6c4d90"
INFO_CHANNEL = "8e7b0021-6c3a-4d2f-9b51-2e8f0a6c4d90"
SMP_SERVICE = "8d53dc1d-1db7-4cd3-868b-8a527460aa84"
SMP_CHANNEL = "da2e7828-fbce-4e01-ae9e-261174997c48"
TARGET = "nrf54lm20dk/nrf54lm20b/cpuapp"
MAX_SIZE = 8 * 1024 * 1024


def version_tuple(value):
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:\+(\d+))?", value)
    if not match:
        raise ValueError("Firmware version must be major.minor.patch+build.")
    result = tuple(int(v or 0) for v in match.groups())
    if any(v > limit for v, limit in zip(result, (255, 255, 65535, 4294967295))):
        raise ValueError("Firmware version is outside MCUboot limits.")
    return result


@dataclass(frozen=True)
class Image:
    version: str
    hash: bytes


def parse_image(data):
    if not 32 <= len(data) <= MAX_SIZE:
        raise ValueError("Invalid MCUboot image size.")
    magic, load, header, protected, size, flags, major, minor, patch, build, pad = (
        struct.unpack_from("<IIHHIIBBHII", data)
    )
    end = header + size + protected
    if magic != 0x96F3B83D or header < 32 or end + 4 > len(data):
        raise ValueError("Select a signed MCUboot application image.")
    if flags & ~0x100:  # IMAGE_F_ROM_FIXED is standard for this RRAM target.
        raise ValueError("Compressed, encrypted, or nonstandard MCUboot images are not supported.")
    tlv_magic, tlv_size = struct.unpack_from("<HH", data, end)
    if tlv_magic != 0x6907 or tlv_size < 4 or end + tlv_size > len(data):
        raise ValueError("MCUboot image signature metadata is missing.")
    offset, digest, signature = end + 4, None, False
    while offset < end + tlv_size:
        if offset + 4 > end + tlv_size:
            raise ValueError("Truncated MCUboot metadata.")
        kind, reserved, length = struct.unpack_from("<BBH", data, offset)
        offset += 4
        if offset + length > end + tlv_size:
            raise ValueError("Truncated MCUboot signature.")
        value = data[offset : offset + length]
        if kind == 0x10:
            digest = value
        if kind == 0x22 and 64 <= length <= 80:
            signature = True
        offset += length
    if (
        digest is None
        or len(digest) != 32
        or digest != hashlib.sha256(data[:end]).digest()
        or not signature
    ):
        raise ValueError("Image must have a valid SHA-256 digest and ECDSA signature metadata.")
    return Image(f"{major}.{minor}.{patch}+{build}", digest)


@dataclass(frozen=True)
class Package:
    path: Path
    manifest: dict
    image: bytes
    initial_hex: bytes
    info: Image


def load_package(path):
    path = Path(path)
    if path.stat().st_size > MAX_SIZE:
        raise ValueError("Firmware package exceeds the supported size.")
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            expected = {"manifest.json", "app.signed.bin", "initial.hex"}
            if set(names) != expected or len(names) != 3:
                raise ValueError(
                    "Select a NodeLink .nlfw package containing exactly its three required files."
                )
            if (
                any(i.file_size > MAX_SIZE for i in archive.infolist())
                or sum(i.file_size for i in archive.infolist()) > MAX_SIZE
            ):
                raise ValueError("Unpacked firmware package is too large.")
            manifest = json.loads(archive.read("manifest.json"))
            image = archive.read("app.signed.bin")
            initial = archive.read("initial.hex")
    except (
        zipfile.BadZipFile,
        json.JSONDecodeError,
        UnicodeError,
        RuntimeError,
        NotImplementedError,
    ) as exc:
        raise ValueError("Invalid NodeLink firmware package.") from exc
    if (
        not isinstance(manifest, dict)
        or manifest.get("schema") != 1
        or manifest.get("application") != "lumaseq"
        or manifest.get("board") != TARGET
    ):
        raise ValueError("This package is not for LumaSeq on the nRF54LM20B DK.")
    info = parse_image(image)
    if manifest.get("version") != info.version:
        raise ValueError("Package version differs from its signed image.")
    if not isinstance(manifest.get("sha256"), dict):
        raise ValueError("Firmware package checksums are missing.")
    for name, data in (("app.signed.bin", image), ("initial.hex", initial)):
        if manifest.get("sha256", {}).get(name) != hashlib.sha256(data).hexdigest():
            raise ValueError("Firmware package checksum failed.")
    if not initial.startswith(b":") or not initial.rstrip().endswith(b":00000001FF"):
        raise ValueError("Initial flash image is not Intel HEX.")
    return Package(path.resolve(), manifest, image, initial, info)
