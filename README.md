<p align="center">
  <img src="frontend/public/favicon.svg" width="72" alt="">
</p>

<h1 align="center">WiseAI Studio</h1>

<p align="center">
  A local-first AI creative studio for <b>image generation</b>, <b>node workflows</b>, and <b>Google Flow-style AI video creation</b>.<br>
  Powered by your own <b>Custom API Keys</b> via <b>LiteLLM</b> (<b>LLM · Image · Video</b>).
</p>

## What it does

- **Create & Edit Images.** Generate from text or up to 10 reference images (drag, paste, or picker). Choose aspect ratio (`9:16`, `4:5`, `1:1`, `16:9`), `1K`/`2K`, quality (`fast`/`standard`/`best`), up to 4 variations, transparency, and avoid notes.
- **Remove Background & Mark Area.** Cut subjects out as transparent PNGs or brush regions to guide targeted edits.
- **Prompt Enhance & Visual Prompt Hub.** Turn short ideas into structured prompts with any LiteLLM-supported text/vision model, or browse daily-synced visual prompt galleries (MuseAIGen, GPT-Image-2, AIGC-Hackers, Civitai SFW, PromptHub.xin, MCP).
- **Workflows Canvas.** Chain **KOL Reference**, **Product Reference**, **Reference Image**, **Prompt Engine**, **Image Generator**, **Cutout**, **AI Video**, and **Note** nodes into reusable DAG pipelines with export/import and retry/resume.
- **Video Studio (Google Flow style at `/video`).** Generate and chain AI video clips using your configured async Video Generation API (compatible with `https://api.xah.io/v2` / Veo 3.1):
  - **Projects, Clips & Scenebuilder**: organize clips per project, toggle between **Cinema** and **iPhone** (`TikTok` / `Reels` / `Shorts` + safe zone) previews, arrange storyboard shots, and export stitched H.264/AAC MP4 sequences with **FFmpeg**.
  - **Text / Frames / Ingredients to Video**: generate from pure text, start/end keyframes (with 1-click swap), or up to 3 numbered reference ingredients.
  - **Director Controls**: camera motion presets (`Dolly`, `Pan`, `Tilt`, `Orbit`, `Tracking`, `Handheld`, `Static`), AI **Director Prompt Enhancer**, `5s / 8s / 10s` durations, `×1 / ×2` batch generation, **Last-Frame Extend (`Nối tiếp`)**, **Save Frame (`Lưu frame`)**, and **Favorites**.
- **Activity & Library.** Live SSE progress tracking, run retry/cancel, **Clear finished**, PNG metadata viewer, folder browser, and 30-day Trash & Undo.
- **Unified 3-Endpoint API Modal (`LLM · Image · Video`).** Configure any OpenAI-compatible gateway, OpenAI, Google Gemini, OpenRouter, Azure, or async Video API v2 gateway independently per capability, with 1-click **Load models** and safe connectivity tests.

## Quick start

```sh
./studio setup
```

Then open **http://127.0.0.1:8989**.

## Configure your API keys

1. **In the Web UI (recommended):** click **API** at the bottom-left rail to open the 3-tab modal (**LLM**, **Image**, **Video**).
   - **LLM** — text/vision model for prompt planning, director prompt enhancement, social captions, and safety audits.
   - **Image** — image generation model, optional edit model, and **Parallel tasks**.
   - **Video** — isolated async Video Task API v2 endpoint (e.g. **XAH.io v2 · Veo 3.1** preset) for `/video` and workflow `video` nodes.
   - Keys are stored locally in SQLite (`./data/runtime/app/studio.db`) and always masked in API responses and SSE events.
2. **In `.env` (optional fallback defaults):** copy `.env.example` to `.env`. UI settings always override `.env`.

## Commands

| Command | Action |
|---|---|
| `./studio setup` | Create optional `.env` from `.env.example`, build and start Docker app |
| `./studio start` | Rebuild and start the Docker app |
| `./studio stop` | Stop the app |
| `./studio status` | Check health and whether API keys are configured |
| `./studio local` | Run natively with `backend/.venv` (no Docker RAM overhead) |
| `./studio logs` | Follow container logs |
| `./studio open` | Open `http://127.0.0.1:8989` in your browser |

## Documentation

| Guide | Contents |
|---|---|
| [docs/product.md](docs/product.md) | Every screen, Google Flow Video Studio, controls, and shortcuts |
| [docs/setup.md](docs/setup.md) | Docker & native setup, 3-tab API setup, env vars, troubleshooting |
| [docs/architecture.md](docs/architecture.md) | Code map, Video API pipeline, FFmpeg media tools, DAG executor, security |
| [docs/api.md](docs/api.md) | Full HTTP & SSE API reference |

## Development checks

```sh
make setup-dev   # Install backend dev tools (ruff, mypy, httpx) and frontend deps
make format      # Format backend Python code with ruff format
make check       # Run syntax, ruff, mypy, unit tests, tsc --noEmit, and vite build
```

## Security & storage

- Server binds to `127.0.0.1:8989`, enforces loopback `Host` headers, blocks cross-site mutations, and sets `X-Frame-Options: DENY` / `frame-ancestors 'none'`.
- All data stays inside the workspace by default:
  - `outputs/` — generated PNGs, video clips, and exported MP4 sequences.
  - `data/runtime/` — SQLite DB (`app/studio.db`), uploads, thumbnails, temporary video job files (`app/video_jobs/`), and 30-day trash.

## License

AGPL-3.0-or-later. Based on [tamimKTH/image-studio](https://github.com/tamimKTH/image-studio).
