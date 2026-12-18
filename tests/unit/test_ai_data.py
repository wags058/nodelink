import csv
import json

import pytest

np = pytest.importorskip("numpy")

# Guard the optional NumPy dependency before importing the data module.
from nodelink.ai.data import (  # noqa: E402
    COLUMNS,
    Row,
    load_recording,
    load_recordings,
    make_windows,
    prepare_data,
    write_row,
)


def rows(count=180, *, device="board:a", recording="session"):
    return [
        Row(recording, device, i, i * 1000, (20 + i / 100, 3 + i / 100000, -65 + i % 5))
        for i in range(count)
    ]


def save(path, samples):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(COLUMNS)
        for sample in samples:
            write_row(writer, sample)
    return path


def test_csv_round_trip_preserves_missing_and_valid_zero(tmp_path):
    samples = [
        Row("session", "board:a", 1, 1000, (0.0, 3.0, -65.0)),
        Row("session", "board:a", 2, 2000, (None, 3.0, None)),
    ]
    assert load_recording(save(tmp_path / "data.csv", samples)) == samples


@pytest.mark.parametrize(
    "values", [(float("nan"), 3, -65), (20, 0, -65), (20, 3, 127), (151, 3, -65)]
)
def test_csv_rejects_invalid_readings(tmp_path, values):
    with pytest.raises(ValueError, match="line"):
        load_recording(save(tmp_path / "bad.csv", [Row("s", "a", 1, 1000, values)]))


def test_raw_split_precedes_windows_and_scaler_uses_only_training_rows():
    samples = rows(180)
    data = prepare_data(samples)
    assert data["row_counts"] == [108, 36, 36]
    assert data["window_counts"] == [79, 7, 7]
    assert data["mean"][0] == pytest.approx(np.mean([row.values[0] for row in samples[:108]]))
    restored_train = data["train"] * data["scale"] + data["mean"]
    restored_val = data["validation"] * data["scale"] + data["mean"]
    restored_test = data["test"] * data["scale"] + data["mean"]
    assert restored_train[-1, -1, 0] == pytest.approx(samples[107].values[0])
    assert restored_val[0, 0, 0] == pytest.approx(samples[108].values[0])
    assert restored_test[0, 0, 0] == pytest.approx(samples[144].values[0])


def test_windows_do_not_cross_missing_data_or_recording_boundaries():
    a = rows(29)
    b = rows(29, recording="other")
    assert len(make_windows(a + b, np.zeros(3), np.ones(3))) == 0
    samples = rows(60)
    samples[30] = Row("session", "board:a", 30, 30000, (None, 3, -65))
    windows = make_windows(samples, np.zeros(3), np.ones(3))
    assert len(windows) == 1


def test_scaling_floor_does_not_amplify_constant_channels():
    samples = [Row("s", "a", i, i * 1000, (25.0, 3.0, -65.0)) for i in range(150)]
    data = prepare_data(samples)
    assert data["scale"] == pytest.approx([0.25, 0.005, 1])
    assert np.max(np.abs(data["train"])) < 0.001


def test_duplicate_recordings_and_mixed_devices_are_rejected(tmp_path):
    a = save(tmp_path / "a.csv", rows())
    b = save(tmp_path / "b.csv", rows(device="board:b"))
    with pytest.raises(ValueError, match="more than once"):
        load_recordings([a, a])
    with pytest.raises(ValueError, match="different device"):
        load_recordings([a, b])


def test_insufficient_contiguous_data_has_actionable_error():
    with pytest.raises(ValueError, match="150"):
        prepare_data(rows(149))
    samples = [Row("s", "a", i * 2, i * 2000, (25, 3, -65)) for i in range(180)]
    with pytest.raises(ValueError, match="consecutive"):
        prepare_data(samples)


@pytest.mark.parametrize("metadata", [[], None, 7, "invalid"])
def test_loading_non_object_experiment_metadata_is_actionable(tmp_path, metadata):
    from nodelink.ai.model import read_experiment

    (tmp_path / "experiment.json").write_text(json.dumps(metadata), encoding="utf-8")
    with pytest.raises(ValueError, match="JSON object"):
        read_experiment(tmp_path)
