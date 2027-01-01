# Wake Word Model (`yum.onnx`)

Yum uses **OpenWakeWord** with an offline `.onnx` classifier model (`models/wake_word/yum.onnx`) to listen for **"Hey Yum"** / **"Yum"** without requiring any cloud API key.

## Built-in Default
- If `models/wake_word/yum.onnx` exists, `config.py` loads it automatically (`OWW_MODEL_PATH` can also override this in `.env`).
- If no custom `.onnx` model is present, Yum falls back to OpenWakeWord's built-in `"hey_jarvis"` model or push-to-talk shortcuts (`Win + Alt`, `Alt + Y`).

## Debugging & Custom Training
- Test your microphone and live wake-word scores:
  ```bash
  python scripts/debug_wake.py
  ```
- Generate synthetic Kokoro training samples and retrain `models/wake_word/yum.onnx` (requires `torch`):
  ```bash
  python scripts/train_yum_model.py
  ```
- Record personal microphone samples and train interactively:
  ```bash
  python scripts/train_wake_word.py record --word "Yum" --num-samples 50
  python scripts/train_wake_word.py train --word "Yum" --epochs 50
  ```
