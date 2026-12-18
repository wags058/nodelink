"""CSCI 541-style Sequential model: define, compile, fit, evaluate, save."""

import json
import math
import time
from functools import lru_cache
from pathlib import Path

from nodelink.ai.data import FEATURES, WINDOW_SIZE

SEED = 42
EPOCHS = 50
BATCH_SIZE = 32
LEARNING_RATE = 0.001


@lru_cache(maxsize=1)
def backend():
    import os

    os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
    import tensorflow as tf
    from tensorflow import keras

    tf.config.threading.set_intra_op_parallelism_threads(1)
    tf.config.threading.set_inter_op_parallelism_threads(1)
    keras.utils.set_random_seed(SEED)
    return keras


def build_model(keras):
    from tensorflow.keras.layers import Dense, Flatten, Input, Reshape
    from tensorflow.keras.models import Sequential

    model = Sequential(name="board_autoencoder")
    model.add(Input(shape=(WINDOW_SIZE, len(FEATURES))))
    model.add(Flatten())
    model.add(
        Dense(32, activation="relu", kernel_initializer="he_normal", bias_initializer="zeros")
    )
    model.add(
        Dense(
            8,
            activation="relu",
            kernel_initializer="he_normal",
            bias_initializer="zeros",
            name="compressed_representation",
        )
    )
    model.add(
        Dense(32, activation="relu", kernel_initializer="he_normal", bias_initializer="zeros")
    )
    model.add(
        Dense(
            WINDOW_SIZE * len(FEATURES),
            activation="linear",
            kernel_initializer="glorot_uniform",
            bias_initializer="zeros",
        )
    )
    model.add(Reshape((WINDOW_SIZE, len(FEATURES))))
    return model


def compile_model(model, keras, learning_rate=LEARNING_RATE):
    model.compile(
        loss="mse", optimizer=keras.optimizers.Adam(learning_rate=learning_rate), metrics=["mae"]
    )


def evaluate_model(model, data):
    import numpy as np

    validation_prediction = np.asarray(model(data["validation"], training=False))
    validation_error = np.mean((data["validation"] - validation_prediction) ** 2, axis=(1, 2))
    threshold = max(float(np.quantile(validation_error, 0.99)), 1e-6)
    test_metrics = model.evaluate(data["test"], data["test"], verbose=0, return_dict=True)
    test_prediction = np.asarray(model(data["test"], training=False))
    test_error = np.mean((data["test"] - test_prediction) ** 2, axis=(1, 2))
    baseline_validation = np.max(np.abs(data["validation"]), axis=(1, 2))
    baseline_threshold = max(float(np.quantile(baseline_validation, 0.99)), 1e-6)
    baseline_test = np.max(np.abs(data["test"]), axis=(1, 2))
    return {
        "threshold": threshold,
        "threshold_percentile": 99,
        "test_mse": float(test_metrics["loss"]),
        "test_mae": float(test_metrics["mae"]),
        "test_flagged_fraction": float(np.mean(test_error > threshold)),
        "baseline_threshold": baseline_threshold,
        "baseline_flagged_fraction": float(np.mean(baseline_test > baseline_threshold)),
        "validation_errors": validation_error.tolist(),
        "test_errors": test_error.tolist(),
        "example_actual": (data["test"][-1] * data["scale"] + data["mean"]).tolist(),
        "example_reconstructed": (test_prediction[-1] * data["scale"] + data["mean"]).tolist(),
        "preliminary": min(data["window_counts"][1:]) < 20,
    }


def save_experiment(output, model, data, history, evaluation, *, device_id, config, elapsed):
    folder = Path(output)
    folder.mkdir(parents=True, exist_ok=True)
    model.save(folder / "model.keras")
    report = {
        "version": 1,
        "device_id": device_id,
        "features": list(FEATURES),
        "window_size": WINDOW_SIZE,
        "mean": data["mean"].tolist(),
        "scale": data["scale"].tolist(),
        "row_counts": data["row_counts"],
        "window_counts": data["window_counts"],
        "history": history,
        "config": config,
        "training_seconds": elapsed,
        "parameters": model.count_params(),
        **evaluation,
    }
    (folder / "experiment.json").write_text(
        json.dumps(report, indent=2, allow_nan=False), encoding="utf-8"
    )
    return report


def read_experiment(folder):
    folder = Path(folder)
    report = json.loads((folder / "experiment.json").read_text(encoding="utf-8"))
    if not isinstance(report, dict):
        raise ValueError("Experiment metadata must be a JSON object.")
    if (
        report.get("version") != 1
        or report.get("features") != list(FEATURES)
        or report.get("window_size") != WINDOW_SIZE
    ):
        raise ValueError("This is not a compatible NodeLink autoencoder experiment.")
    for name in ("mean", "scale"):
        values = report.get(name)
        if not isinstance(values, list) or len(values) != len(FEATURES):
            raise ValueError("Invalid model preprocessing metadata.")
        if not all(isinstance(v, (float, int)) and math.isfinite(v) for v in values):
            raise ValueError("Non-finite model preprocessing metadata.")
        if name == "scale" and min(values) <= 0:
            raise ValueError("Model scales must be positive.")
    threshold = report.get("threshold")
    if not isinstance(threshold, (int, float)) or not math.isfinite(threshold) or threshold <= 0:
        raise ValueError("Invalid anomaly threshold.")
    try:
        if not isinstance(report["device_id"], str):
            raise ValueError()
        for key in ("test_mse", "test_mae", "training_seconds"):
            value = report[key]
            if not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
                raise ValueError()
        for key in ("test_flagged_fraction", "baseline_flagged_fraction"):
            if not isinstance(report[key], (int, float)) or not 0 <= report[key] <= 1:
                raise ValueError()
        counts = report["window_counts"]
        if len(counts) != 3 or any(not isinstance(v, int) or v < 1 for v in counts):
            raise ValueError()
        if not isinstance(report["parameters"], int) or report["parameters"] < 1:
            raise ValueError()
        history = report["history"]
        for key in ("loss", "val_loss"):
            if not isinstance(history[key], list) or not history[key]:
                raise ValueError()
            if not all(
                isinstance(v, (int, float)) and math.isfinite(v) and v >= 0 for v in history[key]
            ):
                raise ValueError()
        for key in ("example_actual", "example_reconstructed"):
            values = report[key]
            if len(values) != WINDOW_SIZE or any(len(row) != len(FEATURES) for row in values):
                raise ValueError()
            if not all(
                isinstance(v, (int, float)) and math.isfinite(v) for row in values for v in row
            ):
                raise ValueError()
        if not isinstance(report["preliminary"], bool):
            raise ValueError()
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("Experiment results metadata is incomplete or invalid.") from exc
    if not (folder / "model.keras").is_file():
        raise ValueError("Model file is missing from this experiment folder.")
    return report


def train_experiment(paths, output, *, epochs=EPOCHS, batch_size=BATCH_SIZE, emit=None):
    from nodelink.ai.data import load_recordings, prepare_data

    emit = emit or (lambda event: None)
    rows = load_recordings(paths)
    data = prepare_data(rows)
    keras = backend()
    model = build_model(keras)
    compile_model(model, keras)
    summary = []
    model.summary(print_fn=lambda text, **kwargs: summary.append(text))
    emit({"event": "summary", "text": "\n".join(summary)})
    emit(
        {
            "event": "prepared",
            "row_counts": data["row_counts"],
            "window_counts": data["window_counts"],
        }
    )

    class Progress(keras.callbacks.Callback):
        def on_epoch_end(self, epoch, logs=None):
            emit(
                {
                    "event": "epoch",
                    "epoch": epoch + 1,
                    "epochs": epochs,
                    **{key: float(value) for key, value in (logs or {}).items()},
                }
            )

    start = time.perf_counter()
    history = model.fit(
        data["train"],
        data["train"],
        validation_data=(data["validation"], data["validation"]),
        epochs=epochs,
        batch_size=batch_size,
        verbose=0,
        shuffle=True,
        callbacks=[Progress()],
    )
    elapsed = time.perf_counter() - start
    evaluation = evaluate_model(model, data)
    config = {
        "epochs": epochs,
        "batch_size": batch_size,
        "seed": SEED,
        "learning_rate": LEARNING_RATE,
        "split": [0.6, 0.2, 0.2],
        "architecture": "90-32-8-32-90",
    }
    report = save_experiment(
        output,
        model,
        data,
        history.history,
        evaluation,
        device_id=rows[0].device_id,
        config=config,
        elapsed=elapsed,
    )
    save_plot(output, report)
    return report


def save_plot(output, report):
    import matplotlib

    matplotlib.use("Agg")
    from matplotlib import pyplot as plt

    fig, axis = plt.subplots(figsize=(8, 4.5))
    axis.plot(
        range(1, len(report["history"]["loss"]) + 1),
        report["history"]["loss"],
        label="Training MSE",
    )
    axis.plot(
        range(1, len(report["history"]["val_loss"]) + 1),
        report["history"]["val_loss"],
        label="Validation MSE",
    )
    axis.set(xlabel="Epoch", ylabel="Reconstruction MSE", title="Training and Validation Loss")
    axis.legend()
    axis.grid(alpha=0.2)
    fig.tight_layout()
    fig.savefig(Path(output) / "training-loss.png", dpi=140)
    plt.close(fig)
