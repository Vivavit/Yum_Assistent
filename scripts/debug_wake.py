"""Live wake-word score debug. Speak 'Hey Yum' and watch the score."""
import sys
import time
from pathlib import Path
import numpy as np
import sounddevice as sd
from scipy.signal import resample_poly
from openwakeword import Model

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from config import (
    INPUT_DEVICE_NAME_HINT,
    EXCLUDED_INPUT_DEVICE_HINTS,
    OWW_THRESHOLD,
    OWW_INPUT_GAIN,
    OWW_MODEL_PATH,
    OWW_SAMPLE_RATE,
    OWW_FRAME_SIZE,
    OWW_INFERENCE_FRAMEWORK,
)

devices = sd.query_devices()
hint = INPUT_DEVICE_NAME_HINT.lower()
excluded = [e.lower() for e in EXCLUDED_INPUT_DEVICE_HINTS]

print("Input devices:")
for i, d in enumerate(devices):
    if d["max_input_channels"] <= 0:
        continue
    name = d["name"]
    skip = any(e in name.lower() for e in excluded)
    match = hint in name.lower()
    tag = " [EXCLUDED]" if skip else (" [HINT MATCH]" if match else "")
    print(f"  {i}: {name} @ {d['default_samplerate']} Hz{tag}")

candidates = sorted(
    (
        (idx, dev)
        for idx, dev in enumerate(devices)
        if dev["max_input_channels"] > 0
        and not any(e in dev["name"].lower() for e in excluded)
    ),
    key=lambda item: hint not in item[1]["name"].lower(),
)

valid_candidate = None
for idx, dev in candidates:
    sr = int(dev.get("default_samplerate", 16000))
    try:
        test_stream = sd.InputStream(
            device=idx,
            samplerate=sr,
            channels=1,
            dtype="float32",
            blocksize=512,
            callback=lambda *args: None,
        )
        test_stream.start()
        test_stream.stop()
        test_stream.close()
        valid_candidate = (idx, dev)
        break
    except Exception as err:
        print(f"  Note: Device [{idx}] {dev['name']} cannot be opened right now: {err}")

if not valid_candidate:
    if INPUT_DEVICE_NAME_HINT:
        print(f"\n[ERROR] No active, functioning microphone found matching '{INPUT_DEVICE_NAME_HINT}'.")
    else:
        print("\n[ERROR] No active, functioning microphone found.")
    print("Please verify:")
    print("  1. Your microphone or headset is plugged in / connected in Windows Settings.")
    print("  2. Windows microphone privacy is enabled (Settings -> Privacy & security -> Microphone).")
    raise SystemExit(1)

device_idx, device_info = valid_candidate
samplerate = OWW_SAMPLE_RATE
try:
    sd.check_input_settings(device=device_idx, samplerate=OWW_SAMPLE_RATE, channels=1, dtype="float32")
except Exception:
    samplerate = int(device_info["default_samplerate"])

model_target = str(OWW_MODEL_PATH) if OWW_MODEL_PATH and Path(OWW_MODEL_PATH).exists() else "hey_jarvis"
score_key = Path(model_target).stem if OWW_MODEL_PATH and Path(OWW_MODEL_PATH).exists() else "hey_jarvis"
wake_name = "Hey Yum" if "yum" in score_key.lower() else "Hey Jarvis"

print(f"\nUsing: [{device_idx}] {device_info['name']} @ {samplerate} Hz")
print(f"Threshold: {OWW_THRESHOLD}  gain: {OWW_INPUT_GAIN}")
print(f"Loading wake model: {model_target} (listening for '{wake_name}')...")
model = Model(wakeword_models=[model_target], inference_framework=OWW_INFERENCE_FRAMEWORK)

buffer = np.array([], dtype=np.float32)
peak = 0.0
max_score = 0.0


def callback(indata, frames, time_info, status):
    global buffer, peak
    current_in_peak = float(np.max(np.abs(indata)))
    peak = max(peak, current_in_peak)
    samples = indata.flatten().astype(np.float32)
    if samplerate != OWW_SAMPLE_RATE:
        samples = resample_poly(samples, OWW_SAMPLE_RATE, samplerate).astype(np.float32)
    buffer = np.concatenate([buffer, samples])


print(f"\nSay '{wake_name}' clearly. Ctrl+C to stop.\n")
with sd.InputStream(
    device=device_idx,
    samplerate=samplerate,
    channels=1,
    dtype="float32",
    callback=callback,
    blocksize=OWW_FRAME_SIZE,
):
    try:
        while True:
            while len(buffer) >= OWW_FRAME_SIZE:
                frame = buffer[:OWW_FRAME_SIZE]
                buffer = buffer[OWW_FRAME_SIZE:]
                frame_peak = float(np.max(np.abs(frame)))
                if frame_peak > 0:
                    effective_gain = min(OWW_INPUT_GAIN, 0.85 / frame_peak)
                    boosted = frame * effective_gain
                else:
                    boosted = frame
                pcm = (boosted * 32767.0).astype(np.int16)
                scores = model.predict(pcm)
                score = float(scores.get(score_key, 0.0))
                max_score = max(max_score, score)
                if score >= 0.05:
                    print(
                        f"score={score:.3f}  peak={frame_peak:.3f}  gain={effective_gain:.1f}x  "
                        f"{'WAKE!' if score >= OWW_THRESHOLD else ''}"
                    )
            time.sleep(0.02)
    except KeyboardInterrupt:
        print(f"\nDone. max_score={max_score:.3f} peak={peak:.3f}")
        if peak < 0.01:
            print("Mic is nearly silent — wrong device or muted.")
        elif max_score < OWW_THRESHOLD:
            print(
                f"Heard audio but never reached threshold {OWW_THRESHOLD}. "
                "Try lowering OWW_THRESHOLD or speaking closer."
            )
