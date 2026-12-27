<p align="center">
  <img src="frontend/public/favicon.svg" width="72" alt="">
</p>

<h1 align="center">WiseAI Studio</h1>

<p align="center">
  A local-first AI creative studio for <b>image generation</b>, <b>node workflows</b>, and <b>pure-code 3D Studio Motion videos</b>.<br>
  Powered by your own <b>Custom API Key</b> via <b>LiteLLM</b> + on-demand local <b>KorvaTTS</b> (zero idle RAM/CPU).
</p>

## What it does

- **Create & Edit Images.** Generate from text or up to 10 reference images (drag, paste, or picker). Choose aspect ratio (`9:16`, `4:5`, `1:1`, `16:9`), `1K`/`2K`, quality (`fast`/`standard`/`best`), up to 4 variations, transparency, and avoid notes.
- **Remove Background & Mark Area.** Cut subjects out as transparent PNGs or brush regions to guide targeted edits.
- **Prompt Enhance.** Turn short ideas into detailed, structure-preserving prompts with any LiteLLM-supported text/vision model.
- **Workflows Canvas.** Chain **KOL Reference**, **Product Reference**, **Reference Image**, **Prompt Engine**, **Image Generator**, **Cutout**, **3D Video**, and **Note** nodes into reusable DAG pipelines with export/import and retry/resume.
- **Video Studio (`3D Studio Motion`).** One unified, zero-cost (`$0` visual) pure-code video engine running at **`30 fps`** in crisp Light Mode (`#faf9f6`, no top timeline, no bottom subtitles):
  - **Topic-matched animated SVGs (`sc.svg`)**: every scene illustrates the exact product/concept being spoken (`float`, `bob`, `steam`, `pour`, `pulse`, `spin`, `tilt`, `sway`, `pop`, `slide-up`, `grow-y`, `draw`).
  - **Softbox 3D Canvas fallback**: deterministic right-handed isometric/perspective 3D scenes with directional linear-gradient shading, specular rim highlights, and spring easing.
  - **Expressive Stickman narrator** + **Broadcast MC vocal mastering** (`48 kHz` stereo AAC, `-16 LUFS`, per-scene SHA-256 TTS disk caching, single local KorvaTTS batch worker) + **Cinematic / Upbeat BGM** + synced **SFX**.
- **Activity & Library.** Live SSE progress tracking, run retry/cancel, **Clear finished**, PNG metadata viewer, folder browser, and 30-day Trash & Undo.
- **Unified 2-Endpoint API Modal (`LLM · Image`).** Configure any OpenAI-compatible gateway, OpenAI, Google Gemini, OpenRouter, or Azure separately per capability, with 1-click **Copy URL & Key**, **Load models**, and live tests.

## Quick start

```sh
./studio setup
```

Then open **http://127.0.0.1:8989**.

## Configure your API keys

1. **In the Web UI (recommended):** click **API** at the bottom-left rail to open the 2-tab modal (**LLM**, **Image**).
   - **LLM** — text/vision model for prompt planning, script generation, and safety audits.
   - **Image** — image generation model, optional edit model, and **Parallel tasks**.
   - Voiceover uses built-in **local KorvaTTS** (`44.1 kHz`, 10 consistent Vietnamese voices, zero idle RAM/CPU, cached once under `./data/runtime/models/huggingface`) with **no API key required**.
   - Keys are stored locally in SQLite (`./data/runtime/app/studio.db`) and always masked in API responses and SSE events.
2. **In `.env` (optional fallback defaults):** copy `.env.example` to `.env`. UI settings always override `.env`.

## Commands

| Command | Action |
|---|---|
| `./studio setup` | Create optional `.env` from `.env.example`, build and start Docker app |
| `./studio start` | Rebuild and start the Docker app |
| `./studio stop` | Stop the app |
| `./studio status` | Check health and whether an API key is configured |
| `./studio local` | Run natively with `backend/.venv` (no Docker RAM overhead) |
| `./studio logs` | Follow container logs |
| `./studio open` | Open `http://127.0.0.1:8989` in your browser |

## Documentation

| Guide | Contents |
|---|---|
| [docs/product.md](docs/product.md) | Every screen, Video Studio workflow, controls, and shortcuts |
| [docs/setup.md](docs/setup.md) | Docker & native setup, 3-tab API setup, CPU/RAM tuning, troubleshooting |
| [docs/architecture.md](docs/architecture.md) | Code map, 3D/SVG video engine, TTS cache, DAG executor, security |
| [docs/api.md](docs/api.md) | Full HTTP & SSE API reference |

## Development checks

```sh
make setup-dev   # Install backend dev tools (ruff, mypy, httpx) and frontend deps
make format      # Format backend Python code with ruff format
make check       # Run syntax, ruff, mypy, unit tests, tsc --noEmit, and vite build
```

## Security & storage

- Server binds to `127.0.0.1:8989`, enforces loopback `Host` headers, blocks cross-site mutations, and sets `frame-ancestors 'none'` (except `SAMEORIGIN` on sandboxed video preview iframes).
- All data stays inside the workspace by default:
  - `outputs/` — generated PNGs and rendered MP4 videos.
  - `data/runtime/` — SQLite DB (`app/studio.db`), uploads, thumbnails, video workspaces & TTS clip cache (`app/video3d/`), on-demand KorvaTTS weights (`models/huggingface/`), and 30-day trash.

## License

AGPL-3.0-or-later. Based on [tamimKTH/image-studio](https://github.com/tamimKTH/image-studio).
