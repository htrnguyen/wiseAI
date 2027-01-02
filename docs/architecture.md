# Architecture

WiseAI Studio is a single-container local web app that combines a React workflow studio, LiteLLM-powered image/vision/text generation, and a **Google Flow-style AI Video Studio** backed by an async Video Generation API plus **FFmpeg** for thumbnails, last-frame extraction, and sequence stitching.

```mermaid
flowchart LR
    UI["React SPA (Vite build)<br/>Knowns UI ink"] --> API["FastAPI Server<br/>127.0.0.1:8989"]
    API --> DB[("SQLite WAL<br/>./data/runtime/app/studio.db")]
    API --> FS["Outputs & Runtime<br/>./outputs · ./data/runtime"]
    API --> EXEC["DAG Executor<br/>promptPlan · generate · removeBackground · video"]
    EXEC --> PROV["LiteLLM Provider Client<br/>LLM · Image · Video API v2"]
    API --> MEDIA["FFmpeg Media Tools<br/>Thumbnails · Frame Extract · Stitch"]
```

## Key Components

- **Web App (`frontend/`)**: React + TypeScript + React Flow (`@xyflow/react`), built with Vite into static assets served directly by FastAPI on `http://127.0.0.1:8989`.
- **API Server (`backend/app/api.py`)**: Typed REST routes for the 3-endpoint provider settings (**LLM · Image · Video**), model discovery, Google Flow Video Studio (`/api/videos/projects*`, `/api/videos/*`), uploads, folders, Create, Workflows, Runs, and Server-Sent Events (`/api/events`, including `video_job`, `folder`, and `prompts`).
- **Provider Adapter (`backend/app/provider.py`)**:
  - Reads UI-saved SQLite provider settings first, falling back to `.env`.
  - Masks API keys (`apiKeyPreview`) on every response and never returns plaintext keys.
  - Supports **auto model discovery** (`POST /api/provider/models`) with `/models` → `/v1/models` fallback and classification into `imageModels`, `videoModels`, and `textModels`.
  - **Async Video API v2 (`video` endpoint)**: isolated `apiBase`/`apiKey` (e.g. `https://api.xah.io/v2` + `XAH_API_KEY`), `submit_video_generation` (up to 3 reference images), `query_video_generation`, `cancel_video_generation`, and redirect-safe streaming MP4 download (strips `Authorization` header on cross-host redirects).
  - **Smart multi-reference generation (3–5+ photos)**: tries `aimage_edit` first (native array when `multiImageEdit` is enabled, otherwise a labeled `KOL` / `PRODUCT` PNG sheet) and falls back automatically to structure-preserving vision grounding + `aimage_generation`.
  - **Resilience & concurrency**: separate `asyncio.Semaphore` pools for images (`maxConcurrency`, default `4` in Docker) and text/LLM, transient retry/backoff, automatic safety-policy prompt rewrite, pooled `aiohttp.TCPConnector`, parallel variation fan-out, and tuned SQLite WAL pragmas.
- **FFmpeg Video Media Utility (`backend/app/video_media.py`)**:
  - Maps all 6 video aspect ratios (`9:16`, `3:4`, `4:5`, `1:1`, `4:3`, `16:9`) to even pixel dimensions.
  - Extracts thumbnails (`extract_thumbnail`) and `"last"` / `"first"` frames (`extract_frame`) for **Extend** (`Nối tiếp`) and **Save Frame** (`Lưu frame`).
  - Stitches ordered Scenebuilder clips (`stitch_clips`) into normalized H.264/AAC `+faststart` MP4 sequences (adding silent stereo AAC when a clip lacks an audio stream).
- **DAG Executor (`backend/app/executor.py`)**:
  - Runs workflow nodes topologically with persisted state (`runs`, `run_nodes`) and live SSE events.
  - `node_units()` counts only output images/videos (`promptPlan` = `0`).
  - `video` nodes submit jobs to the Video API, poll with cancel support, download the finished MP4, extract a thumbnail, register a `"video"` asset, and publish `video_job` + `folder` SSE events.
  - `kol` and `product` multi-reference nodes feed **Prompt** and are implicitly forwarded to downstream **Generate** nodes.
- **Storage Layout**:
  - `./data/runtime/app/studio.db` — settings, workflows, `video_projects`, `video_jobs`, assets, folders, runs, `run_nodes`, `prompt_sources`, `prompt_templates`, and `thread_captions`.
  - `./data/runtime/app/video_jobs/` — staged AI video MP4 downloads, sequence exports before saving, and extracted thumbnail frames.
  - `./data/runtime/app/uploads/`, `./data/runtime/app/thumbs/`, `./data/runtime/trash/` — uploaded inputs, extracted PNG frames, cached thumbnails, and 30-day soft-deleted files.
  - `./outputs/` — saved PNG images, generated MP4 clips, and exported Scenebuilder sequences.

## Security Model

- Docker binds port `8989` to `127.0.0.1` only.
- API keys are stored server-side in SQLite or `.env` and masked in all API responses and SSE events.
- File browsing and output routes validate paths against allowed roots and reject path traversal, hidden directories, and unsafe schemes.
- Responses enforce `X-Frame-Options: DENY` and `frame-ancestors 'none'`.
- Cross-host redirects during remote MP4 downloads strip the `Authorization` header.

## Code Map

| File | Responsibility |
|---|---|
| `backend/app/main.py` | FastAPI lifespan, startup recovery, default folder pinning, static SPA serving |
| `backend/app/api.py` | All HTTP & SSE routes (including `/api/videos/projects*` and `/api/videos/*`) |
| `backend/app/config.py` | Paths and environment defaults (`STUDIO_VIDEO_*`) |
| `backend/app/provider.py` | LiteLLM client, 3-endpoint config merging, model listing, vision grounding, safety audit, async Video API v2 client |
| `backend/app/video_media.py` | FFmpeg helpers: 6-ratio even dimensions, thumbnail extraction, first/last frame extraction, sequence stitching |
| `backend/app/workflow_media.py` | Pillow commercial post-processing: `render_banner_overlay` (4 themes, Vietnamese DejaVu TTF support, optional logo), `render_resize_variant` (6 ratios in `cover`/`contain`) |
| `backend/app/image_requests.py` | Aspect ratio → pixel size mapping, quality mapping, prompt formatting |
| `backend/app/executor.py` | DAG validator, topological scheduler, `promptPlan`, `video`, 5 commercial nodes (`extractFrame`, `stitchVideo`, `bannerOverlay`, `resizeCrop`, `socialCopy`), partial cached re-run (`rerun_from_node`), retry/cancel |
| `backend/app/starters.py` | Starter workflow builders (`ecommerce_kit`, `video_story`, `social_set`, `video_reel`, `combine`, `cutout`, `blank`) |
| `backend/app/db.py` | SQLite schema (`settings`, `folders`, `assets`, `workflows`, `runs`, `run_nodes`, `video_projects`, `video_jobs`, `prompt_sources`, `prompt_templates`, `thread_captions`), safe column migrations, CRUD helpers |
| `backend/app/prompt_hub.py` | Visual Prompt Hub engine: built-in starter seeding, MuseAIGen / GitHub JSON/JSONL / Hugging Face / Civitai SFW / PromptHub.xin public gallery parsers, Streamable HTTP MCP client, concurrent `sync_all_sources`, daily background auto-sync scheduler (`promptHubSync` setting + SSE `prompts` event), Remix prompt builder |
| `backend/app/mcp_server.py` | Local Streamable HTTP MCP server (`POST /mcp`, JSON-RPC 2.0) exposing `wiseai_search_prompts`, `wiseai_save_prompt`, `wiseai_social_copy`, `wiseai_create_image`, `wiseai_get_run` |
| `backend/app/files.py` | Safe file I/O, PNG/MP4 saving, metadata, thumbnails, 30-day trash |
| `backend/app/events.py` | In-process SSE broker |
| `frontend/src/lib/api.ts` | Typed HTTP client and shared TypeScript interfaces |
| `frontend/src/components/ProviderModal.tsx` | Unified 3-tab (**LLM · Image · Video**) API provider settings modal with live model browser, **XAH.io v2 · Veo 3.1** preset, & fallback model selector |
| `frontend/src/components/studio/PromptHubModal.tsx` | Full-screen visual Prompt Hub gallery: responsive masonry image/video grid with hover video preview, topic & media pills, split detail view, 1-click Raw / Video / Remix with attached images, **`Cập nhật ngay`** + daily auto-sync scheduler toggle, external source sync & local `/mcp` endpoint copy |
| `frontend/src/components/preview/IPhoneSimulator.tsx` | Reusable Space Titanium iPhone hardware simulator (`social`: FB/IG/Threads/Web + crop sim; `reel`: TikTok/Reels/Shorts + swipe feed + Safe zone) |
| `frontend/src/lib/handoff.ts` | Bi-directional Zustand handoff queue (`sendToCreate`, `sendToVideo`) across Create, Library, CreateRun, and Video |
| `frontend/src/flow/` | React Flow canvas, custom nodes (`kol`, `product`, `image`, `promptPlan`, `generate`, `removeBackground`, `video`, `extractFrame`, `stitchVideo`, `bannerOverlay`, `resizeCrop`, `socialCopy`, `note`), `WorkflowFormView.tsx` (`Chạy nhanh` Form Mode), `NodePanel`, `useGraph`, `graph.ts`, `transfer.ts` |
| `frontend/src/pages/` | `Create`, `CreateRun`, `Workflows`, `WorkflowEditor`, `Video`, `Activity`, `RunView`, `Library` |
