"""
Train a custom OpenWakeWord model for "Yum" and "Hey Yum".
Synthesizes multi-voice audio using Kokoro TTS, extracts OpenWakeWord
embeddings in streaming 80ms frames, trains a PyTorch classifier,
and exports directly to models/wake_word/yum.onnx.
"""

import os
import sys
import time
import random
from pathlib import Path
import numpy as np
from scipy.signal import resample_poly
import torch
import torch.nn as nn
from torch.utils.data import TensorDataset, DataLoader

# Ensure project root is on sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from audio.tts import get_kokoro
from openwakeword.utils import AudioFeatures
import openwakeword

# ============================================================
# CONFIGURATION
# ============================================================
OUTPUT_MODEL_PATH = PROJECT_ROOT / "models" / "wake_word" / "yum.onnx"
OUTPUT_MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)

VOICES = [
    # Diverse female voices
    "af_bella", "af_sarah", "af_heart", "af_alloy", "af_nicole", "af_sky",
    "af_aoede", "af_jessica", "bf_alice", "bf_emma", "bf_isabella", "bf_lily",
    # Diverse male voices
    "am_adam", "am_michael", "am_eric", "am_echo", "am_liam", "am_fenrir",
    "am_onyx", "bm_george", "bm_daniel", "bm_lewis",
]

POSITIVE_PHRASES = [
    "Hey Yum",
    "Yum",
    "Hey, Yum!",
    "Hey Yum!",
    "OK Yum",
    "Yo Yum",
    "Hi Yum",
    "Yum.",
]

NEGATIVE_CONFUSERS = [
    # Rhymes & near-homophones
    "gum", "hum", "sum", "some", "come", "thumb", "drum", "plum",
    "chum", "dumb", "rum", "yummy", "yuck", "yum yum", "yo", "yap",
    "yam", "young", "yes", "yeah", "run", "sun", "fun", "bun",
    "bubble gum", "big thumb", "chewing gum", "some more", "come here",
    "Hey You", "Hey Young", "Hey Mom", "Hey Son", "Hey Tom", "Hey Sam",
]

NEGATIVE_ASSISTANTS = [
    "Hey Jarvis", "Jarvis", "Alexa", "Hey Siri", "OK Google",
    "Hey Google", "Hey Computer", "Computer", "Cortana", "Siri",
]

NEGATIVE_SENTENCES = [
    "hello", "hello friend", "how are you today", "open the browser",
    "play some music please", "what is the weather like", "search youtube",
    "take a screenshot now", "pause playback", "resume the video",
    "cancel that command", "stop talking", "thank you very much",
    "good morning everyone", "good night sleep well", "are you there right now",
    "can you help me with this problem", "turn up the volume please",
    "turn down the volume", "mute the microphone", "click the search button",
    "close this tab", "open a new window", "write a note for tomorrow",
    "what time is it right now", "read the text on my screen",
    "I am going out for lunch", "let us start the project meeting",
    "check my email inbox", "set a timer for ten minutes",
    "remind me to call John at five", "delete the temporary file",
    "navigate to the home page", "scroll down the web page",
    "this is a simple test", "the quick brown fox jumps over the lazy dog",
    "everything looks good to me", "we need to finish this today",
    "artificial intelligence is fascinating", "have a wonderful day ahead",
]


class YumWakeClassifierNet(nn.Module):
    """
    OpenWakeWord compatible feed-forward classifier.
    Matches the official OpenWakeWord architecture (1536 -> 128 -> 128 -> 1).
    """

    def __init__(self, input_dim: int = 16 * 96, layer_dim: int = 128):
        super().__init__()
        self.flatten = nn.Flatten()
        self.layer1 = nn.Linear(input_dim, layer_dim)
        self.ln1 = nn.LayerNorm(layer_dim)
        self.relu1 = nn.ReLU()
        self.drop1 = nn.Dropout(0.1)

        self.layer2 = nn.Linear(layer_dim, layer_dim)
        self.ln2 = nn.LayerNorm(layer_dim)
        self.relu2 = nn.ReLU()
        self.drop2 = nn.Dropout(0.1)

        self.out_layer = nn.Linear(layer_dim, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = self.flatten(x)
        x = self.drop1(self.relu1(self.ln1(self.layer1(x))))
        x = self.drop2(self.relu2(self.ln2(self.layer2(x))))
        logits = self.out_layer(x)
        return torch.sigmoid(logits)


def synthesize_clip(kokoro, text: str, voice: str, speed: float) -> np.ndarray:
    """Synthesize 16kHz float32 audio clip."""
    samples, sr = kokoro.create(text, voice=voice, speed=speed, lang="en-us")
    if sr != 16000:
        samples = resample_poly(samples, 16000, sr)
    return samples.astype(np.float32)


def add_noise(audio: np.ndarray, snr_db: float = 30.0) -> np.ndarray:
    """Add Gaussian noise at specified SNR."""
    p_signal = np.mean(audio ** 2)
    if p_signal <= 1e-8:
        return audio
    p_noise = p_signal / (10 ** (snr_db / 10))
    noise = np.random.normal(0, np.sqrt(p_noise), size=audio.shape).astype(np.float32)
    return audio + noise


def generate_dataset():
    """Synthesize audio and extract streaming OpenWakeWord feature windows."""
    kokoro = get_kokoro()
    af = AudioFeatures()

    X_pos = []
    X_neg = []

    print("--- 1. Generating Positive Examples (Hey Yum / Yum) ---")
    # Generate ~60 positive utterances across voices and speeds
    pos_samples = []
    for phrase in POSITIVE_PHRASES:
        for voice in random.sample(VOICES, 8):
            for speed in [0.90, 1.05]:
                pos_samples.append((phrase, voice, speed))

    # Shuffle to pick ~60-70 clips
    random.shuffle(pos_samples)
    pos_samples = pos_samples[:70]

    for phrase, voice, speed in pos_samples:
        try:
            s16 = synthesize_clip(kokoro, phrase, voice, speed)
        except Exception:
            continue

        vol = random.uniform(0.6, 1.2)
        s16 = s16 * vol

        lead_s = int(random.uniform(0.8, 1.2) * 16000)
        trail_s = int(0.8 * 16000)
        audio = np.concatenate([np.zeros(lead_s, dtype=np.float32), s16, np.zeros(trail_s, dtype=np.float32)])

        if random.random() < 0.5:
            audio = add_noise(audio, snr_db=random.uniform(25.0, 40.0))

        pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16)
        af.reset()

        utter_end_frame = (lead_s + len(s16)) // 1280
        lead_frames = lead_s // 1280

        for f_idx, i in enumerate(range(0, len(pcm) - 1280, 1280)):
            frame = pcm[i : i + 1280]
            af(frame)
            feat = af.get_features(16)

            # Only the 2 frames right when the wake word finishes are true positives
            if utter_end_frame <= f_idx <= utter_end_frame + 2:
                X_pos.append(feat[0].copy())
            elif f_idx < lead_frames - 2:
                if random.random() < 0.1:
                    X_neg.append(feat[0].copy())

    print(f"Extracted {len(X_pos)} positive feature windows from {len(pos_samples)} clips.")

    print("--- 2. Generating Negative Speech (Rhymes, Other Assistants, Everyday Sentences) ---")
    neg_prompts = (
        NEGATIVE_CONFUSERS * 2
        + NEGATIVE_ASSISTANTS * 3
        + NEGATIVE_SENTENCES * 2
    )
    random.shuffle(neg_prompts)
    # Take ~140 diverse negative clips
    neg_prompts = neg_prompts[:140]

    for phrase in neg_prompts:
        voice = random.choice(VOICES)
        speed = random.choice([0.90, 1.0, 1.10])
        try:
            s16 = synthesize_clip(kokoro, phrase, voice, speed)
        except Exception:
            continue

        vol = random.uniform(0.5, 1.2)
        s16 = s16 * vol

        lead_s = int(random.uniform(0.4, 0.8) * 16000)
        trail_s = int(0.5 * 16000)
        audio = np.concatenate([np.zeros(lead_s, dtype=np.float32), s16, np.zeros(trail_s, dtype=np.float32)])

        if random.random() < 0.5:
            audio = add_noise(audio, snr_db=random.uniform(22.0, 38.0))

        pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16)
        af.reset()
        for i in range(0, len(pcm) - 1280, 1280):
            af(pcm[i : i + 1280])
            feat = af.get_features(16)
            X_neg.append(feat[0].copy())

    print(f"Total negative speech frames: {len(X_neg)}")

    print("--- 3. Generating Ambient Silence & Fan Noise Negatives ---")
    for _ in range(40):
        # Silence & low rumble
        noise = np.random.normal(0, random.uniform(0.0005, 0.02), size=32000).astype(np.float32)
        pcm = (np.clip(noise, -1.0, 1.0) * 32767).astype(np.int16)
        af.reset()
        for i in range(0, len(pcm) - 1280, 1280):
            af(pcm[i : i + 1280])
            feat = af.get_features(16)
            X_neg.append(feat[0].copy())

    print(f"Final dataset: {len(X_pos)} positive samples, {len(X_neg)} negative samples.")
    print(f"Positive fraction: {len(X_pos) / (len(X_pos) + len(X_neg)) * 100:.2f}%")

    X_pos = np.array(X_pos, dtype=np.float32)
    X_neg = np.array(X_neg, dtype=np.float32)
    y_pos = np.ones((len(X_pos), 1), dtype=np.float32)
    y_neg = np.zeros((len(X_neg), 1), dtype=np.float32)

    X = np.concatenate([X_pos, X_neg], axis=0)
    y = np.concatenate([y_pos, y_neg], axis=0)

    # Shuffle
    indices = np.arange(len(X))
    np.random.seed(42)
    np.random.shuffle(indices)
    X = X[indices]
    y = y[indices]

    return X, y


def train_and_export(X: np.ndarray, y: np.ndarray):
    """Train neural classifier and export to ONNX."""
    print("--- 4. Training PyTorch Classifier ---")
    val_split = int(0.85 * len(X))
    X_train, y_train = X[:val_split], y[:val_split]
    X_val, y_val = X[val_split:], y[val_split:]

    train_dataset = TensorDataset(torch.from_numpy(X_train), torch.from_numpy(y_train))
    val_dataset = TensorDataset(torch.from_numpy(X_val), torch.from_numpy(y_val))

    train_loader = DataLoader(train_dataset, batch_size=64, shuffle=True)
    val_loader = DataLoader(val_dataset, batch_size=128, shuffle=False)

    device = torch.device("cpu")
    model = YumWakeClassifierNet().to(device)

    n_pos = float((y_train == 1.0).sum())
    n_neg = float((y_train == 0.0).sum())
    # Positive loss weight
    pos_weight = torch.tensor([float(n_neg / max(n_pos, 1.0)) * 0.8]).to(device)
    print(f"Train samples: {len(X_train)} (pos={int(n_pos)}, neg={int(n_neg)}, pos_weight={pos_weight.item():.2f})")

    # Weighted BCE loss
    def weighted_bce(preds, targets):
        # preds are already sigmoid outputs [0, 1]
        eps = 1e-7
        p = torch.clamp(preds, eps, 1.0 - eps)
        loss = - (pos_weight * targets * torch.log(p) + (1.0 - targets) * torch.log(1.0 - p))
        return torch.mean(loss)

    optimizer = torch.optim.AdamW(model.parameters(), lr=1e-3, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=45, eta_min=1e-5)

    best_val_f1 = 0.0
    best_weights = None

    for epoch in range(1, 46):
        model.train()
        total_loss = 0.0
        for batch_x, batch_y in train_loader:
            optimizer.zero_grad()
            preds = model(batch_x)
            loss = weighted_bce(preds, batch_y)
            loss.backward()
            optimizer.step()
            total_loss += loss.item() * len(batch_x)
        scheduler.step()

        # Validation
        model.eval()
        val_preds = []
        val_targets = []
        with torch.no_grad():
            for batch_x, batch_y in val_loader:
                preds = model(batch_x)
                val_preds.append(preds.numpy())
                val_targets.append(batch_y.numpy())

        val_preds = np.concatenate(val_preds, axis=0)
        val_targets = np.concatenate(val_targets, axis=0)

        # Threshold 0.35
        binary_preds = (val_preds >= 0.35).astype(np.float32)
        tp = np.sum((binary_preds == 1.0) & (val_targets == 1.0))
        fp = np.sum((binary_preds == 1.0) & (val_targets == 0.0))
        fn = np.sum((binary_preds == 0.0) & (val_targets == 1.0))
        tn = np.sum((binary_preds == 0.0) & (val_targets == 0.0))

        prec = tp / max(tp + fp, 1)
        rec = tp / max(tp + fn, 1)
        f1 = (2 * prec * rec) / max(prec + rec, 1e-6)
        acc = (tp + tn) / max(len(val_targets), 1)

        if f1 >= best_val_f1 or best_weights is None:
            best_val_f1 = f1
            best_weights = {k: v.cpu().clone() for k, v in model.state_dict().items()}

        if epoch % 10 == 0 or epoch == 45:
            print(
                f"Epoch {epoch:2d}/45 | Loss: {total_loss/len(X_train):.4f} | "
                f"Val Acc: {acc*100:.1f}% | Prec: {prec*100:.1f}% | Rec: {rec*100:.1f}% | F1: {f1:.3f} | FP: {fp}"
            )

    print(f"\nTraining completed. Best Val F1: {best_val_f1:.3f}")
    model.load_state_dict(best_weights)
    model.eval()

    print(f"--- 5. Exporting ONNX model to {OUTPUT_MODEL_PATH} ---")
    dummy_input = torch.randn(1, 16, 96, dtype=torch.float32)
    torch.onnx.export(
        model,
        dummy_input,
        str(OUTPUT_MODEL_PATH),
        opset_version=13,
        input_names=["input"],
        output_names=["score"],
        dynamo=False,
    )
    print("Export successful!")


def verify_trained_model():
    """Verify exported ONNX model using OpenWakeWord on synthetic test phrases."""
    print("--- 6. Verifying Trained Model with OpenWakeWord ---")
    from openwakeword import Model

    kokoro = get_kokoro()
    model = Model(wakeword_models=[str(OUTPUT_MODEL_PATH)], inference_framework="onnx")
    score_key = OUTPUT_MODEL_PATH.stem

    test_positives = [
        ("Hey Yum", "af_bella"),
        ("Hey Yum", "am_michael"),
        ("Yum", "af_sarah"),
        ("OK Yum", "bf_alice"),
    ]

    test_negatives = [
        ("Hey Jarvis", "af_bella"),
        ("Hey Jarvis", "am_adam"),
        ("Alexa", "af_bella"),
        ("Hey Siri", "af_sarah"),
        ("bubble gum", "af_bella"),
        ("some food", "am_michael"),
        ("turn up volume", "af_bella"),
        ("hello friend", "bf_alice"),
        ("how are you doing", "am_adam"),
    ]

    print("\nTesting Positive Triggers (Target: score >= 0.35):")
    for phrase, voice in test_positives:
        s16 = synthesize_clip(kokoro, phrase, voice, 1.0)
        audio = np.concatenate([np.zeros(16000, dtype=np.float32), s16, np.zeros(16000, dtype=np.float32)])
        pcm = (audio * 32767).astype(np.int16)
        model.reset()
        max_score = 0.0
        for i in range(0, len(pcm) - 1280, 1280):
            scores = model.predict(pcm[i : i + 1280])
            s = scores.get(score_key, 0.0)
            if s > max_score:
                max_score = s
        passed = "PASS" if max_score >= 0.35 else "FAIL"
        print(f"  [{passed}] '{phrase}' ({voice}): max_score={max_score:.4f}")

    print("\nTesting Negative Rejections (Target: score < 0.25):")
    for phrase, voice in test_negatives:
        s16 = synthesize_clip(kokoro, phrase, voice, 1.0)
        audio = np.concatenate([np.zeros(16000, dtype=np.float32), s16, np.zeros(16000, dtype=np.float32)])
        pcm = (audio * 32767).astype(np.int16)
        model.reset()
        max_score = 0.0
        for i in range(0, len(pcm) - 1280, 1280):
            scores = model.predict(pcm[i : i + 1280])
            s = scores.get(score_key, 0.0)
            if s > max_score:
                max_score = s
        passed = "PASS" if max_score < 0.25 else "FAIL"
        print(f"  [{passed}] '{phrase}' ({voice}): max_score={max_score:.4f}")


if __name__ == "__main__":
    t0 = time.time()
    X, y = generate_dataset()
    train_and_export(X, y)
    verify_trained_model()
    print(f"\nAll steps finished in {time.time() - t0:.1f}s")
