---
name: motion-graphics-3d
description: Studio-grade rules for WiseAI Studio's pure-code 3D Studio Motion video engine — silky 30fps spring easing, softbox linear-gradient 3D shading, specular rim lighting, zero 1-frame snapping, and low-CPU/RAM rendering discipline.
---

# 3D Motion Graphics Standards (WiseAI Studio)

Apply these standards whenever editing `backend/app/video3d_template.py`, `backend/app/video3d.py`, or any programmatic 3D video scene.

## 1. Motion Fluidity (Zero Snapping)
- **Baseline frame rate**: default to `30 fps` (`24 fps` remains selectable for fast drafts).
- **Capture & encode quality**: MJPEG pipe `quality=92`, H.264 `crf=19` (`yuv420p`, `+faststart`), **`48 kHz` stereo AAC** (`aresample=48000`, `-ar 48000`, `-ac 2`, `192k`) for universal mobile/social playback.
- **Topic-matched animated SVGs (`sc.svg`)**: prefer bespoke sanitized `<svg viewBox="0 0 600 400">` illustrations depicting the exact spoken object using `data-anim="float|bob|steam|pour|pulse|spin|tilt|sway|pop|slide-up|grow-y|draw"` (`shape-rendering: geometricPrecision`); keep each SVG compact (`<= 1,800 chars`) and fall back to the softbox 3D Canvas when `svg` is omitted.
- **TTS caching & concurrency**: SHA-256 disk-cache per-scene clips (`clip_<hash>.mp3`) so unchanged lines cost `$0` / `0s`; run API TTS (`ckey:`, `vieneu:`, `elevenlabs:`) with `Semaphore(3)` and 1 transient retry while keeping `edge-tts` sequential to avoid 1006 throttling.
- **Continuous state transitions**: never toggle colors, elevation, rings, or opacity with discrete booleans like `lit = i === activeStep`. Always use `smoothActive(lt, idx, count, stepDur, allAfter)` (`0..1`) and interpolate position with `lerp` and color with `lerpHex`.
- **Natural physics curves**:
  - Entrances: `easeOutQuint` (smooth deceleration) or `easeSpring` (gentle damped overshoot without harsh bounce).
  - Glides / arcs: `easeInOut` combined with parabolic arcs and soft trailing particles.
  - Scene transitions: `idx === 0` stays crisp immediately at `t = 0.00s` (scroll-stopping hook); `idx > 0` fades and settles smoothly (`easeOutQuint`, `0.28s`).
- **Character animation**: use `easeSpring` hop-ins, layered sinusoidal body/head sway, and natural speech-envelope mouth motion instead of high-frequency jitter (`sin(t * 13)`).

## 2. Studio Softbox 3D Shading (Blender / Spline Clay & Glass)
- **Directional softbox gradients**: fill every projected 3D polygon with a screen-space `createLinearGradient` aligned along the face bbox (`intensity * 1.12 → intensity * 0.86`) rather than flat solid colors.
- **Crisp rim highlights, soft seams**:
  - Top faces (`isTop`): subtle white specular rim `rgba(255,255,255,0.48)`.
  - Glass plates: bright translucent edge `rgba(255,255,255,0.75)`.
  - Side seams: ultra-soft `rgba(15,23,42,0.055)` — avoid harsh dark CAD outlines.
- **Smooth geometry**: use `segs >= 20` on curved cylinders and multi-layered radial ambient + contact shadows beneath floating objects.
- **Strict right-handed depth sorting**: `persp = fov / max(2.0, fov - cp[2])` and Painter's algorithm `items.sort((a, b) => a.z - b.z)`.

## 3. Low-CPU / Low-RAM Discipline
- Stop `requestAnimationFrame` when paused or `document.hidden` (`0%` idle CPU).
- Cache DOM HTML writes (`setHtmlCached`) and avoid per-frame `getBoundingClientRect()` (remeasure only on init, scene change, footer change, or `resize`).
- Pre-create floating sparkle elements once and mutate only `style.transform`.
- Cap backing-store pixel ratio at `dpr <= 1.5`, Chromium V8 heap at `--js-flags=--max-old-space-size=256`, and default FFmpeg encoding to `2` threads (`STUDIO_FFMPEG_THREADS` override allowed).
