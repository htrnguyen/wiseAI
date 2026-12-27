# Product Guide

## Navigation Rail

- **Create** — Quick single-node generation and image editing.
- **Workflows** — Node-based DAG pipelines for batch social-media sets and automated video reels.
- **3D Video** — Dedicated **3D Studio Motion** pure-code video studio (`$0` visual cost, animated topic SVGs + softbox 3D Canvas fallback + Stickman narrator + MC voice/SFX/BGM).
- **Activity** — Active and recent runs with live SSE progress.
- **Library** — Browse generated PNGs/MP4s, inspect metadata, send images back to Create, or soft-delete into 30-day Trash.
- **API** (bottom-left status dot) — Opens the **API Provider Settings** modal with 2 independent endpoint tabs (**LLM**, **Image**).

## API Provider Settings (`LLM · Image`)

Each tab configures its own **Provider mode**, **API Base URL**, **API Key**, and **Model ID** independently, with 1-click **Copy URL & Key** between tabs when sharing a gateway:

- **LLM** — Text/vision model for **Improve**, **Prompt Engine**, **Video Studio** scripts, and automatic safety audits.
- **Image** — Image generation model, optional edit model, **Multi-image edit** toggle, and **Parallel tasks** (`1–12`).

Voiceover runs 100% locally via **KorvaTTS** with zero API keys required. All API keys are stored locally in SQLite and never sent back to the browser in plaintext.

## Create

1. Write a prompt (click **Improve** to expand with your LLM).
2. Optionally attach up to 10 reference images (drag, paste, or picker) and use **Mark area** for targeted edits.
3. Choose aspect ratio (`9:16`, `4:5`, `1:1`, `16:9`), size (`1K`/`2K`), quality (`fast`/`standard`/`best`), count (`1–4`), transparent background, avoid notes, and output folder.
4. Click **Generate** (`Ctrl+Enter` / `⌘Enter`).

## Workflows

Build reusable DAG pipelines with **KOL Reference** (1–3 photos), **Product Reference** (1–5 photos), **Reference Image**, **Prompt Engine**, **Image Generator**, **Cutout**, **3D Video**, and **Note** nodes.

- **Social Campaign (`KOL + Product`)** starter generates **1 Banner (`16:9`) + 4 Square (`1:1`)** posts while preserving KOL identity and product packaging across all shots.
- **Prompt Engine** preserves your original prompt structure, adapts framing per output slot, and forwards connected KOL/Product references implicitly to downstream generators.
- **Export / Import** saves and restores complete workflow JSON graphs.

## Video Studio (`3D Studio Motion`)

One streamlined, pure-code video engine designed for crisp, scroll-stopping social videos on CPU-only laptops:

- **Left composer (`360px`)**:
  - **Idea / Topic** textarea with 4 one-click starter chips (`Affiliate · Review sản phẩm`, `Giới thiệu Repo GitHub`, `Giải thích 1% = ×37`, `So sánh A vs B`). Paste any **GitHub repo URL** to auto-fetch metadata and `README.md`.
  - **Quick Settings**:
    - Aspect ratio (`9:16`, `1:1`, `16:9`).
    - **Voiceover**: **Local KorvaTTS** (`$0`, 10 consistent single-speaker Vietnamese voices at `44.1 kHz`, zero idle RAM/CPU — default `Hoàng Nam`), or `No voiceover`.
    - **Preview** button right beside the voice selector to audition any voice live.
    - **Background Music** (`Cinematic`, `Upbeat`, `Off`) + custom **MP3** upload.
  - **Collapsible Advanced settings**: duration (`15s` / `30s` / `45s` / `60s`), frame rate (`30 fps` default for silky motion, `24 fps` optional fast draft), voice speed (`1.0×` / `1.06×` / `1.12×`), output folder picker, and runtime status badges (`Chromium`, `FFmpeg`, `TTS`).
  - Single sticky primary CTA: **Create Video** (`Ctrl+Enter` / `⌘Enter`) plus secondary **Script only**.
- **Light 3D Studio + Animated Topic SVG Engine**:
  - Clean 3-zone `#faf9f6` warm alabaster layout with **no top timeline bar and no bottom subtitles**.
  - **Topic-matched animated SVGs (`sc.svg`)** illustrate exactly what is spoken (e.g., coffee cups, espresso machines, coins, diagrams) using smooth `30 fps` `data-anim` choreography (`float`, `bob`, `steam`, `pour`, `pulse`, `spin`, `tilt`, `sway`, `pop`, `slide-up`, `grow-y`, `draw`). Scenes without `svg` fall back seamlessly to softbox gradient **3D Canvas** scenes.
  - Expressive **animated Stickman narrator** in a dedicated bottom dock (never overlaps art or text).
  - Broadcast MC vocal mastering (`145 Hz` chest EQ, presence boost, de-ess, compression), per-scene SHA-256 TTS disk caching, single ephemeral KorvaTTS batch worker, **`48 kHz` stereo AAC (`-16 LUFS`)**, automatic silence trimming, and synced SFX (`impact`, `whoosh`, `pop`, `tick`, `chime`, `ding`).
- **Right stage (3 clean tabs)**:
  - **Video** — rendered MP4 player (auto-selected on completion) with **Download MP4** in the topbar.
  - **Preview** — interactive live iframe with Play/Pause, timeline scrubber, and scene jump chips.
  - **Storyboard** — editable scene cards with `layout` and `SVG` badges (`Title`, `Caption`, `Voiceover`), **+ Add scene**, and **Apply & Render**.

## Activity & Run View

- Track active and recent runs with live progress and clear error details.
- Click **Clear finished** to remove completed/failed/canceled runs without touching active work.
- Click **View prompts** inside a Run View to inspect and copy all generated prompts.

## Library

Browse `./outputs` and any pinned folder, inspect PNG metadata, download images/videos, send images back to **Create**, or soft-delete into 30-day Trash.

## Keyboard Shortcuts

- `Ctrl+Enter` / `⌘Enter` — Run **Create**, current workflow, or **Create Video**
- `Ctrl+Z` / `⌘Z` — Undo in Workflow Editor
- `Ctrl+Y` / `⇧⌘Z` — Redo in Workflow Editor
- `Ctrl+D` / `⌘D` — Duplicate selected nodes
- `Ctrl+A` / `⌘A` — Select all nodes
- `Delete` / `Backspace` — Delete selected nodes or edges
- `Space + Drag` — Pan workflow canvas
