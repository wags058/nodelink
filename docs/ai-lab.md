# AI Lab: board telemetry autoencoder

AI Lab follows the CSCI 541 notebook sequence: imports/constants, reading data,
standardization, a Sequential model, compile/summary, fit/history, plots,
held-out evaluation, and saved model/results. The companion notebook is
[experiments/board_autoencoder.ipynb](../experiments/board_autoencoder.ipynb).
It uses the same input preparation and experiment format as the GUI.

## Setup

From the NodeLink repository:

    uv sync --extra ai
    uv run --extra ai nodelink

The optional extra installs TensorFlow/Keras, NumPy, and Matplotlib. Ordinary
board features do not import TensorFlow or require the extra. Training and live
inference run in separate CPU processes so Qt and the BLE worker stay responsive.

## Workflow

Connect a board with the board.monitor profile and open AI Lab.

1. Data: select **Record data**. Include normal warm-up and radio variation.
   Watch complete samples, recorded time, completeness, and the incoming signal.
   Stop after a few minutes. At least 150 complete samples are required; five
   minutes or more is a useful starting point. **Manage recordings** contains
   CSV import, export, and selection controls.
2. Model: view the autoencoder diagram and parameter/window counts. Expand
   **View Keras model and preprocessing** for the course-style model summary.
   A saved experiment can also be loaded here.
3. Train: choose epochs and batch size, then **Train model**. The default is
   50 epochs, batch size 32, Adam at 0.001, and seed 42. The progress bar and
   training/validation curves update during fitting. Cancel stops the isolated
   training process.
4. Evaluate: see the held-out normal flag rate, test-window count, test MSE,
   and error histogram. The dashed line marks the validation-derived threshold.
   Expand **Full evaluation details** for MAE, the standardized-value baseline,
   training time, and parameter count. Short partitions are marked preliminary.
5. Live: select **Start analysis**. Once 30 consecutive complete measurements
   are available, the dial displays score / threshold and a familiar/unusual
   pattern status. Compare measured and reconstructed signals, inspect recent
   scores against the threshold, and choose temperature, voltage, or RSSI.
   Chart tooltips show individual values. A reconstruction shown before live
   inference starts is explicitly labeled **Saved test example**.

Recordings and experiments are saved in NodeLink's per-user application data
directory. Selected recording paths and the last loaded/trained experiment
are remembered separately for each board and restored automatically when the
application reopens, including offline. Live analysis always requires an
explicit start. Missing or incompatible saved files are skipped with a status
message; they do not prevent the page opening.

Load CSV opens the recordings directory. Export recordings copies the selected
CSV files; **Clear selection** remembers the cleared selection and keeps the
files themselves. Disconnect automatically finalizes an active recording.
**Export experiment** makes a separate copy. Missing or stale telemetry pauses
live scoring, clears the current-score dial, and displays the waiting state.

## Data preparation

The ordered source rows are split 60% training, 20% validation, 20% test before
rolling windows are made. This avoids overlapping-window leakage between splits.
A window never crosses a recording boundary, a missing reading, a skipped
sequence, or a sample interval outside 0.5-2 seconds. No missing value is
interpolated. All selected recordings must be for the same device; duplicate
recordings are rejected.

Input channels are canonical temperature in Celsius, MCU VDD in volts, and
board-received RSSI in dBm. Training-set means and standard deviations are used
for all partitions and future inference. Scale floors of 0.25 C, 0.005 V, and
1 dBm prevent amplification of quantization noise in nearly constant channels.
The GUI converts temperature to Fahrenheit for signal plots.

## Model and evaluation

The dense autoencoder has Input(30,3), Flatten, Dense(32, relu), Dense(8, relu),
Dense(32, relu), Dense(90, linear), and Reshape(30,3): 6,434 parameters.
Hidden layers use He initialization; the output uses Glorot initialization.
The targets are the input windows, so this is reconstruction rather than
classification. It uses MSE loss and MAE, not classification accuracy.

The final epoch is evaluated; there is no test-set model selection. The anomaly
threshold is the 99th percentile of validation window reconstruction errors,
with a small positive floor. It is not chosen on the test set. The simple
baseline calibrates a maximum absolute standardized-value score on validation.
Both report the fraction of held-out normal windows flagged.

These normal-only results measure false alarms, not detection accuracy.
A short recording or a changed radio environment may produce many false alarms.
The UI shows preliminary/high-false-alarm model information during live analysis.
Labeled abnormal examples and independent sessions are needed to assess
detection performance. A high score means unfamiliarity with training data,
not a diagnosed hardware fault. The score/threshold bar is not a probability.

Each experiment contains model.keras, experiment.json (settings, preprocessing,
threshold, split sizes, history, evaluation, and an example reconstruction),
and training-loss.png. NodeLink checks metadata compatibility and loads Keras
models in safe mode. As with course projects, load model files you trust.

## Notebook

Export recordings to data/ai_recordings in this repository, then run the notebook
top to bottom with the NodeLink Python environment selected as its kernel.
The notebook exposes Sequential, compile(), model.summary(), model.fit(),
training/validation plots, held-out evaluation, reconstruction plots, and model
saving. Its output folders can be loaded in the GUI. The notebook output and
exported data folders are ignored by Git.

## Validation

Software checks cover CSV validation, missing/zero readings, split-before-window
preparation, training-only scaling, boundary/gap handling, recording ownership,
disconnect finalization, offline access, both themes, real Keras training and
saving, model reload, subprocess inference, missing-data pauses, cancellation,
saved selection/model restoration, cross-device isolation, stale-score handling,
and retained earlier experiment results. Run all checks with:

    uv run --extra ai pytest tests

The anomaly model currently runs on the PC. This feature does not deploy an
inference model to the board's CPU or NPU.
