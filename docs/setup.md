# Setup & Operations

WiseAI Studio runs as a single Docker container (`wiseai-studio`) serving both the React web app and the FastAPI backend at **`http://127.0.0.1:8989`**.

## 1. Configure `.env` (optional)

Copy `.env.example` to `.env` if you want fallback credentials before opening the UI:

```bash
cp .env.example .env
```

You can also skip `.env` and configure everything inside the app via the **API** button on the left rail. Settings saved in the UI are stored in SQLite (`./data/runtime/app/studio.db`) and override `.env`.

## 2. Start WiseAI Studio

### Option A: Docker (recommended, tuned for 8–16 GB RAM CPU laptops)

```bash
./studio start
```

Or build and start explicitly with your host UID/GID so saved files belong to your user:

```bash
STUDIO_UID="$(id -u)" STUDIO_GID="$(id -g)" docker compose up -d --build
```

Default caps in `docker-compose.yml`:
- `mem_limit: 3g`, `cpus: 4`, `shm_size: 256m`, `MALLOC_ARENA_MAX=2`
- `STUDIO_MAX_CONCURRENCY=4` (image generation concurrency)
- Headless Chromium: `--disable-gpu`, `--renderer-process-limit=1`, `--js-flags=--max-old-space-size=256`
- FFmpeg: defaults to `2` threads (override via `STUDIO_FFMPEG_THREADS` in `.env`)
- `STUDIO_LOCAL_TTS_STEPS=12` (4–32), `STUDIO_LOCAL_TTS_THREADS` (auto up to `4`) for on-demand local KorvaTTS
- Idle footprint: **~52 MiB RAM / ~0.1% CPU** (KorvaTTS runs in an ephemeral subprocess that exits immediately after synthesis); peak during synthesis **~550 MiB RAM**, during `30 fps` video render **< 1 GiB RAM**.

### Option B: Native low-RAM mode (no Docker overhead)

```bash
cd frontend && npm run build && cd ..
./studio local
```

Check health:

```bash
./studio status
```

Then open **http://127.0.0.1:8989**.

## 3. Connect Providers (2-Tab Modal: LLM · Image)

1. Click **API** at the bottom-left rail.
2. Configure each tab independently (with 1-click **Copy URL & Key** if tabs share a gateway):
   - **LLM** — Text/vision model for prompt planning, script + SVG generation, and safety audits.
   - **Image** — Image generation model, optional edit model, and **Parallel tasks**.
   - Voiceover uses **Local KorvaTTS** (`44.1 kHz`, 10 consistent Vietnamese voices, `$0`, zero idle RAM/CPU) with no API key required; weights (~383 MB) download once into `./data/runtime/models/huggingface` on first synthesis and run offline thereafter.
3. Click **Load models** on either tab to probe `/models` (with `/v1/models` fallback).
4. Click **Test LLM** / **Test Image**, then **Save all**.

## 4. Storage Layout

All persistent data stays inside the workspace by default:

- `./data/runtime/app/studio.db` — SQLite DB (settings, workflows, video projects, runs, assets).
- `./data/runtime/app/video3d/` — video workspaces, cached TTS clips (`clip_<hash>.mp3`), BGM/SFX tracks, and contact sheets.
- `./data/runtime/models/huggingface/` — persistent offline cache for local KorvaTTS ONNX weights (~383 MB).
- `./data/runtime/trash/` — 30-day soft-deleted files.
- `./outputs/` — saved PNG images and rendered MP4 videos (auto-pinned in **Library**).

## 5. Updating & Restarting

Before restarting, check `http://127.0.0.1:8989/api/runs` to ensure no run is currently `queued` or `running`:

```bash
STUDIO_UID="$(id -u)" STUDIO_GID="$(id -g)" docker compose up -d --build
```

## 6. Troubleshooting

- Stop container: `./studio stop`
- Inspect recent logs: `docker logs --tail 100 wiseai-studio`
- **API key rejected / 401**: reopen **API**, confirm the key and base URL, and click **Load models**.
- **Provider does not support `/images/edits`**: leave **Edit model** blank so WiseAI Studio grounds reference images with your vision/text model and calls `/images/generations` instead.
- **TTS preview or render slows down**: the first local KorvaTTS call downloads ~383 MB once into `./data/runtime/models/huggingface`. Subsequent runs load offline and re-rendering unchanged scenes reuses cached `clip_<hash>.mp3` clips instantly (`0s` / `$0`). You can also lower `STUDIO_LOCAL_TTS_STEPS` (e.g. `8–10`) for faster CPU synthesis.
- **Library shows "Missing on disk"**: verify `./outputs` exists and is writable by your UID/GID.
