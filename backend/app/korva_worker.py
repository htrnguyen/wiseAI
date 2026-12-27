"""Ephemeral batch subprocess worker for local KorvaTTS (Supertonic 3 ONNX).

Always executed as a short-lived child process (`python -m app.korva_worker`) so the
ONNX Runtime session and ~550 MB of model weights are never loaded inside uvicorn
and are reclaimed immediately by the OS when synthesis finishes.
"""

from __future__ import annotations

import array
import json
import math
import os
import sys
import wave
from pathlib import Path
from typing import Any

ONNX_REQUIRED_FILES = (
    "duration_predictor.onnx",
    "text_encoder.onnx",
    "vector_estimator.onnx",
    "vocoder.onnx",
    "tts.json",
    "unicode_indexer.json",
)
DEFAULT_SEED = 42


def _is_valid_assets_dir(path: Path) -> bool:
    onnx_dir = path / "onnx"
    return onnx_dir.is_dir() and all((onnx_dir / name).is_file() for name in ONNX_REQUIRED_FILES)


def find_cached_assets_dir(hf_home: Path) -> Path | None:
    """Return a valid offline KorvaTTS assets directory if already present on disk."""
    explicit = (os.environ.get("KORVATTS_ASSETS_DIR") or "").strip()
    if explicit:
        explicit_path = Path(explicit).expanduser()
        if _is_valid_assets_dir(explicit_path):
            return explicit_path.resolve()

    snapshots_dir = hf_home / "hub" / "models--dogenthq--KorvaTTS" / "snapshots"
    if not snapshots_dir.is_dir():
        return None
    candidates = [p for p in snapshots_dir.iterdir() if p.is_dir()]
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    for cand in candidates:
        if _is_valid_assets_dir(cand):
            return cand.resolve()
    return None


def encode_pcm16(chunk: Any) -> bytes:
    """Convert float audio samples in [-1, 1] to clamped little-endian 16-bit PCM bytes."""
    try:
        import numpy as np
    except ImportError:
        np = None
    if np is not None:
        arr = np.asarray(chunk, dtype=np.float32).reshape(-1)
        if arr.size == 0:
            return b""
        arr = np.nan_to_num(arr, nan=0.0, posinf=1.0, neginf=-1.0)
        np.clip(arr, -1.0, 1.0, out=arr)
        return bytes(np.rint(arr * 32767.0).astype("<i2").tobytes())

    pcm = array.array("h")
    for raw in chunk:
        sample = float(raw)
        if not math.isfinite(sample):
            sample = 0.0
        pcm.append(round(max(-1.0, min(1.0, sample)) * 32767.0))
    if sys.byteorder != "little":
        pcm.byteswap()
    return pcm.tobytes()


def _write_wav(path: Path, pcm: bytes, sample_rate: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(pcm)


def _validate_payload(payload: Any) -> tuple[str, float, int, int, int, Path, list[dict[str, Any]]]:
    if not isinstance(payload, dict):
        raise ValueError("Worker payload must be a JSON object.")

    voice = str(payload.get("voice") or "").strip()
    if not voice or "/" in voice or "\\" in voice or ".." in voice:
        raise ValueError(f"Invalid KorvaTTS voice id: {voice!r}")

    raw_speed = payload.get("speed", 1.05)
    if isinstance(raw_speed, bool) or not isinstance(raw_speed, (int, float)) or not math.isfinite(float(raw_speed)):
        raise ValueError("speed must be a finite number.")
    speed = max(0.5, min(2.0, float(raw_speed)))

    raw_steps = payload.get("steps", 12)
    if isinstance(raw_steps, bool) or not isinstance(raw_steps, int):
        raise ValueError("steps must be an integer.")
    steps = max(4, min(32, raw_steps))

    raw_threads = payload.get("threads", 4)
    if isinstance(raw_threads, bool) or not isinstance(raw_threads, int):
        raise ValueError("threads must be an integer.")
    threads = max(1, min(8, raw_threads))

    raw_seed = payload.get("seed", DEFAULT_SEED)
    seed = int(raw_seed) if isinstance(raw_seed, int) and not isinstance(raw_seed, bool) else DEFAULT_SEED

    raw_hf_home = str(payload.get("hfHome") or "").strip()
    if raw_hf_home:
        hf_home = Path(raw_hf_home).expanduser()
    elif os.environ.get("HF_HOME"):
        hf_home = Path(os.environ["HF_HOME"]).expanduser()
    else:
        from . import config

        hf_home = config.RUNTIME_DIR / "models" / "huggingface"

    raw_items = payload.get("items")
    if not isinstance(raw_items, list) or not raw_items:
        raise ValueError("items must be a non-empty list.")
    items: list[dict[str, Any]] = []
    for entry in raw_items:
        if not isinstance(entry, dict):
            raise ValueError("Each item must be a JSON object.")
        idx = entry.get("index")
        text = str(entry.get("text") or "").strip()
        out_wav = str(entry.get("outWav") or "").strip()
        if isinstance(idx, bool) or not isinstance(idx, int) or not text or not out_wav:
            raise ValueError("Each item requires integer index, non-empty text, and outWav.")
        items.append({"index": idx, "text": text, "outWav": out_wav})

    return voice, speed, steps, threads, seed, hf_home, items


def main() -> int:
    try:
        raw = sys.stdin.read()
        if not raw.strip():
            raise ValueError("Empty stdin payload.")
        voice, speed, steps, threads, seed, hf_home, items = _validate_payload(json.loads(raw))

        # Configure cache & quiet ONNX Runtime logging BEFORE importing korvatts/onnxruntime.
        os.environ.setdefault("ORT_LOG_SEVERITY_LEVEL", "3")
        hf_home.mkdir(parents=True, exist_ok=True)
        os.environ["HF_HOME"] = str(hf_home)
        os.environ.setdefault("XDG_CACHE_HOME", str(hf_home.parent / "xdg"))
        os.environ.setdefault("HOME", str(hf_home.parent))

        from korvatts import TTS

        cached_dir = find_cached_assets_dir(hf_home)
        if cached_dir is not None:
            tts_engine = TTS(assets_dir=cached_dir, auto_download=False, num_threads=threads)
        else:
            tts_engine = TTS(auto_download=True, num_threads=threads)

        style = tts_engine.get_voice(voice)
        sample_rate = int(tts_engine.sample_rate)

        for item in items:
            wav, dur = tts_engine.synthesize(
                item["text"],
                voice=style,
                lang="vi",
                total_steps=steps,
                speed=speed,
                seed=seed,
            )
            pcm = encode_pcm16(wav)
            if not pcm:
                raise RuntimeError(f"KorvaTTS produced empty audio for item {item['index']}.")
            _write_wav(Path(item["outWav"]), pcm, sample_rate)
            print(
                json.dumps({"index": item["index"], "ok": True, "duration": round(float(dur), 3)}),
                flush=True,
            )
        return 0
    except Exception as exc:
        print(f"korva_worker error: {exc}", file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
