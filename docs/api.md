# HTTP API Reference

Base URL: **`http://127.0.0.1:8989/api`**

Request and response types match `backend/app/api.py` and `frontend/src/lib/api.ts`.

## Status & Provider Settings

| Method | Route | Description |
|---|---|---|
| `GET` | `/api/status` | Returns masked `provider` status (`llm`, `image` endpoints) and `defaultFolder`. |
| `GET` | `/api/settings` | Same as `/api/status`. |
| `PUT` | `/api/settings` | Updates `defaultFolder` and/or `provider` endpoints (`llm`, `image`). Omitting `apiKey` preserves the stored key; `clearApiKey: true` resets it to `.env`. |
| `POST` | `/api/provider/models` | Probes `/models` (with `/v1/models` fallback) using saved settings or overrides. Returns `{ endpoint, total, imageModels, textModels, allModels }`. |
| `POST` | `/api/provider/test` | Runs a live connectivity check for `kind: "text" \| "image"`. |

## Quick Create & Prompt Enhance

| Method | Route | Description |
|---|---|---|
| `POST` | `/api/create` | Starts a single-node generation run (`prompt`, `images`, `aspect`, `size`, `quality`, `count`, `transparent`, `avoid`, `autoImprove`, `folder`). Returns `{ runId }`. |
| `POST` | `/api/remove-background` | Starts a transparent cut-out run for `asset`. Returns `{ runId }`. |
| `POST` | `/api/enhance` | Enhances `prompt` (with optional reference `images`) using the configured vision/text model. Returns `{ prompt }`. |

## Workflows

Node types: `kol` (**KOL Reference**, 1–3 photos), `product` (**Product Reference**, 1–5 photos), `image` (**Reference Image**), `promptPlan` (**Prompt Engine**), `generate` (**Image Generator**), `removeBackground` (**Cutout**), `video3d` (**3D Video**), `note` (**Note**).

Starter keys for `POST /api/workflows`: `social_set`, `video_3d`, `combine`, `cutout`, `blank`.

| Method | Route | Description |
|---|---|---|
| `GET` | `/api/workflows` | Lists saved workflows with node count, cover thumbnail, and last run summary. |
| `POST` | `/api/workflows` | Creates a workflow from `starter` or an explicit `graph`. |
| `GET` | `/api/workflows/{id}` | Returns the full workflow (`id`, `name`, `graph`, `folder`, `createdAt`, `updatedAt`). |
| `PUT` / `PATCH` | `/api/workflows/{id}` | Updates `name`, `graph`, and/or `folder`. |
| `DELETE` | `/api/workflows/{id}` | Deletes the workflow (`204`). |
| `POST` | `/api/workflows/{id}/duplicate` | Duplicates the workflow. |
| `GET` | `/api/workflows/{id}/export` | Exports JSON (`"format": "wiseai-studio.workflow"`, `version: 1`, `name`, `graph`, `folder`, `assets`). |
| `POST` | `/api/workflows/import` | Imports an exported workflow JSON (accepts legacy `"image-studio.workflow"`). |
| `POST` | `/api/workflows/{id}/run` | Validates slots/inputs and starts a workflow run. Returns `{ runId }`. |

## Runs & Events

| Method | Route | Description |
|---|---|---|
| `GET` | `/api/runs?limit=60` | Lists runs (newest first). `total`/`done` count output images/videos only. |
| `GET` | `/api/runs/{id}` | Returns run summary, graph snapshot, folder, and per-node states. |
| `POST` | `/api/runs/{id}/cancel` | Cancels an active run (`204`). |
| `POST` | `/api/runs/{id}/retry` | Reruns the graph (`fresh: false` reuses completed outputs; `fresh: true` regenerates everything). |
| `DELETE` | `/api/runs/{id}` | Deletes one run (`204`). Cancels first if active. |
| `DELETE` | `/api/runs` | Deletes all finished runs (`status NOT IN ('queued', 'running')`). Returns `{ deleted }`. |
| `GET` | `/api/events` | Server-Sent Events stream (`provider`, `run`, `node`, `preview`, `video3d` events). |

## Video Studio (`3D Studio Motion`)

Single style preset: **`editorial` (`3D Studio Motion`)**. Default frame rate: **`30 fps`**. Audio output: **`48 kHz` stereo AAC (`192k`, `-16 LUFS`)**.

| Method | Route | Description |
|---|---|---|
| `GET` | `/api/video3d/presets` | Returns the `editorial` preset, available local `voices` (10 KorvaTTS voices + `none`), `bgmOptions`, and runtime availability (`ttsAvailable`, `playwrightAvailable`, `ffmpegAvailable`). |
| `POST` | `/api/video3d/tts-preview` | Synthesizes a short live MP3 audition sample via local KorvaTTS (`{ voice, rate, text? }`). |
| `GET` | `/api/video3d` | Lists saved video projects (newest updated first). |
| `POST` | `/api/video3d` | Creates a new video project (`style: "editorial"`, `aspect`, `duration`, `fps` default `30`, `voice` default `"korva:hoang_nam"`, `voiceRate` default `"+0%"`, `bgm` default `"ambient"`, `hud: false`, `captions: false`). |
| `GET` | `/api/video3d/{id}` | Returns project details, storyboard `script` (each scene supports optional sanitized `svg`), audio settings, attached `assets`, and preview/video URLs. |
| `PATCH` | `/api/video3d/{id}` | Updates idea, style, aspect, duration, fps, voice, voiceRate, bgm, hud, assets, script, captions, or output folder. |
| `DELETE` | `/api/video3d/{id}` | Deletes a video project and its workspace (`204`). Pass `?delete_video=true` to also delete its rendered `.mp4`. |
| `POST` | `/api/video3d/{id}/script` | Auto-generates an editable storytelling storyboard (`hook`, `architecture`, `steps`, `compare`, `example`, `chart`, `proof`) including compact topic-matched animated `svg` illustrations (`max_tokens`: `9000` / `12000`). Fetches GitHub repo metadata + README when a URL is present. |
| `POST` | `/api/video3d/{id}/audio` | Uploads a custom MP3/WAV/M4A/AAC/OGG background music track (`bgm: "custom"`). |
| `POST` | `/api/video3d/{id}/generate` | Writes the light-mode workspace (`case/index.html`, `case/host.js`), validates in Playwright Chromium, and generates `first_frame.png` + `preview.png` contact sheet. |
| `POST` | `/api/video3d/{id}/render` | Synthesizes voiceover (SHA-256 disk-cached, single ephemeral `korva_worker` batch, live progress `4% → 18%`), generates SFX + BGM, encodes `30 fps` H.264 MP4 (`CRF 19`, 2 FFmpeg threads), muxes **`48 kHz` stereo AAC (`-16 LUFS`)**, and publishes `video3d` SSE events. |
| `GET` | `/api/video3d/{id}/scene/{file_path}` | Safely serves `case/*` and `assets/*` for the sandboxed iframe preview (`X-Frame-Options: SAMEORIGIN`). |

## Assets, Folders & Files

| Method | Route | Description |
|---|---|---|
| `POST` | `/api/assets/upload` | Multipart image upload (`files`). Returns array of asset metadata. |
| `POST` | `/api/assets/from-path` | Registers an existing image on disk as an asset. |
| `GET` | `/api/assets/{id}` | Returns asset metadata. |
| `GET` | `/api/fs?path=...` | Lists allowed directories for folder picking. |
| `POST` | `/api/fs/folder` | Creates a subfolder inside an allowed parent directory. |
| `GET` | `/api/folders` | Lists pinned and recently used folders. |
| `POST` | `/api/folders` | Pins or tracks a folder. |
| `PATCH` | `/api/folders/{id}` | Renames or pins/unpins a folder. |
| `DELETE` | `/api/folders/{id}` | Forgets a saved folder (`204`). |
| `GET` | `/api/folders/images` | Lists paginated images inside a folder. |
| `POST` | `/api/files/trash` | Moves a file into the 30-day trash. |
| `POST` | `/api/files/restore` | Restores a trashed file. |
| `GET` | `/api/files/info?path=...` | Returns stored PNG metadata. |
| `GET` | `/api/file?path=...` | Streams an image or MP4 file. |
| `GET` | `/api/thumb?path=...` | Streams a cached thumbnail. |
