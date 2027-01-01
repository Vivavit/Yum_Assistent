#!/usr/bin/env python3
"""
Train a custom wake word model for Yum using OpenWakeWord.

Usage:
    1. Run this script to record training samples:
       python scripts/train_wake_word.py record --word "Yum" --num-samples 50

    2. Train the model:
       python scripts/train_wake_word.py train --word "Yum" --epochs 50

    3. Test the model:
       python scripts/train_wake_word.py test --model-path models/wake_word/yum.onnx

    4. Copy the trained model to models/wake_word/yum.onnx and set OWW_MODEL_PATH in .env
"""

import argparse
import os
import sys
import wave
import numpy as np
import sounddevice as sd
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import OWW_SAMPLE_RATE, OWW_FRAME_SIZE, INPUT_DEVICE_NAME_HINT, EXCLUDED_INPUT_DEVICE_HINTS


def find_input_device():
    """Find a usable microphone."""
    devices = sd.query_devices()
    hint = INPUT_DEVICE_NAME_HINT.lower()

    candidates = sorted(
        (
            (idx, dev)
            for idx, dev in enumerate(devices)
            if dev["max_input_channels"] > 0
            and not any(
                excluded.lower() in dev["name"].lower()
                for excluded in EXCLUDED_INPUT_DEVICE_HINTS
            )
        ),
        key=lambda item: hint not in item[1]["name"].lower(),
    )

    for idx, dev in candidates:
        try:
            with sd.InputStream(
                device=idx,
                samplerate=int(dev["default_samplerate"]),
                channels=1,
                dtype="int16",
                blocksize=512,
            ):
                return idx, dev
        except Exception:
            continue

    return None, None


def record_samples(word: str, num_samples: int, output_dir: Path):
    """Record wake word samples for training."""
    output_dir.mkdir(parents=True, exist_ok=True)

    device_idx, device_info = find_input_device()
    if device_idx is None:
        print("No suitable microphone found!")
        return False

    samplerate = OWW_SAMPLE_RATE
    print(f"Using device: {device_info['name']} at {samplerate} Hz")
    print(f"Recording {num_samples} samples of '{word}'...")
    print("Press Enter to start each recording, speak the wake word, then press Enter to stop.")

    for i in range(num_samples):
        input(f"\nSample {i+1}/{num_samples}: Press Enter to start recording...")
        print("Recording... Speak now!")

        frames = []
        stop_event = False

        def callback(indata, frames_count, time_info, status):
            if status:
                pass
            frames.append((indata.flatten() * 32767).astype(np.int16).copy())

        def wait_for_enter():
            nonlocal stop_event
            try:
                input()
            except EOFError:
                pass
            stop_event = True

        import threading
        stop_thread = threading.Thread(target=wait_for_enter, daemon=True)
        stop_thread.start()

        stream = sd.InputStream(
            device=device_idx,
            samplerate=samplerate,
            channels=1,
            dtype="float32",
            callback=callback,
            blocksize=OWW_FRAME_SIZE,
        )
        stream.start()

        while not stop_event:
            import time
            time.sleep(0.1)

        stream.stop()
        stream.close()

        if frames:
            audio = np.concatenate(frames)
            # Save as WAV
            filepath = output_dir / f"{word}_{len(list(output_dir.glob(f'{word}_*.wav')))+1:03d}.wav"
            with wave.open(str(filepath), 'wb') as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(samplerate)
                wf.writeframes(np.concatenate(frames).astype(np.int16).tobytes())
            print(f"Saved: {filepath}")
        else:
            print("No audio captured!")

    print(f"\nRecorded {num_samples} samples in {output_dir}")
    return True


def train_model(word: str, data_dir: Path, model_output: Path, epochs: int = 50):
    """Train a custom wake word model using OpenWakeWord training script."""
    try:
        from openwakeword.train import train
    except ImportError:
        print("OpenWakeWord training module not available. Install with: pip install openwakeword[train]")
        return False

    print(f"Training model for '{word}'...")
    # This would use OpenWakeWord's training API
    # For now, we'll provide instructions
    print(f"""
Training a custom model requires the OpenWakeWord training script.
Run this command manually:

    openwakeword-train \\
        --target_phrase "{word}" \\
        --training_data_dir {data_dir} \\
        --output_dir {model_output.parent} \\
        --epochs {epochs} \\
        --batch_size 32

After training, convert the model to ONNX:
    openwakeword-convert --model_path {model_output.parent}/best_model.tflite --output_path {model_output}

Then set OWW_MODEL_PATH={model_output} in your .env file
""")
    return True


def test_model(model_path: Path):
    """Test a trained model with live microphone."""
    from wake_word import WakeWordListener
    import time

    print(f"Testing model: {model_path}")
    listener = WakeWordListener(
        on_wake=lambda: print('WOKE!'),
        on_error=lambda e: print(f'Error: {e}'),
        speak_acknowledgment=lambda t: print(f'TTS: {t}'),
    )

    # Override model path
    import wake_word
    wake_word.OWW_MODEL_PATH = model_path

    result = listener.initialize()
    if not result:
        print("Failed to initialize")
        return False

    listener.start()
    print("Listening... Say the wake word!")
    woke = listener.wait_for_wake(timeout=30)
    print("Wake detected:", woke)
    listener.stop()
    return woke


def main():
    parser = argparse.ArgumentParser(description="Train custom wake word model for Yum")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # Record command
    record_parser = subparsers.add_parser("record", help="Record wake word samples")
    record_parser.add_argument("--word", default="Yum", help="Wake word to record")
    record_parser.add_argument("--num-samples", type=int, default=50, help="Number of samples to record")
    record_parser.add_argument("--output-dir", default="data/wake_word_samples", help="Output directory")

    # Train command
    train_parser = subparsers.add_parser("train", help="Train custom model")
    train_parser.add_argument("--word", default="Yum", help="Wake word to train")
    train_parser.add_argument("--data-dir", default="data/wake_word_samples", help="Training data directory")
    train_parser.add_argument("--output", default="models/wake_word/yum.onnx", help="Output model path")
    train_parser.add_argument("--epochs", type=int, default=50, help="Training epochs")

    # Test command
    test_parser = subparsers.add_parser("test", help="Test trained model")
    test_parser.add_argument("--model-path", default="models/wake_word/yum.onnx", help="Path to trained model")

    args = parser.parse_args()

    if args.command == "record":
        output_dir = Path(args.output_dir)
        record_samples(args.word, args.num_samples, output_dir)
    elif args.command == "train":
        data_dir = Path(args.data_dir)
        model_output = Path(args.output)
        train_model(args.word, data_dir, model_output, args.epochs)
    elif args.command == "test":
        model_path = Path(args.model_path)
        test_model(model_path)


if __name__ == "__main__":
    import threading
    import sys
    main()