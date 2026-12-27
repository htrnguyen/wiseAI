"""On-demand local KorvaTTS (zero idle RAM/CPU) and BGM/SFX audio mastering via FFmpeg."""

from __future__ import annotations

import asyncio
import hashlib
import importlib.util
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import weakref
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from . import config

log = logging.getLogger("studio.tts")

DEFAULT_VOICE = "korva:hoang_nam"
KORVA_VOICE_OPTIONS: list[dict[str, str]] = [
    {"id": "korva:hoang_nam", "label": "Hoàng Nam · MC Nam trầm ấm", "lang": "vi"},
    {"id": "korva:quang_huy", "label": "Quang Huy · Nam tin tức rõ nét", "lang": "vi"},
    {"id": "korva:gia_bao", "label": "Gia Bảo · Nam trẻ năng động", "lang": "vi"},
    {"id": "korva:huu_dat", "label": "Hữu Đạt · Nam kể chuyện", "lang": "vi"},
    {"id": "korva:thanh_phong", "label": "Thanh Phong · Nam hiện đại", "lang": "vi"},
    {"id": "korva:khanh_vy", "label": "Khánh Vy · MC Nữ tự nhiên", "lang": "vi"},
    {"id": "korva:ngoc_huyen", "label": "Ngọc Huyền · Nữ review ấm áp", "lang": "vi"},
    {"id": "korva:bao_kim", "label": "Bảo Kim · Nữ truyền cảm", "lang": "vi"},
    {"id": "korva:phuong_linh", "label": "Phương Linh · Nữ trẻ trung", "lang": "vi"},
    {"id": "korva:quynh_nhu", "label": "Quỳnh Như · Nữ nhẹ nhàng", "lang": "vi"},
]
KORVA_VOICE_IDS: set[str] = {v["id"].removeprefix("korva:") for v in KORVA_VOICE_OPTIONS}
_NONE_VOICE_OPTION: dict[str, str] = {"id": "none", "label": "No voiceover", "lang": ""}

VOICE_OPTIONS: list[dict[str, str]] = [*KORVA_VOICE_OPTIONS, _NONE_VOICE_OPTION]
VALID_VOICES: set[str] = {v["id"] for v in VOICE_OPTIONS}

BGM_OPTIONS: list[dict[str, str]] = [
    {"id": "upbeat", "label": "Upbeat Pop"},
    {"id": "ambient", "label": "Warm Studio"},
    {"id": "custom", "label": "Uploaded MP3"},
    {"id": "none", "label": "No music"},
]
VALID_BGM: set[str] = {b["id"] for b in BGM_OPTIONS}
ALLOWED_AUDIO_EXTENSIONS: set[str] = {".mp3", ".wav", ".m4a", ".aac", ".ogg"}

_PREVIEW_DEFAULT_TEXT = "Bạn có biết... chỉ một thay đổi nhỏ mỗi ngày, sau một năm sẽ tạo ra khác biệt gấp ba mươi bảy lần?"
_KORVA_LOCKS: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock] = weakref.WeakKeyDictionary()
_VOCAL_MASTER_CHAIN = (
    "aresample=44100,aformat=channel_layouts=stereo,"
    "highpass=f=75,"
    "equalizer=f=145:t=q:w=1.1:g=3.2,"
    "equalizer=f=420:t=q:w=1.4:g=-1.5,"
    "equalizer=f=3200:t=q:w=1.4:g=2.0,"
    "equalizer=f=6800:t=q:w=1.8:g=-1.2,"
    "acompressor=threshold=-16dB:ratio=3.0:attack=8:release=110,volume=1.22"
)


def is_local_tts_available() -> bool:
    return importlib.util.find_spec("korvatts") is not None


def is_tts_available() -> bool:
    return is_local_tts_available()


def is_valid_voice(voice: str) -> bool:
    return (voice or "").strip() in VALID_VOICES


def normalize_voice(voice: str | None) -> str:
    """Normalize any removed legacy API/cloud voice ID cleanly to the default local KorvaTTS voice."""
    clean = (voice or "").strip()
    if clean in VALID_VOICES:
        return clean
    return DEFAULT_VOICE


def list_voice_options() -> list[dict[str, str]]:
    return list(VOICE_OPTIONS)


def _get_korva_lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    lock = _KORVA_LOCKS.get(loop)
    if lock is None:
        lock = asyncio.Lock()
        _KORVA_LOCKS[loop] = lock
    return lock


def _korva_speed(rate: str) -> float:
    raw = (rate or "").strip().rstrip("%")
    try:
        pct = float(raw)
    except ValueError:
        return 1.05
    return round(max(0.7, min(1.5, 1.05 * (1.0 + pct / 100.0))), 2)


def _korva_steps() -> int:
    raw = (os.environ.get("STUDIO_LOCAL_TTS_STEPS") or "").strip()
    if not raw:
        return 12
    try:
        return max(4, min(32, int(raw)))
    except ValueError:
        return 12


def _korva_threads() -> int:
    raw = (os.environ.get("STUDIO_LOCAL_TTS_THREADS") or "").strip()
    if raw:
        try:
            return max(1, min(8, int(raw)))
        except ValueError:
            pass
    return min(max((os.cpu_count() or 4) // 2, 1), 4)


def _korva_hf_home() -> Path:
    raw = (os.environ.get("HF_HOME") or "").strip()
    if raw:
        return Path(raw).expanduser()
    return config.RUNTIME_DIR / "models" / "huggingface"


def _has_cached_korva_model(hf_home: Path) -> bool:
    from .korva_worker import find_cached_assets_dir

    return find_cached_assets_dir(hf_home) is not None


def probe_audio_duration(path: Path) -> float:
    if not path.is_file() or not shutil.which("ffprobe"):
        return 0.0
    try:
        out = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=nw=1:nk=1",
                str(path),
            ],
            timeout=20,
        )
        return max(0.0, float(out.decode("utf-8", errors="replace").strip() or 0.0))
    except Exception:
        return 0.0


def trim_voice_silence(path: Path) -> float:
    """Strip leading/trailing and long mid-sentence dead air via FFmpeg."""
    orig_dur = probe_audio_duration(path)
    if not path.is_file() or not shutil.which("ffmpeg") or orig_dur <= 0.35:
        return orig_dur
    tmp = path.with_suffix(".trim.mp3")
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-y",
        "-i",
        str(path),
        "-af",
        "silenceremove=start_periods=1:start_threshold=-44dB:stop_periods=-1:stop_duration=0.22:stop_threshold=-44dB",
        "-c:a",
        "libmp3lame",
        "-q:a",
        "3",
        str(tmp),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=45)
        if proc.returncode == 0:
            new_dur = probe_audio_duration(tmp)
            if new_dur > 0.25:
                tmp.replace(path)
                return new_dur
        tmp.unlink(missing_ok=True)
    except Exception:
        tmp.unlink(missing_ok=True)
    return orig_dur


def _wav_to_trimmed_mp3(wav_path: Path, mp3_path: Path) -> float:
    """Convert WAV to trimmed MP3, falling back to untrimmed encode if clip is very short."""
    try:
        trim_cmd = [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-i",
            str(wav_path),
            "-af",
            "silenceremove=start_periods=1:start_threshold=-44dB:stop_periods=-1:stop_duration=0.22:stop_threshold=-44dB",
            "-c:a",
            "libmp3lame",
            "-q:a",
            "2",
            str(mp3_path),
        ]
        proc = subprocess.run(trim_cmd, capture_output=True, text=True, check=False, timeout=45)
        dur = probe_audio_duration(mp3_path) if proc.returncode == 0 else 0.0
        if dur >= 0.25:
            return dur
        raw_cmd = [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-i",
            str(wav_path),
            "-c:a",
            "libmp3lame",
            "-q:a",
            "2",
            str(mp3_path),
        ]
        proc2 = subprocess.run(raw_cmd, capture_output=True, text=True, check=False, timeout=45)
        if proc2.returncode != 0:
            raise RuntimeError(f"FFmpeg WAV-to-MP3 conversion failed: {proc2.stderr[:240]}")
        return probe_audio_duration(mp3_path)
    finally:
        wav_path.unlink(missing_ok=True)


async def _run_korva_batch(
    voice_id: str,
    rate: str,
    items: list[tuple[int, str, Path]],
    on_item_done: Callable[[int], Awaitable[None]] | None = None,
) -> dict[int, float]:
    """Run one ephemeral korva_worker subprocess for all missing clips so weights unload on exit."""
    if not items:
        return {}
    if not is_local_tts_available():
        raise RuntimeError("Local KorvaTTS (korvatts) is not installed in this runtime.")
    if voice_id not in KORVA_VOICE_IDS:
        raise RuntimeError(f"Unknown local KorvaTTS voice: {voice_id}")
    if not shutil.which("ffmpeg"):
        raise RuntimeError("FFmpeg is required to encode local KorvaTTS audio.")

    hf_home = _korva_hf_home()
    cached = _has_cached_korva_model(hf_home)
    timeout_s = float(max(90, 35 * len(items)) if cached else max(300, 35 * len(items)))

    item_map: dict[int, tuple[Path, Path]] = {}
    payload_items: list[dict[str, Any]] = []
    for idx, text, mp3_path in items:
        mp3_path.parent.mkdir(parents=True, exist_ok=True)
        wav_path = mp3_path.with_suffix(".wav")
        item_map[idx] = (wav_path, mp3_path)
        payload_items.append({"index": idx, "text": text, "outWav": str(wav_path)})

    payload = {
        "voice": voice_id,
        "speed": _korva_speed(rate),
        "steps": _korva_steps(),
        "threads": _korva_threads(),
        "seed": 42,
        "hfHome": str(hf_home),
        "items": payload_items,
    }
    env = dict(os.environ)
    env["ORT_LOG_SEVERITY_LEVEL"] = "3"
    env["HF_HOME"] = str(hf_home)
    env.setdefault("XDG_CACHE_HOME", str(hf_home.parent / "xdg"))
    env.setdefault("HOME", str(hf_home.parent))
    backend_root = str(Path(__file__).resolve().parents[1])
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{backend_root}{os.pathsep}{existing_pp}" if existing_pp else backend_root

    durations: dict[int, float] = {}
    lock = _get_korva_lock()
    async with lock:
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "app.korva_worker",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=env,
        )
        try:
            stdin = proc.stdin
            stdout = proc.stdout
            stderr = proc.stderr
            if stdin is None or stdout is None or stderr is None:
                raise RuntimeError("Local KorvaTTS subprocess pipes failed to open.")
            stdin.write(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
            await stdin.drain()
            stdin.close()

            async def _drain() -> bytes:
                stderr_task = asyncio.create_task(stderr.read())
                while True:
                    line = await stdout.readline()
                    if not line:
                        break
                    text_line = line.decode("utf-8", errors="replace").strip()
                    if not text_line:
                        continue
                    try:
                        evt = json.loads(text_line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(evt, dict) and evt.get("ok") and isinstance(evt.get("index"), int):
                        idx = evt["index"]
                        paths = item_map.get(idx)
                        if paths is not None:
                            wav_path, mp3_path = paths
                            durations[idx] = await asyncio.to_thread(_wav_to_trimmed_mp3, wav_path, mp3_path)
                            if on_item_done is not None:
                                await on_item_done(idx)
                return await stderr_task

            stderr_bytes = await asyncio.wait_for(_drain(), timeout=timeout_s)
            rc = await asyncio.wait_for(proc.wait(), timeout=15.0)
            if rc != 0:
                detail = stderr_bytes.decode("utf-8", errors="replace").strip()[-320:]
                raise RuntimeError(f"Local KorvaTTS failed (exit {rc}): {detail or 'unknown error'}")
        except TimeoutError as exc:
            proc.kill()
            await proc.wait()
            raise RuntimeError("Local KorvaTTS timed out while synthesizing audio.") from exc
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
            for wav_path, _mp3_path in item_map.values():
                wav_path.unlink(missing_ok=True)

    missing = [idx for idx, _text, _mp3 in items if idx not in durations]
    if missing:
        raise RuntimeError(f"Local KorvaTTS did not return audio for scene index(es): {missing}")
    return durations


async def synthesize_preview(voice: str, rate: str = "+0%", text: str | None = None) -> bytes:
    """Synthesize a short MP3 sample so users can audition local KorvaTTS voices in Video Studio."""
    resolved = normalize_voice(voice)
    if resolved == "none":
        raise RuntimeError("Chọn một giọng đọc hợp lệ để nghe thử.")
    safe_rate = rate.strip() if rate and rate.strip() else "+0%"
    if not safe_rate.startswith(("+", "-")):
        safe_rate = f"+{safe_rate}"
    sample = (text or "").strip()[:260] or _PREVIEW_DEFAULT_TEXT
    with tempfile.TemporaryDirectory() as tmp:
        out_path = Path(tmp) / "preview.mp3"
        await _run_korva_batch(resolved.removeprefix("korva:"), safe_rate, [(0, sample, out_path)])
        if not out_path.is_file() or out_path.stat().st_size == 0:
            raise RuntimeError("Không tạo được file nghe thử giọng đọc.")
        return out_path.read_bytes()


def _concat_with_padding(clips: list[tuple[Path, float]], out_path: Path) -> Path:
    """Pad each scene clip to its exact target duration and concatenate cleanly into one MP3."""
    if not clips:
        raise ValueError("No voiceover clips to concatenate.")
    cmd: list[str] = ["ffmpeg", "-v", "error", "-y"]
    filter_parts: list[str] = []
    labels: list[str] = []
    for idx, (clip_path, target_dur) in enumerate(clips):
        dur = max(0.5, round(target_dur, 3))
        if clip_path.is_file() and probe_audio_duration(clip_path) > 0.05:
            cmd.extend(["-i", str(clip_path)])
            filter_parts.append(
                f"[{idx}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo,apad=whole_dur={dur},atrim=0:{dur}[a{idx}]"
            )
        else:
            cmd.extend(["-f", "lavfi", "-t", str(dur), "-i", "anullsrc=r=44100:cl=stereo"])
            filter_parts.append(f"[{idx}:a]aformat=sample_fmts=fltp:channel_layouts=stereo[a{idx}]")
        labels.append(f"[a{idx}]")
    filter_parts.append(f"{''.join(labels)}concat=n={len(labels)}:v=0:a=1[out]")
    cmd.extend(["-filter_complex", ";".join(filter_parts), "-map", "[out]", "-c:a", "libmp3lame", "-q:a", "3", str(out_path)])
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=90)
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg voiceover concat failed: {proc.stderr[:300]}")
    return out_path


async def synthesize_storyboard_voiceover(
    scenes: list[dict[str, Any]],
    *,
    voice: str,
    rate: str,
    work_dir: Path,
    beat_pause: float = 0.15,
    min_scene_duration: float = 1.5,
    on_progress: Callable[[float], None] | None = None,
) -> dict[str, Any]:
    """Synthesize per-scene local KorvaTTS clips with SHA-256 disk caching and one ephemeral batch worker."""
    resolved_voice = normalize_voice(voice)
    if resolved_voice == "none":
        raise ValueError("Voiceover is disabled.")
    if not is_local_tts_available():
        raise RuntimeError("Local KorvaTTS (korvatts) is not installed in this runtime.")
    if not scenes:
        raise ValueError("Storyboard has no scenes for voiceover.")

    tts_dir = work_dir / "tts"
    tts_dir.mkdir(parents=True, exist_ok=True)
    texts = [str(scene.get("voiceover") or scene.get("caption") or scene.get("title") or "").strip() for scene in scenes]
    total = len(texts)
    done_count = 0

    def _mark_done() -> None:
        nonlocal done_count
        done_count += 1
        if on_progress is not None:
            on_progress(done_count / max(1, total))

    cached_results: dict[int, tuple[Path, float]] = {}
    missing_items: list[tuple[int, str, Path]] = []
    for idx, text in enumerate(texts):
        if not text:
            cached_results[idx] = (tts_dir / f"scene_{idx + 1}.mp3", min_scene_duration)
            _mark_done()
            continue
        cache_key = hashlib.sha256(f"{resolved_voice}|{rate}|{text}".encode()).hexdigest()[:20]
        clip = tts_dir / f"clip_{cache_key}.mp3"
        if clip.is_file():
            cached_dur = await asyncio.to_thread(probe_audio_duration, clip)
            if cached_dur > 0.1:
                cached_results[idx] = (clip, max(min_scene_duration, round(cached_dur + beat_pause, 2)))
                _mark_done()
                continue
        missing_items.append((idx, text, clip))

    if missing_items:

        async def _on_item_done(_idx: int) -> None:
            _mark_done()

        durs = await _run_korva_batch(resolved_voice.removeprefix("korva:"), rate, missing_items, on_item_done=_on_item_done)
        for idx, _text, clip in missing_items:
            cached_results[idx] = (clip, max(min_scene_duration, round(durs[idx] + beat_pause, 2)))

    synced_scenes: list[dict[str, Any]] = []
    clips: list[tuple[Path, float]] = []
    cursor = 0.0
    for idx, scene in enumerate(scenes):
        clip_path, target_dur = cached_results[idx]
        start = round(cursor, 2)
        end = round(cursor + target_dur, 2)
        synced_scenes.append({**scene, "start": start, "end": end, "words": []})
        clips.append((clip_path, end - start))
        cursor = end

    voiceover_mp3 = work_dir / "voiceover.mp3"
    await asyncio.to_thread(_concat_with_padding, clips, voiceover_mp3)
    return {"audioPath": voiceover_mp3, "duration": round(cursor, 2), "scenes": synced_scenes}


def generate_builtin_bgm(mood: str, duration: float, out_path: Path) -> Path | None:
    """Synthesize a clean, copyright-free stereo backing track via FFmpeg aevalsrc."""
    if mood not in ("upbeat", "ambient") or not shutil.which("ffmpeg"):
        return None
    dur = max(2.0, round(float(duration), 2))
    fade_out = max(0.2, round(dur - 0.9, 2))
    if mood == "upbeat":
        expr = (
            "0.22*sin(2*PI*(50+70*exp(-24*mod(t,0.5)))*mod(t,0.5))*exp(-8*mod(t,0.5))"
            "+0.025*sin(2*PI*3200*t)*exp(-48*mod(t+0.25,0.5))"
            "+0.11*(0.74+0.26*sin(2*PI*2.0*t))"
            "*(0.42*sin(2*PI*(if(lt(mod(t,8),2),261.63,if(lt(mod(t,8),4),293.66,if(lt(mod(t,8),6),246.94,329.63))))*t)"
            "+0.28*sin(2*PI*(if(lt(mod(t,8),2),329.63,if(lt(mod(t,8),4),392.00,if(lt(mod(t,8),6),329.63,392.00))))*t)"
            "+0.18*sin(2*PI*(if(lt(mod(t,8),2),392.00,if(lt(mod(t,8),4),440.00,if(lt(mod(t,8),6),392.00,493.88))))*t))"
        )
        af = f"lowpass=f=2600,aecho=0.8:0.65:150:0.18,afade=t=in:st=0:d=0.35,afade=t=out:st={fade_out}:d=0.8"
    else:
        expr = (
            "0.22*(0.72+0.28*sin(2*PI*0.18*t))*(0.46*sin(2*PI*110*t)+0.30*sin(2*PI*164.81*t)+0.22*sin(2*PI*220*t)+0.12*sin(2*PI*261.63*t))"
        )
        af = f"lowpass=f=780,aecho=0.8:0.85:260:0.32,afade=t=in:st=0:d=0.9,afade=t=out:st={fade_out}:d=1.2"

    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-y",
        "-f",
        "lavfi",
        "-t",
        str(dur),
        "-i",
        f"aevalsrc='{expr}|{expr}':s=44100",
        "-af",
        af,
        "-c:a",
        "libmp3lame",
        "-q:a",
        "4",
        str(out_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=60)
    if proc.returncode != 0:
        log.warning("Built-in BGM generation failed: %s", proc.stderr[:240])
        return None
    return out_path if out_path.is_file() else None


def generate_sfx_track(scenes: list[dict[str, Any]], duration: float, out_path: Path) -> Path | None:
    """Synthesize synced stereo sound effects (impact, whoosh, pop, tick, chime, finale ding) via FFmpeg lavfi."""
    if not scenes or not shutil.which("ffmpeg"):
        return None
    dur = max(2.0, round(float(duration), 2))
    events: list[tuple[int, str]] = []
    last_idx = len(scenes) - 1
    for i, sc in enumerate(scenes):
        start = max(0.0, float(sc.get("start") or 0.0))
        end = min(dur, max(start + 0.3, float(sc.get("end") or dur)))
        layout = str(sc.get("layout") or "").strip().lower()
        if i == 0:
            if dur > 0.35:
                events.append((40, "impact"))
        elif start < dur - 0.1:
            events.append((int(start * 1000), "whoosh"))
        pop_t = start + 0.14
        if pop_t < dur - 0.08:
            events.append((int(pop_t * 1000), "pop"))
        if layout in ("compare", "chart"):
            chime_t = start + 0.28
            if chime_t < end - 0.22:
                events.append((int(chime_t * 1000), "chime"))
        raw_items = sc.get("items")
        items = raw_items if isinstance(raw_items, list) else []
        if layout in ("architecture", "steps", "example", "chart", "proof") or len(items) >= 2:
            for offset in (0.22, 0.46, 0.70):
                tick_t = start + offset
                if tick_t < end - 0.18:
                    events.append((int(tick_t * 1000), "tick"))
        if i == last_idx:
            ding_t = min(end - 0.25, start + 0.45)
            if ding_t > 0.1:
                events.append((int(ding_t * 1000), "ding"))

    if not events:
        return None

    events = events[:28]
    kind_specs: dict[str, tuple[str, float]] = {
        "impact": (
            "(0.34*sin(2*PI*(150-95*t/0.24)*t)*exp(-10*t)+0.16*sin(2*PI*987.77*t)*exp(-18*t))",
            0.24,
        ),
        "whoosh": (
            "0.22*sin(2*PI*(180+920*pow(t/0.18,1.5))*t)*sin(PI*t/0.18)",
            0.18,
        ),
        "pop": (
            "0.28*sin(2*PI*(520+360*t/0.09)*t)*exp(-24*t)",
            0.09,
        ),
        "tick": (
            "0.16*sin(2*PI*1240*t)*exp(-42*t)",
            0.055,
        ),
        "chime": (
            "(0.20*sin(2*PI*659.25*t)+0.16*sin(2*PI*880*t))*exp(-8.5*t)",
            0.26,
        ),
        "ding": (
            "(0.24*sin(2*PI*523.25*t)+0.20*sin(2*PI*659.25*t)+0.16*sin(2*PI*783.99*t))*exp(-5.2*t)",
            0.48,
        ),
    }

    inputs: list[str] = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-t", str(dur), "-i", "anullsrc=r=44100:cl=stereo"]
    filters: list[str] = []
    labels: list[str] = ["[0:a]"]
    for idx, (delay_ms, kind) in enumerate(events, start=1):
        expr, seg_dur = kind_specs[kind]
        inputs.extend(["-f", "lavfi", "-t", str(seg_dur), "-i", f"aevalsrc='{expr}|{expr}':s=44100"])
        filters.append(f"[{idx}:a]adelay={delay_ms}|{delay_ms},aformat=channel_layouts=stereo[s{idx}]")
        labels.append(f"[s{idx}]")

    filters.append(f"{''.join(labels)}amix=inputs={len(labels)}:duration=first:dropout_transition=0:normalize=0[aout]")
    cmd = [
        *inputs,
        "-filter_complex",
        ";".join(filters),
        "-map",
        "[aout]",
        "-c:a",
        "libmp3lame",
        "-q:a",
        "4",
        str(out_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=60)
    if proc.returncode != 0:
        log.warning("SFX track generation failed: %s", proc.stderr[:240])
        return None
    return out_path if out_path.is_file() else None


def mix_video_audio(
    video_mp4: Path,
    final_mp4: Path,
    *,
    voice_path: Path | None = None,
    bgm_path: Path | None = None,
    sfx_path: Path | None = None,
) -> None:
    """Mux voiceover, SFX, and auto-ducked BGM into MP4 with -16 LUFS loudness normalization."""
    has_voice = bool(voice_path and voice_path.is_file())
    has_bgm = bool(bgm_path and bgm_path.is_file())
    has_sfx = bool(sfx_path and sfx_path.is_file())
    if not has_voice and not has_bgm and not has_sfx:
        video_mp4.replace(final_mp4)
        return

    cmd: list[str] = ["ffmpeg", "-v", "error", "-y", "-i", str(video_mp4)]
    filters: list[str] = []
    mix_labels: list[str] = []
    next_idx = 1

    if has_voice and voice_path is not None:
        cmd.extend(["-i", str(voice_path)])
        filters.append(f"[{next_idx}:a]{_VOCAL_MASTER_CHAIN}[v]")
        mix_labels.append("[v]")
        next_idx += 1

    if has_sfx and sfx_path is not None:
        cmd.extend(["-i", str(sfx_path)])
        filters.append(f"[{next_idx}:a]aresample=44100,aformat=channel_layouts=stereo,volume=0.30[fx]")
        mix_labels.append("[fx]")
        next_idx += 1

    if has_bgm and bgm_path is not None:
        cmd.extend(["-stream_loop", "-1", "-i", str(bgm_path)])
        bgm_vol = "0.13" if has_voice else "0.42"
        filters.append(f"[{next_idx}:a]aresample=44100,aformat=channel_layouts=stereo,volume={bgm_vol}[b]")
        mix_labels.append("[b]")
        next_idx += 1

    if len(mix_labels) == 1:
        filters.append(f"{mix_labels[0]}loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000[aout]")
    else:
        filters.append(
            f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:dropout_transition=2:normalize=0,"
            "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000[aout]"
        )
    cmd.extend(["-filter_complex", ";".join(filters), "-map", "0:v:0", "-map", "[aout]"])

    cmd.extend(
        [
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-b:a",
            "192k",
            "-shortest",
            "-movflags",
            "+faststart",
            str(final_mp4),
        ]
    )
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=120)
    if proc.returncode != 0:
        log.warning("Audio mux failed (%s); keeping silent MP4", proc.stderr[:300])
        video_mp4.replace(final_mp4)
    else:
        video_mp4.unlink(missing_ok=True)
