# HTTP API Reference

Base URL: **`http://127.0.0.1:8989/api`**

Request and response types match `backend/app/api.py` and `frontend/src/lib/api.ts`.

## Status & Provider Settings

| Method | Route | Description |
|---|---|---|
| `GET` | `/api/status` | Returns masked `provider` status (`llm`, `image` endpoints, including `image.fallbackModel` / `imageFallbackModel`) and `defaultFolder`. |
| `GET` | `/api/settings` | Same as `/api/status`. |
| `PUT` | `/api/settings` | Updates `defaultFolder` and/or `provider` endpoints (`llm`, `image`, including optional `image.fallbackModel` / `imageFallbackModel` used automatically when the primary image model fails on non-auth errors). Omitting `apiKey` preserves the stored key; `clearApiKey: true` resets it to `.env`. |
| `POST` | `/api/provider/models` | Probes `/models` (with `/v1/models` fallback) using saved settings or overrides. Returns `{ endpoint, total, imageModels, textModels, allModels }`. |
| `POST` | `/api/provider/test` | Runs a live connectivity check for `kind: "text" \| "image"`. |

## Quick Create & Prompt Enhance

| Method | Route | Description |
|---|---|---|
| `POST` | `/api/create` | Starts a single-node generation or conversational edit run (`prompt`, `images`, `aspect`, `size`, `quality`, `count`, `transparent`, `avoid`, `autoImprove`, `folder`, plus optional `threadId`, `parentRunId`, `editFromAssetId`, `smartEdit` to edit a previous output in-thread with optional `pe_i2i.txt` enhancement). When `editFromAssetId` is set, that image is pinned as `in1` (`CURRENT IMAGE`). Returns `{ runId, threadId }`. |
| `POST` | `/api/remove-background` | Starts a transparent cut-out run for `asset`. Returns `{ runId }`. |
| `POST` | `/api/enhance` | Enhances `prompt` (with optional reference `images`) using the configured vision/text model. Returns `{ prompt }`. |
| `POST` | `/api/social-copy` | Generates/refines ready-to-post social caption(s) (`prompt`, `caption?`, `platform`: `"facebook" \| "instagram" \| "threads"`, `tone?`, `length?`: `"short" \| "medium" \| "long"`, `goal?`, `variants?`: `1–3`, `images?`). Returns `{ caption, variants }`. |
| `GET` / `PUT` | `/api/threads/{threadId}/caption` | Reads or persists the active Social Caption Studio state (`platform`, `tone`, `length`, `goal`, `caption`, `variants`) per chat thread in SQLite. |

## Prompt Hub & MCP (`Streamable HTTP`)

| Method | Route | Description |
|---|---|---|
| `GET` / `POST` | `/api/prompts` | Searches (`q`, `category`, `topic`, `mediaType`, `sourceId`, `favorite`, `hasImage`, `limit`) and returns items (favorites + visual previews first), `topics`, `visualTotal`, and `sync` settings; `POST` creates a saved raw prompt template (`prompt_templates`, including optional `previewUrl`, `mediaType`, `mediaUrl`, `topic`, `externalUrl`). |
| `GET` / `PUT` | `/api/prompts/settings` | Reads or updates daily auto-sync settings (`autoSync`, `intervalHours` `1..168`, `lastAutoSyncAt`, `lastSummary`). |
| `POST` | `/api/prompts/sync-all` | Synchronizes all enabled visual/public prompt sources concurrently (plus MCP sources with a configured default tool), records `lastAutoSyncAt`, and publishes an SSE `prompts` event. |
| `PATCH` / `DELETE` | `/api/prompts/{id}` | Updates title/prompt/category/favorite or deletes a prompt template. |
| `GET` / `POST` | `/api/prompts/sources` | Lists (masked `hasToken`) or adds external sources (`github_json`, `huggingface`, `custom_json`, `civitai`, `mcp`). Default sources include **MuseAIGen Gallery** (`awesome-muse-prompts`), **GPT-Image-2 JSONL**, **AIGC-Hackers**, **Civitai SFW (`withMeta=true`)**, and **Civitai MCP**. |
| `DELETE` | `/api/prompts/sources/{id}` | Deletes a non-builtin source and its non-favorite cached prompts. |
| `POST` | `/api/prompts/sources/{id}/sync` | Fetches and normalizes raw prompts + visual previews from GitHub JSON/JSONL, Hugging Face Datasets, Civitai SFW API (`withMeta=true`, resized `/width=520/` thumbnails, multi-page collection), or remote MCP tools while preserving user favorites. |
| `POST` | `/api/prompts/mcp/tools` | Probes a remote Streamable HTTP MCP server (`tools/list`). |
| `POST` | `/api/prompts/remix` | Adapts a raw prompt template to the user's customization request and attached product/KOL images using the configured LLM endpoint. |
| `POST` | `/mcp` | WiseAI Studio's local Streamable HTTP MCP Server (`initialize`, `tools/list`, `tools/call`: `wiseai_search_prompts`, `wiseai_save_prompt`, `wiseai_social_copy`, `wiseai_create_image`, `wiseai_get_run`). |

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
| `GET` | `/api/runs?limit=60` | Lists runs (newest first). `total`/`done` count output images/videos only. `create` runs also expose `threadId`, `parentRunId`, `editFromAssetId`, and `userMessage` for chatbot thread grouping. |
| `GET` | `/api/runs/{id}` | Returns run summary, graph snapshot, folder, and per-node states. |
| `POST` | `/api/runs/{id}/cancel` | Cancels an active run (`204`). |
| `POST` | `/api/runs/{id}/retry` | Reruns the graph (`fresh: false` reuses completed outputs; `fresh: true` regenerates everything). |
| `DELETE` | `/api/runs/{id}` | Deletes one run (`204`). Cancels first if active. |
| `DELETE` | `/api/runs` | Deletes all finished runs (`status NOT IN ('queued', 'running')`). Returns `{ deleted }`. |
| `GET` | `/api/events` | Server-Sent Events stream (`provider`, `run`, `node`, `preview`, `video3d` events). |

## Video Studio (`Ảnh → Motion` & `3D Explainer`)

Two style presets: **`editorial` (`3D Explainer` — pure-code 3D Studio Motion + topic SVGs + Stickman narrator)** and **`photo_motion` (`Ảnh → Motion` — real product/scene photos animated with 30fps Canvas camera choreography, transitions, captions, and CTA)**. Supported aspect ratios (6 even-dimension presets): **`9:16`, `3:4`, `4:5`, `1:1`, `4:3`, `16:9`**. Default frame rate: **`30 fps`**. Audio output: **`48 kHz` stereo AAC (`192k`, `-16 LUFS`)**.

| Method | Route | Description |
|---|---|---|
| `GET` | `/api/video3d/presets` | Returns `["editorial", "photo_motion"]` presets, available local `voices` (10 KorvaTTS voices + `none`), `bgmOptions`, and runtime availability (`ttsAvailable`, `playwrightAvailable`, `ffmpegAvailable`). |
| `POST` | `/api/video3d/tts-preview` | Synthesizes a short live MP3 audition sample via local KorvaTTS (`{ voice, rate, text? }`). |
| `GET` | `/api/video3d` | Lists saved video projects (newest updated first). |
| `POST` | `/api/video3d` | Creates a new video project (`style`: `"editorial" \| "photo_motion"`, `aspect`: 6 ratios, `duration`, `fps` default `30`, `voice` default `"korva:hoang_nam"`, `voiceRate` default `"+0%"`, `bgm` default `"ambient"`, `hud`, `captions`). |
| `GET` | `/api/video3d/{id}` | Returns project details, storyboard `script` (with optional `svg` for `editorial` or `sceneRole`, `imageAssetId`, `imageUrl`, `imageThumbUrl`, `imagePrompt`, `cameraMotion`, `transition`, `ctaText` for `photo_motion`), audio settings, attached `assets`, and preview/video URLs. |
| `PATCH` | `/api/video3d/{id}` | Updates idea, style, aspect, duration, fps, voice, voiceRate, bgm, hud, assets, script, captions, or output folder. |
| `DELETE` | `/api/video3d/{id}` | Deletes a video project and its workspace (`204`). Pass `?delete_video=true` to also delete its rendered `.mp4`. |
| `POST` | `/api/video3d/{id}/script` | Auto-generates an editable storyboard matched to `style` (`editorial`: documentary MC + animated `svg`; `photo_motion`: `hook` → `demo` → `proof` → `cta` with `imagePrompt`, `cameraMotion`, `transition`, `ctaText`). Fetches GitHub repo metadata + README when a URL is present in `editorial` mode. |
| `POST` | `/api/video3d/{id}/scenes/{scene_index}/image` | Assigns an existing `assetId` (`$0`) or generates a new image for 1-based `scene_index` using the Image provider and attached product reference photos. Publishes `video3d` SSE update. |
| `POST` | `/api/video3d/{id}/scene-images` | Batch-generates scene images (`{ onlyMissing?: true, size?: "1k" \| "2k", quality?: "fast" \| "standard" \| "best" }`), publishing SSE updates per completed scene. |
| `POST` | `/api/video3d/{id}/audio` | Uploads a custom MP3/WAV/M4A/AAC/OGG background music track (`bgm: "custom"`). |
| `POST` | `/api/video3d/{id}/generate` | Writes the mode-appropriate workspace (`case/index.html`, `case/host.js`, `assets/*`), validates in Playwright Chromium, and generates `first_frame.png` + `preview.png` contact sheet. |
| `POST` | `/api/video3d/{id}/render` | Checks `case/index.html` + `case/host.js`, synthesizes voiceover (SHA-256 disk-cached, ephemeral `korva_worker` batch), generates SFX + BGM, encodes `30 fps` H.264 MP4 (`CRF 19`, 2 FFmpeg threads), muxes **`48 kHz` stereo AAC (`-16 LUFS`)**, and publishes `video3d` SSE events. |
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
