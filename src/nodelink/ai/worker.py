"""Isolate TensorFlow training and live inference from Qt and BLE threads."""

import argparse
import json
import sys
import traceback


def emit(event):
    print(json.dumps(event, allow_nan=False), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("train", "serve"))
    parser.add_argument("path")
    args = parser.parse_args()
    try:
        if args.action == "train":
            from pathlib import Path

            from nodelink.ai.model import train_experiment

            spec = json.loads(Path(args.path).read_text(encoding="utf-8"))
            report = train_experiment(
                spec["paths"],
                spec["output"],
                epochs=spec["epochs"],
                batch_size=spec["batch_size"],
                emit=emit,
            )
            emit({"event": "complete", "folder": spec["output"], "report": report})
        else:
            from pathlib import Path

            import numpy as np

            from nodelink.ai.model import backend, read_experiment

            report = read_experiment(args.path)
            keras = backend()
            model = keras.models.load_model(
                Path(args.path) / "model.keras", compile=False, safe_mode=True
            )
            if tuple(model.input_shape[1:]) != (30, 3) or tuple(model.output_shape[1:]) != (30, 3):
                raise ValueError("Model input/output shapes must be 30 by 3.")
            mean, scale = np.asarray(report["mean"]), np.asarray(report["scale"])
            emit({"event": "ready"})
            for line in sys.stdin:
                request = json.loads(line)
                values = np.asarray(request["values"], dtype=np.float32)
                if values.shape != (30, 3) or not np.isfinite(values).all():
                    raise ValueError("Inference needs 30 complete finite telemetry samples.")
                x = ((values - mean) / scale).astype(np.float32)
                prediction = np.asarray(model(x[None], training=False))[0]
                error = (x - prediction) ** 2
                emit(
                    {
                        "event": "prediction",
                        "sequence": request["sequence"],
                        "score": float(error.mean()),
                        "channel_errors": error.mean(axis=0).tolist(),
                        "actual": values.tolist(),
                        "reconstructed": (prediction * scale + mean).tolist(),
                    }
                )
    except Exception as exc:
        traceback.print_exc(file=sys.stderr)
        emit({"event": "error", "message": str(exc)})
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
