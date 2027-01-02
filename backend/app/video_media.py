"""FFmpeg helpers for API-generated video clips: dimensions, thumbnails, frame extraction, and stitching."""

from __future__ import annotations

import logging
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Literal

log = logging.getLogger("studio.video_media")

VIDEO_ASPECT_DIMENSIONS: dict[str, tuple[int, int]] = {
    "9:16": (720, 1280),
    "3:4": (720, 960),
    "4:5": (768, 960),
    "1:1": (960, 960),
    "4:3": (960, 720),
    "16:9": (1280, 720),
}


def video_dimensions(ratio: str) -> tuple[int, int]:
    """Return even pixel dimensions matching a supported video aspect ratio."""
    return VIDEO_ASPECT_DIMENSIONS.get(ratio, VIDEO_ASPECT_DIMENSIONS["16:9"])


def is_ffmpeg_available() -> bool:
    """True when both ffmpeg and ffprobe executables are available on PATH."""
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


def extract_thumbnail(video_path: Path, thumb_path: Path) -> bool:
    """Extract the first frame of a video as a JPEG thumbnail."""
    if not is_ffmpeg_available() or not video_path.is_file():
        return False
    thumb_path.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["ffmpeg", "-y", "-i", str(video_path), "-frames:v", "1", "-q:v", "3", str(thumb_path)],
        capture_output=True,
        check=False,
        timeout=30,
    )
    return proc.returncode == 0 and thumb_path.is_file() and thumb_path.stat().st_size > 0


def extract_frame(video_path: Path, out_png: Path, *, position: Literal["first", "last"] = "last") -> bool:
    """Extract the first or last frame of an MP4 as PNG for Flow's Extend / Save Frame workflow."""
    if not is_ffmpeg_available() or not video_path.is_file():
        return False
    out_png.parent.mkdir(parents=True, exist_ok=True)
    if position == "first":
        proc = subprocess.run(
            ["ffmpeg", "-y", "-i", str(video_path), "-frames:v", "1", str(out_png)],
            capture_output=True,
            check=False,
            timeout=30,
        )
        return proc.returncode == 0 and out_png.is_file() and out_png.stat().st_size > 0

    proc = subprocess.run(
        ["ffmpeg", "-y", "-sseof", "-0.15", "-i", str(video_path), "-update", "1", "-frames:v", "1", str(out_png)],
        capture_output=True,
        check=False,
        timeout=30,
    )
    if proc.returncode == 0 and out_png.is_file() and out_png.stat().st_size > 0:
        return True
    # Fallback for ultra-short clips where -sseof -0.15 misses a frame.
    fallback = subprocess.run(
        ["ffmpeg", "-y", "-i", str(video_path), "-frames:v", "1", str(out_png)],
        capture_output=True,
        check=False,
        timeout=30,
    )
    return fallback.returncode == 0 and out_png.is_file() and out_png.stat().st_size > 0


def has_audio_stream(video_path: Path) -> bool:
    """Return True when the video container includes at least one audio stream."""
    if not shutil.which("ffprobe") or not video_path.is_file():
        return False
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "a:0",
            "-show_entries",
            "stream=codec_type",
            "-of",
            "csv=p=0",
            str(video_path),
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    return proc.returncode == 0 and "audio" in proc.stdout


def stitch_clips(clip_paths: list[Path], output_path: Path, *, ratio: str = "16:9", fps: int = 30) -> Path:
    """Normalize and concatenate multiple MP4 clips into one seamless H.264/AAC +faststart MP4."""
    if not is_ffmpeg_available():
        raise RuntimeError("FFmpeg and ffprobe are required to export a stitched sequence.")
    valid_clips = [p for p in clip_paths if p.is_file()]
    if not valid_clips:
        raise ValueError("No valid video clips found to stitch.")

    w, h = video_dimensions(ratio)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="wiseai-stitch-") as tmp:
        tmp_dir = Path(tmp)
        normalized: list[Path] = []
        vf = (
            f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
            f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black,"
            f"setsar=1,fps={int(fps)},format=yuv420p"
        )
        for idx, clip in enumerate(valid_clips):
            out_seg = tmp_dir / f"seg_{idx:03d}.mp4"
            if has_audio_stream(clip):
                cmd = [
                    "ffmpeg",
                    "-y",
                    "-i",
                    str(clip),
                    "-vf",
                    vf,
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-crf",
                    "20",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "160k",
                    "-ar",
                    "48000",
                    "-ac",
                    "2",
                    str(out_seg),
                ]
            else:
                cmd = [
                    "ffmpeg",
                    "-y",
                    "-i",
                    str(clip),
                    "-f",
                    "lavfi",
                    "-i",
                    "anullsrc=channel_layout=stereo:sample_rate=48000",
                    "-vf",
                    vf,
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-crf",
                    "20",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "160k",
                    "-shortest",
                    str(out_seg),
                ]
            proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=240)
            if proc.returncode != 0 or not out_seg.is_file():
                err_tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-1:] or ["ffmpeg failed"]
                raise RuntimeError(f"Could not normalize clip {idx + 1}: {err_tail[0]}")
            normalized.append(out_seg)

        concat_file = tmp_dir / "concat.txt"
        concat_lines = [f"file '{str(seg).replace(chr(39), chr(39) + chr(92) + chr(39) + chr(39))}'" for seg in normalized]
        concat_file.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")

        tmp_out = output_path.with_suffix(".stitch.tmp.mp4")
        proc = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_file),
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                str(tmp_out),
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=240,
        )
        if proc.returncode != 0 or not tmp_out.is_file():
            tmp_out.unlink(missing_ok=True)
            err_tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-1:] or ["concat failed"]
            raise RuntimeError(f"Could not stitch sequence: {err_tail[0]}")
        tmp_out.replace(output_path)
    return output_path
