"""Load recordings, split source rows, standardize, and build independent windows."""

import csv
import math
from dataclasses import dataclass
from pathlib import Path

FEATURES = ("temperature_c", "supply_v", "rssi_dbm")
WINDOW_SIZE = 30
MIN_COMPLETE_SAMPLES = 150
COLUMNS = ("recording_id", "device_id", "sequence", "uptime_ms", *FEATURES)


@dataclass(frozen=True)
class Row:
    recording_id: str
    device_id: str
    sequence: int
    uptime_ms: int
    values: tuple

    @property
    def complete(self):
        return all(value is not None for value in self.values)


def contiguous(previous, current):
    return (
        previous.recording_id == current.recording_id
        and previous.device_id == current.device_id
        and (current.sequence - previous.sequence) & 0xFFFFFFFF == 1
        and 500 <= current.uptime_ms - previous.uptime_ms <= 2000
    )


def sample_row(recording_id, device_id, sample):
    return Row(
        recording_id,
        device_id,
        sample.sequence,
        sample.uptime_ms,
        (sample.temperature_c, sample.supply_v, sample.rssi_dbm),
    )


def write_row(writer, row):
    writer.writerow(
        (
            row.recording_id,
            row.device_id,
            row.sequence,
            row.uptime_ms,
            *("" if value is None else value for value in row.values),
        )
    )


def load_recording(path):
    rows = []
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames is None or not set(COLUMNS) <= set(reader.fieldnames):
            raise ValueError("Recording must contain NodeLink telemetry CSV columns.")
        for line, record in enumerate(reader, 2):
            if len(rows) >= 200000:
                raise ValueError("Recording is too large (maximum 200,000 samples).")
            try:
                sequence, uptime = int(record["sequence"]), int(record["uptime_ms"])
                if not 0 <= sequence <= 0xFFFFFFFF or not 0 <= uptime <= 0xFFFFFFFFFFFFFFFF:
                    raise ValueError()
                values = tuple(
                    None if record[key] in ("", None) else float(record[key]) for key in FEATURES
                )
                for value, low, high in zip(values, (-50, 0, -127), (150, 6, 20)):
                    if value is not None and (not math.isfinite(value) or not low <= value <= high):
                        raise ValueError()
                if values[1] == 0:
                    raise ValueError()
                row = Row(record["recording_id"], record["device_id"], sequence, uptime, values)
                if not row.recording_id or not row.device_id:
                    raise ValueError()
            except (ValueError, TypeError, KeyError) as exc:
                raise ValueError(f"Invalid telemetry at CSV line {line}.") from exc
            if rows and (rows[0].device_id, rows[0].recording_id) != (
                row.device_id,
                row.recording_id,
            ):
                raise ValueError("Each CSV must contain one device and one recording.")
            if rows and row.uptime_ms <= rows[-1].uptime_ms:
                raise ValueError(
                    "Recording timestamps must advance; keep reconnects in separate files."
                )
            rows.append(row)
    if not rows:
        raise ValueError("Recording contains no samples.")
    return rows


def load_recordings(paths):
    rows, identities, device = [], set(), None
    for path in paths:
        recording = load_recording(path)
        identity = (recording[0].device_id, recording[0].recording_id)
        if identity in identities:
            raise ValueError("The same recording was selected more than once.")
        if device is not None and identity[0] != device:
            raise ValueError("Train one device at a time; recordings contain different device IDs.")
        identities.add(identity)
        device = identity[0]
        rows.extend(recording)
    if not rows:
        raise ValueError("Select at least one normal recording.")
    return rows


def make_windows(rows, mean, scale):
    import numpy as np

    windows, current, previous = [], [], None
    for row in rows:
        if not row.complete or (previous is not None and not contiguous(previous, row)):
            current = []
        if row.complete:
            current.append(row.values)
            current = current[-WINDOW_SIZE:]
            if len(current) == WINDOW_SIZE:
                windows.append((np.asarray(current, dtype=np.float32) - mean) / scale)
        previous = row
    return np.asarray(windows, dtype=np.float32).reshape((-1, WINDOW_SIZE, len(FEATURES)))


def prepare_data(rows):
    import numpy as np

    if sum(row.complete for row in rows) < MIN_COMPLETE_SAMPLES:
        raise ValueError(
            f"Record at least {MIN_COMPLETE_SAMPLES} complete samples (about 2.5 minutes); longer is better."
        )
    first, second = int(len(rows) * 0.6), int(len(rows) * 0.8)
    partitions = (rows[:first], rows[first:second], rows[second:])
    train_values = np.asarray(
        [row.values for row in partitions[0] if row.complete], dtype=np.float32
    )
    if not len(train_values):
        raise ValueError("Training partition has no complete samples.")
    mean = train_values.mean(axis=0)
    # Do not amplify quantization noise in nearly constant channels.
    scale = np.maximum(train_values.std(axis=0), np.asarray([0.25, 0.005, 1], dtype=np.float32))
    windows = tuple(make_windows(part, mean, scale) for part in partitions)
    if any(len(part) == 0 for part in windows):
        raise ValueError(
            "Each 60/20/20 partition needs 30 consecutive complete samples. "
            "Collect longer recordings without missing telemetry."
        )
    return {
        "train": windows[0],
        "validation": windows[1],
        "test": windows[2],
        "mean": mean,
        "scale": scale,
        "row_counts": [len(part) for part in partitions],
        "window_counts": [len(part) for part in windows],
    }
