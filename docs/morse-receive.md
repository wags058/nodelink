# Morse receive

**Status: experimental and unfinished.** The microphone, BLE transfer, on-board
classifier, and returned-text display are connected. Reliable decoding of real
microphone audio has not been established. Recognition accuracy, character
framing, and sustained throughput remain open work.

The steps below describe how to try the current prototype. Synthetic regression
results and a short integration test are reported separately from real-audio
performance.

Connect the LumaSeq development board running firmware **1.0.4+0** or newer, then select **Morse receive** in NodeLink. Select the computer microphone, match the incoming tone frequency and sending speed, and press **Start listening**. Start with **600 Hz, 8 WPM**. Stop listening closes the microphone and cancels pending decoding. Converted text remains until Clear text is pressed.

The current model receives A–Z and 0–9 at a configured 7–15 WPM. Word spaces come from audio timing. It does not recognize punctuation, speech, or overlapping stations. Match the tone manually and test in a quiet room first. Microphone permissions must allow desktop applications.

## Data path

The computer captures PCM with Qt Multimedia, extracts a narrow-band tone envelope at 16 Hz, and frames individual characters using the configured speed. It normalizes the envelope and uploads 64 unsigned samples, representing a four-second window. **No character classifier or TensorFlow runs in the desktop receive path.** The selected neural network runs in portable C on the Nordic board and returns one character, sequence number, input checksum, and inference duration over BLE. The receive tab displays only matching board results.

BLE writes fit the default 20-byte ATT payload. Begin/data/finish messages carry the sequence; four data writes carry 16 samples each. Reset cancels queued work. The board runs inference on a separate low-priority thread so Bluetooth remains responsive. Desktop queuing is bounded and stops capture on overload or timeout. Disconnects clear pending work; stale responses cannot append text.

Service: `8e7b0030-6c3a-4d2f-9b51-2e8f0a6c4d90`; write characteristic `0031`, result characteristic `0032` with the same suffix. Result format: little-endian `<BBBBHHIII>` = version, status, ASCII character, uncalibrated softmax score (0–100), sequence, model ID, revision, inference milliseconds, CRC32 of the 64 samples. Model ID is 1. Firmware and desktop protocol definitions must change together for incompatible replacements.

## Selected model and checks

The sole model and export tools live in the sibling `lumaseq/model` directory. Older experimental implementations and models were removed from both working trees. Existing committed playback and other NodeLink features remain available.

`lumaseq/tests/fixtures/morse_receive.npz` contains 360 held-out synthetic examples and expected portable-C predictions. This is a numerical regression fixture, not recorded microphone audio. On it, C/Keras prediction agreement is 99.44%, and both score 87.22% against labels. This does not establish microphone accuracy. The model scored about 54.47% on the original benchmark and 86.82% on the separate timing/noise benchmark; those datasets measure different conditions.

Run desktop checks from NodeLink: `.venv\Scripts\python -m pytest -q`.

Run the explicitly selected physical board regression: `.venv\Scripts\python -m pytest tests/hardware/test_morse_receive_live.py --run-hardware --device BOARD_BLE_ADDRESS -q -s`. It checks 36 saved inputs against portable-C predictions, including sequence, CRC, model ID, and latency. It tests the BLE/inference path; try actual microphone audio separately.

## Initial hardware performance

The 1.0.4 baseline took about 1.27 seconds per character on the nRF54LM20B, plus BLE transfer time. Start with short messages at 8 WPM and leave pauses between words. The speed control configures audio framing; it does not guarantee sustained processing at every speed. Faster or long streams can fill the bounded queue and stop capture with a status message. Synthetic 600 Hz PCM spelling SOS passed through the actual desktop audio front end and the board, returning SOS. The Yeti Nano microphone also opened and delivered 23 envelope blocks in a 1.5-second capture check. Room-audio decoding accuracy remains unmeasured.
