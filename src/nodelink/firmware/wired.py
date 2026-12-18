"""Discover Nordic tools and run a selected probe without a shell."""

import json
import os
import shutil
import subprocess
from pathlib import Path


def locate_nrfutil():
    explicit = os.environ.get("NODELINK_NRFUTIL")
    if explicit and Path(explicit).is_file():
        return explicit
    direct = shutil.which("nrfutil")
    candidates = []
    toolchains = Path("C:/ncs/toolchains")
    if toolchains.is_dir():
        candidates.extend(
            sorted(
                toolchains.glob("*/nrfutil/bin/nrfutil.exe"),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
        )
    if direct:
        candidates.append(Path(direct))
    candidates.append(Path.home() / ".nrfutil/bin/nrfutil.exe")
    return str(next((p for p in candidates if p.is_file()), ""))


def tool_environment(executable):
    env = os.environ.copy()
    bundled_home = Path(executable).resolve().parent.parent / "home"
    if bundled_home.is_dir():
        env["NRFUTIL_HOME"] = str(bundled_home)
    return env


def invoke(executable, args, *, timeout=120):
    result = subprocess.run(
        [str(executable), "--json", "device", *args],
        env=tool_environment(executable),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    events = []
    for line in result.stdout.splitlines():
        try:
            event = json.loads(line)
            events.append(event)
        except ValueError:
            pass
    failures = [
        e
        for e in events
        if e.get("type") == "task_end" and e.get("data", {}).get("result") == "failed"
    ]
    if result.returncode or failures:
        detail = result.stderr.strip() or (
            json.dumps(failures[-1]) if failures else result.stdout[-3000:]
        )
        raise RuntimeError("Nordic tool failed: " + detail[:3000])
    return events


def list_probes(executable):
    events = invoke(executable, ["list"], timeout=30)
    devices = next(
        (
            e["data"]["devices"]
            for e in reversed(events)
            if isinstance(e.get("data"), dict) and "devices" in e["data"]
        ),
        [],
    )
    return [
        {"serial": d["serialNumber"], "board": d.get("devkit", {}).get("boardVersion", "Unknown")}
        for d in devices
        if d.get("traits", {}).get("jlink") and d.get("serialNumber")
    ]


def verify_probe(executable, serial):
    if serial not in {p["serial"] for p in list_probes(executable)}:
        raise ValueError("Selected probe is no longer connected.")
    events = invoke(executable, ["device-info", "--serial-number", serial], timeout=30)
    devices = next(
        (
            e["data"]["devices"]
            for e in reversed(events)
            if isinstance(e.get("data"), dict) and "devices" in e["data"]
        ),
        [],
    )
    identity = next(
        (
            d.get("deviceInfo", {}).get("jlink", {})
            for d in devices
            if d.get("serialNumber") == serial
        ),
        {},
    )
    if identity.get("deviceName") != "nRF54LM20B":
        raise ValueError(
            "This package requires an nRF54LM20B. The selected probe reports another chip."
        )
    return identity


def flash(executable, serial, package, emit=lambda value: None):
    import tempfile

    verify_probe(executable, serial)
    emit("Probe identity verified. Programming bootloader and application...")
    with tempfile.TemporaryDirectory(prefix="nodelink-flash-") as folder:
        path = Path(folder) / "initial.hex"
        path.write_bytes(package.initial_hex)
        invoke(
            executable,
            [
                "program",
                "--serial-number",
                serial,
                "--firmware",
                str(path),
                "--options",
                "chip_erase_mode=ERASE_ALL,verify=VERIFY_READ,reset=RESET_SYSTEM",
            ],
            timeout=180,
        )
    emit("Programming and readback verification completed; board reset.")


def main():
    import sys

    from nodelink.firmware.package import load_package

    def emit(**value):
        print(json.dumps(value), flush=True)

    try:
        action, executable = sys.argv[1:3]
        if action == "list":
            emit(probes=list_probes(executable), complete=True)
        elif action == "flash":
            serial, filename = sys.argv[3:5]
            package = load_package(filename)
            flash(executable, serial, package, lambda message: emit(message=message))
            emit(complete=True, message="Initial flash completed and verified.")
        else:
            raise ValueError("Unsupported wired operation.")
    except Exception as exc:
        emit(error=str(exc))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
