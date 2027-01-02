# Setup & Operations

WiseAI Studio runs as a single slim Docker container (`wiseai-studio`) serving both the React web app and the FastAPI backend at **`http://127.0.0.1:8989`**. FFmpeg is bundled for video thumbnails, last-frame extraction, and Scenebuilder MP4 export.

## 1. Configure `.env` (optional)

Copy `.env.example` to `.env` if you want fallback credentials before opening the UI:

```bash
cp .env.example .env
```

Relevant Video API env vars (overridden by UI settings saved in SQLite):

- `STUDIO_VIDEO_PROVIDER_MODE` (default `custom_openai`)
- `STUDIO_VIDEO_API_BASE` (e.g. `https://api.xah.io/v2`)
- `STUDIO_VIDEO_API_KEY` (or `XAH_API_KEY`)
- `STUDIO_VIDEO_MODEL` (e.g. `darlack13/Veo-3.1-Lite-720p-8s`)
- `STUDIO_VIDEO_DURATION` (default `8`)

You can also skip `.env` and configure everything inside the app via the **API** button on the left rail. Settings saved in the UI are stored in SQLite (`./data/runtime/app/studio.db`) and override `.env`.

## 2. Start WiseAI Studio

### Option A: Docker (recommended)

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

### Option B: Native mode

```bash
cd frontend && npm run build && cd ..
./studio local
```

Check health:

```bash
./studio status
```

Then open **http://127.0.0.1:8989**.

## 3. Connect Providers (3-Tab Modal: LLM · Image · Video)

1. Click **API** at the bottom-left rail.
2. Configure each tab independently (with 1-click **Copy URL & Key** when tabs share a gateway):
   - **LLM** — Text/vision model for prompt planning, director prompt enhancement, social copy, and safety audits.
   - **Image** — Image generation model, optional edit model, optional fallback model, and **Parallel tasks**.
   - **Video** — Isolated async Video Task API v2 endpoint (includes a 1-click **XAH.io v2 · Veo 3.1** preset). Never falls back to `llm`/`image` credentials.
3. Click **Load models** to probe `/models` (with `/v1/models` fallback, including origin `/v1/models` when the base URL ends with `/v2`).
4. Click **Test LLM** / **Test Image** / **Test Video** (never submits a billable video job), then **Save all**.

## 4. Storage Layout

All persistent data stays inside the workspace by default:

- `./data/runtime/app/studio.db` — SQLite DB (settings, workflows, `video_projects`, `video_jobs`, runs, assets, prompts).
- `./data/runtime/app/video_jobs/` — staged AI video MP4 downloads, sequence exports, and thumbnail frames.
- `./data/runtime/app/uploads/` — uploaded reference images and extracted clip frames.
- `./data/runtime/trash/` — 30-day soft-deleted files.
- `./outputs/` — saved PNG images, generated MP4 clips, and exported Scenebuilder sequences (auto-pinned in **Library**).

## 5. Updating & Restarting

Before restarting, check `http://127.0.0.1:8989/api/runs` to ensure no run is currently `queued` or `running`:

```bash
STUDIO_UID="$(id -u)" STUDIO_GID="$(id -g)" docker compose up -d --build
```

## 6. Troubleshooting

- Stop container: `./studio stop`
- Inspect recent logs: `docker logs --tail 100 wiseai-studio`
- **API key rejected / 401**: reopen **API**, confirm the key and base URL, and click **Load models**.
- **Video API test shows 404/405 on `/models`**: some async Video API v2 gateways do not expose `/models`; connectivity is still checked safely without submitting a paid generation job.
- **Provider does not support `/images/edits`**: leave **Edit model** blank so WiseAI Studio grounds reference images with your vision/text model and calls `/images/generations` instead.
- **Frame extraction or sequence export fails**: confirm `ffmpeg` and `ffprobe` are present in the container (`docker exec wiseai-studio ffmpeg -version`).
- **Library shows "Missing on disk"**: verify `./outputs` exists and is writable by your UID/GID.
