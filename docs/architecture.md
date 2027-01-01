# Architecture

WiseAI Studio is a single-container local web app that combines a React workflow studio, LiteLLM-powered image/vision/text generation, a pure-code **`3D Studio Motion`** video engine (no GPU, no Three.js bundle), and an **on-demand local KorvaTTS** worker that exits immediately after synthesis for zero idle RAM/CPU.

```mermaid
flowchart LR
    UI["React SPA (Vite build)<br/>Antigravity Light UI"] --> API["FastAPI Server<br/>127.0.0.1:8989"]
    API --> DB[("SQLite WAL<br/>./data/runtime/app/studio.db")]
    API --> FS["Outputs & Runtime<br/>./outputs · ./data/runtime"]
    API --> EXEC["DAG Executor<br/>promptPlan · generate · removeBackground · video3d"]
    EXEC --> PROV["LiteLLM Provider Client<br/>LLM & Image endpoints"]
    EXEC --> V3D["3D Studio Motion Engine<br/>Animated Topic SVGs · Softbox 3D Canvas · Stickman"]
    V3D --> TTS["Local TTS & Audio Mixer<br/>KorvaTTS (ephemeral) · SHA-256 cache · 48 kHz AAC"]
    V3D --> RENDER["Headless Chromium (--disable-gpu)<br/>+ FFmpeg (2 threads, CRF 19)"]
```

## Key Components

- **Web App (`frontend/`)**: React + TypeScript + React Flow (`@xyflow/react`), built with Vite into static assets served directly by FastAPI on `http://127.0.0.1:8989`.
- **API Server (`backend/app/api.py`)**: Typed REST routes for the 2-endpoint provider settings (**LLM · Image**), model discovery, uploads, folders, Create, Workflows, Video Studio, Runs, and Server-Sent Events (`/api/events`).
- **Provider Adapter (`backend/app/provider.py`)**:
  - Reads UI-saved SQLite provider settings first, falling back to `.env`.
  - Masks API keys (`apiKeyPreview`) on every response and never returns plaintext keys.
  - Supports **auto model discovery** (`POST /api/provider/models`) with `/models` → `/v1/models` fallback and classification into `imageModels` and `textModels`.
  - **Smart multi-reference generation (3–5+ photos)**: tries `aimage_edit` first (native array when `multiImageEdit` is enabled, otherwise a labeled `KOL` / `PRODUCT` PNG sheet) and falls back automatically to structure-preserving vision grounding + `aimage_generation`.
  - **Resilience & concurrency**: separate `asyncio.Semaphore` pools for images (`maxConcurrency`, default `4` in Docker) and text/LLM, transient retry/backoff, automatic safety-policy prompt rewrite, pooled `aiohttp.TCPConnector`, parallel variation fan-out, and tuned SQLite WAL pragmas.
- **Pure-Code Video Engine (`backend/app/video3d.py` + `backend/app/video3d_template.py`)**:
  - Single style: **`editorial` (`3D Studio Motion`)** — `$0` visual cost, `30 fps` default (`24 fps` optional fast draft), MJPEG `quality=92`, H.264 `CRF 19`, `yuv420p`, `+faststart`.
  - **Topic-matched animated SVGs (`sc.svg`)**: sanitized via `sanitize_scene_svg()` (strips `<script>`, `<foreignObject>`, `<image>`, `on*=`, `javascript:`), rendered inside `#svg-stage` with `shape-rendering: geometricPrecision`, and animated smoothly at `30 fps` using declarative `data-anim` hooks (`float`, `bob`, `steam`, `pour`, `pulse`, `spin`, `tilt`, `sway`, `pop`, `slide-up`, `grow-y`, `draw`).
  - **Softbox 3D Canvas fallback**: deterministic right-handed isometric/perspective 3D scenes (`hook`, `architecture`, `steps`/`proof`, `compare`, `chart`, `example`) with linear-gradient face shading, specular rim highlights, contact shadows, Painter's depth sorting, and continuous `smoothActive` / `easeSpring` / `easeOutQuint` motion.
  - **Low-CPU/RAM discipline**: stops `requestAnimationFrame` when paused or hidden (`0%` idle CPU), caches DOM HTML updates, pre-creates sparkle nodes, caps `dpr <= 1.5`, caps Chromium V8 heap (`--js-flags=--max-old-space-size=256`), and defaults FFmpeg to `2` threads (`STUDIO_FFMPEG_THREADS` override allowed).
- **Local TTS & Audio Mixer (`backend/app/tts.py` + `backend/app/korva_worker.py`)**:
  - **One single deterministic voice engine** (all API TTS, `edge-tts`, Google TTS, VieNeu, and ElevenLabs adapters removed):
    - **Local KorvaTTS (`$0`)** (`korva:<voice>`, 10 deterministic single-speaker Vietnamese voices at `44.1 kHz`, natural English–Vietnamese code-switching, fixed `seed=42`). Executed in a **short-lived child subprocess (`python -m app.korva_worker`)** once per batch of cache misses; weights (~383 MB) live in `./data/runtime/models/huggingface`, are loaded offline after first download, and are **reclaimed immediately on process exit** before Chromium/FFmpeg starts (0 MB idle RAM, 0% idle CPU). Guarded by a per-loop `asyncio.Lock`.
  - **Per-scene SHA-256 disk cache** (`tts/clip_<hash>.mp3`) so unchanged lines cost `0s` / `$0` on re-renders.
  - **Mastering**: automatic FFmpeg silence trimming, broadcast MC vocal EQ (`145 Hz` chest warmth, presence boost, gentle de-ess, compression), built-in `Cinematic` / `Upbeat` BGM or custom uploaded MP3, synced SFX (`impact`, `whoosh`, `pop`, `tick`, `chime`, `ding`), `-16 LUFS` loudness normalization, and **`48 kHz` stereo AAC (`192k`)**.
- **DAG Executor (`backend/app/executor.py`)**:
  - Runs workflow nodes topologically with persisted state (`runs`, `run_nodes`) and live SSE events.
  - `node_units()` counts only output images/videos (`promptPlan` = `0`).
  - `kol` and `product` multi-reference nodes feed **Prompt** and are implicitly forwarded to downstream **Generate** nodes.
- **Storage Layout**:
  - `./data/runtime/app/studio.db` — settings, workflows, video projects, assets, folders, runs, and `run_nodes`.
  - `./data/runtime/app/video3d/{id}/` — generated workspace (`case/index.html`, `case/host.js`), `settings.json`, `scenes.json`, cached `tts/` clips, `bgm_*.mp3`, `sfx.mp3`, `preview.png`.
  - `./data/runtime/models/huggingface/` — persistent offline cache for local KorvaTTS ONNX weights (~383 MB, downloaded once).
  - `./data/runtime/app/uploads/`, `./data/runtime/app/thumbs/`, `./data/runtime/trash/` — uploaded inputs, cached thumbnails, and 30-day soft-deleted files.
  - `./outputs/` — saved PNG images and rendered MP4 videos.

## Security Model

- Docker binds port `8989` to `127.0.0.1` only.
- API keys are stored server-side in SQLite or `.env` and masked in all API responses and SSE events.
- File browsing and output routes validate paths against allowed roots and reject path traversal, hidden directories, and unsafe schemes.
- Video scene SVGs are sanitized server-side before being saved or rendered; preview iframes are sandboxed and served with `X-Frame-Options: SAMEORIGIN`.

## Code Map

| File | Responsibility |
|---|---|
| `backend/app/main.py` | FastAPI lifespan, startup recovery, default folder pinning, static SPA serving |
| `backend/app/api.py` | All HTTP & SSE routes |
| `backend/app/config.py` | Paths and environment defaults |
| `backend/app/provider.py` | LiteLLM client, UI/env config merging, model listing, vision grounding, safety audit, edit→generate fallback |
| `backend/app/image_requests.py` | Aspect ratio → pixel size mapping, quality mapping, prompt formatting |
| `backend/app/executor.py` | DAG validator, topological scheduler, `promptPlan`, `video3d`, retry/cancel |
| `backend/app/video3d.py` | Storyboard AI prompt + GitHub README grounding, SVG sanitizer, 6-aspect workspace writer (`editorial` + `photo_motion`), headless Chromium + FFmpeg orchestrator |
| `backend/app/video3d_template.py` | Pure-code `editorial` (`3D Explainer`) template: `#svg-stage` animator (`data-anim`), softbox 3D Canvas fallback, Stickman narrator |
| `backend/app/video3d_photo_template.py` | `photo_motion` (`Ảnh → Motion`) 30fps Canvas template: image preloading, `push`/`orbit`/`handheld`/`parallax` camera motion, transitions, safe-zone caption & CTA |
| `backend/app/tts.py` | Local KorvaTTS batch dispatcher, SHA-256 clip cache, BGM/SFX generator, `48 kHz` AAC `-16 LUFS` mixer |
| `backend/app/korva_worker.py` | Ephemeral ONNX Runtime subprocess for zero-idle local KorvaTTS synthesis (`44.1 kHz`, offline snapshot reuse) |
| `backend/app/starters.py` | Starter workflow builders (`social_set`, `video_3d`, `combine`, `cutout`, `blank`) |
| `backend/app/db.py` | SQLite schema (`settings`, `folders`, `assets`, `workflows`, `runs`, `run_nodes`, `video3d_projects`, `prompt_sources`, `prompt_templates` with visual `media_type`/`media_url`/`topic`/`external_url`, `thread_captions`), safe column migrations, CRUD helpers |
| `backend/app/prompt_hub.py` | Visual Prompt Hub engine: built-in starter seeding, MuseAIGen / GitHub JSON/JSONL / Hugging Face / Civitai SFW (`withMeta=true`, resized thumbnails, pagination) parsers, Streamable HTTP MCP client, concurrent `sync_all_sources`, daily background auto-sync scheduler (`promptHubSync` setting + SSE `prompts` event), Remix prompt builder |
| `backend/app/mcp_server.py` | Local Streamable HTTP MCP server (`POST /mcp`, JSON-RPC 2.0) exposing `wiseai_search_prompts`, `wiseai_save_prompt`, `wiseai_social_copy`, `wiseai_create_image`, `wiseai_get_run` |
| `backend/app/files.py` | Safe file I/O, PNG/MP4 saving, metadata, thumbnails, 30-day trash |
| `backend/app/events.py` | In-process SSE broker |
| `frontend/src/lib/api.ts` | Typed HTTP client and shared TypeScript interfaces |
| `frontend/src/components/ProviderModal.tsx` | Unified 2-tab (**LLM · Image**) API provider settings modal with live model browser & fallback model selector |
| `frontend/src/components/studio/PromptHubModal.tsx` | Full-screen MuseAIGen-style visual Prompt Hub gallery: responsive masonry image/video grid with hover video preview, topic & media pills, split detail view, 1-click Raw / Video / Remix with attached images, **`Cập nhật ngay`** + daily auto-sync scheduler toggle, external API/GitHub/Civitai/MCP source sync & local `/mcp` endpoint copy |
| `frontend/src/components/preview/IPhoneSimulator.tsx` | Reusable Space Titanium iPhone hardware simulator (`social`: FB/IG/Threads/Web + crop sim; `reel`: TikTok/Reels/Shorts + swipe feed + Safe zone) |
| `frontend/src/lib/handoff.ts` | Bi-directional Zustand handoff queue (`sendToCreate`, `sendToVideo`) across Create, Library, CreateRun, and Video3D |
| `frontend/src/flow/` | React Flow canvas, custom nodes (`kol`, `product`, `image`, `promptPlan`, `generate`, `removeBackground`, `video3d`, `note`), `NodePanel`, `useGraph`, `graph.ts`, `transfer.ts` |
| `frontend/src/pages/` | `Create`, `CreateRun`, `Workflows`, `WorkflowEditor`, `Video3D`, `Activity`, `RunView`, `Library` |
