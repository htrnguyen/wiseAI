# HTTP API Reference

Base URL: **`http://127.0.0.1:8989/api`**

Request and response types match `backend/app/api.py` and `frontend/src/lib/api.ts`.

## Status & Provider Settings

| Method | Route | Description |
|---|---|---|
| `GET` | `/api/status` | Returns masked `provider` status (`llm`, `image`, `video` endpoints, including `image.fallbackModel` / `imageFallbackModel` and `videoModel`) and `defaultFolder`. |
| `GET` | `/api/settings` | Same as `/api/status`. |
| `PUT` | `/api/settings` | Updates `defaultFolder` and/or `provider` endpoints (`llm`, `image`, `video`). The `video` endpoint stays isolated from `llm`/`image` `apiBase` and `apiKey` (supports async v2 gateways like `https://api.xah.io/v2` + `XAH_API_KEY`). Omitting `apiKey` preserves the stored key; `clearApiKey: true` resets it to `.env`. |
| `POST` | `/api/provider/models` | Probes `/models` (with `/v1/models` fallback, including origin `/v1/models` when `apiBase` ends with `/v2`) using saved settings or overrides. Returns `{ endpoint, total, imageModels, videoModels, textModels, allModels }`. |
| `POST` | `/api/provider/test` | Runs a connectivity check for `kind: "text" \| "image" \| "video"`. For `video`, probes `/models` (or reachability) and never submits a billable video job. |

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
| `GET` / `POST` | `/api/prompts` | Searches (`q`, `collection`, `category`, `topic`, `mediaType`, `sourceId`, `favorite`, `hasImage`, `limit`) and returns items (favorites + curated commercial packs + visual previews first, each with `collections`), `collections` counts (`affiliate`, `sales`, `content`, `review`, `beauty`, `fashion`, `lifestyle` scoped to `mediaType`), `topics`, `visualTotal`, and `sync` settings; `POST` creates a saved raw prompt template (`prompt_templates`, including categories `affiliate`, `sales`, `content`, `review`, optional `previewUrl`, `mediaType`, `mediaUrl`, `topic`, `externalUrl`). |
| `GET` / `PUT` | `/api/prompts/settings` | Reads or updates daily auto-sync settings (`autoSync`, `intervalHours` `1..168`, `lastAutoSyncAt`, `lastSummary`). |
| `POST` | `/api/prompts/sync-all` | Synchronizes all enabled visual/public prompt sources concurrently (plus MCP sources with a configured default tool), records `lastAutoSyncAt`, and publishes an SSE `prompts` event. |
| `PATCH` / `DELETE` | `/api/prompts/{id}` | Updates title/prompt/category/favorite or deletes a prompt template. |
| `GET` / `POST` | `/api/prompts/sources` | Lists (masked `hasToken`) or adds external sources (`github_json`, `huggingface`, `custom_json`, `civitai`, `prompthub_public`, `mcp`). Defaults include **MuseAIGen Gallery**, **GPT-Image-2 JSONL**, **AIGC-Hackers**, **Civitai SFW**, **PromptHub.xin Public Image Gallery**, and **Civitai MCP**. |
| `DELETE` | `/api/prompts/sources/{id}` | Deletes a non-builtin source and its non-favorite cached prompts. |
| `POST` | `/api/prompts/sources/{id}/sync` | Fetches and normalizes GitHub JSON/JSONL, Hugging Face Datasets, Civitai SFW API, or remote MCP prompts. PromptHub.xin uses its public image API (up to 60 published, non-private image posts per sync; one-second spacing between pages), keeps the source author/detail URL, and hotlinks only `static.prompthub.xin` thumbnails. Favorites are preserved. |
| `POST` | `/api/prompts/mcp/tools` | Probes a remote Streamable HTTP MCP server (`tools/list`). |
| `POST` | `/api/prompts/remix` | Adapts a raw prompt template to the user's customization request and attached product/KOL images using the configured LLM endpoint. |
| `POST` | `/mcp` | WiseAI Studio's local Streamable HTTP MCP Server (`initialize`, `tools/list`, `tools/call`: `wiseai_search_prompts`, `wiseai_save_prompt`, `wiseai_social_copy`, `wiseai_create_image`, `wiseai_get_run`). |

## Workflows

Node types (13 total): `kol` (**KOL**, 1–3 photos), `product` (**Sản phẩm**, 1–5 photos), `image` (**Ảnh mẫu**), `promptPlan` (**Kế hoạch Prompt**), `generate` (**Tạo ảnh**), `removeBackground` (**Tách nền**), `video` (**Tạo video**), `extractFrame` (**Lấy ảnh khung** — FFmpeg), `stitchVideo` (**Ghép video** — FFmpeg), `bannerOverlay` (**Banner & Chữ** — Pillow), `resizeCrop` (**Đa kích cỡ** — Pillow), `socialCopy` (**Caption MXH** — LLM), `note` (**Ghi chú**).

Starter keys for `POST /api/workflows`: `ecommerce_kit`, `video_story`, `social_set`, `video_reel`, `cutout`, `combine`, `blank`.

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
| `POST` | `/api/workflows/{id}/run` | Validates slots/inputs and starts a workflow run. Accepts optional `{ fromNodeId, reuseFromRunId }` to re-run from one node downstream while reusing completed upstream outputs from a prior run. Returns `{ runId }`. |

## Runs & Events

| Method | Route | Description |
|---|---|---|
| `GET` | `/api/runs?limit=60` | Lists runs (newest first). `total`/`done` count output images/videos only. `create` runs also expose `threadId`, `parentRunId`, `editFromAssetId`, and `userMessage` for chatbot thread grouping. |
| `GET` | `/api/runs/{id}` | Returns run summary, graph snapshot, folder, and per-node states. |
| `POST` | `/api/runs/{id}/cancel` | Cancels an active run (`204`). |
| `POST` | `/api/runs/{id}/retry` | Reruns the graph (`fresh: false` reuses completed outputs; `fresh: true` regenerates everything). |
| `DELETE` | `/api/runs/{id}` | Deletes one run (`204`). Cancels first if active. |
| `DELETE` | `/api/runs` | Deletes all finished runs (`status NOT IN ('queued', 'running')`). Returns `{ deleted }`. |
| `GET` | `/api/events` | Server-Sent Events stream (`provider`, `run`, `node`, `preview`, `folder`, `video_job`, `prompts` events). |

## Video Studio (Google Flow AI Video API)

Connects to an async Video Task API v2 gateway (compatible with `https://api.xah.io/v2`: `POST /video_generation`, `GET /query/video_generation/{id}`, `GET /video_generation/{id}/content`, `DELETE /video_generation/{id}`). Gateways configured with `/v1` automatically fall back to `/v2` on HTTP 404/405, and `GET /video_generation/{id}/content` is used as a download fallback when a completed job omits an explicit `video_url`. Configured via the **API → Video** tab or `STUDIO_VIDEO_API_BASE` + `STUDIO_VIDEO_API_KEY` (or `XAH_API_KEY`) + `STUDIO_VIDEO_MODEL`. Supported ratios: **`9:16`, `3:4`, `4:5`, `1:1`, `4:3`, `16:9`**.

| Method | Route | Description |
|---|---|---|
| `GET` | `/api/videos/projects` | Lists video projects with `clipCount`, `coverUrl`, `timeline`, and `exportUrl`. |
| `POST` | `/api/videos/projects` | Creates a project (`{ name?, ratio?: "16:9", folder? }`). |
| `GET` | `/api/videos/projects/{id}` | Returns one video project. |
| `PATCH` | `/api/videos/projects/{id}` | Updates `name`, `ratio`, `timeline` (ordered clip IDs, max 60), or `folder`. |
| `DELETE` | `/api/videos/projects/{id}` | Deletes a project (`204`). Pass `?delete_videos=true` to also delete its MP4 clips. |
| `POST` | `/api/videos/projects/{id}/export` | Normalizes and concatenates all local MP4 clips on `timeline` via FFmpeg into one H.264/AAC `+faststart` MP4 sequence, registers a `"video"` asset, and updates `exportUrl`. |
| `POST` | `/api/videos/enhance-prompt` | Expands a brief video idea into a director-ready prompt using the configured LLM/vision endpoint (`{ prompt, mode?, cameraMotion?, ratio?, duration?, images? }`). |
| `GET` | `/api/videos` | Lists AI video generation jobs (newest first; optional `?project_id=&limit=80`). |
| `POST` | `/api/videos/generate` | Submits `{ prompt, mode?: "text" \| "frames" \| "ingredients", cameraMotion?, duration?: 8, ratio?: "16:9", model?, images?: string[], projectId?, sourceJobId?, folder? }` (`images` accepts up to 3 asset IDs). Keeps the raw prompt in DB while appending the camera cue when sending upstream; polls every 3s, downloads MP4, extracts a thumbnail via FFmpeg, registers a `"video"` asset, and publishes `video_job` SSE events. |
| `GET` | `/api/videos/{id}` | Returns job details. Pass `?refresh=true` to force an immediate upstream status poll when active. |
| `PATCH` | `/api/videos/{id}` | Updates `favorite` and/or `projectId`, publishing a `video_job` SSE event. |
| `POST` | `/api/videos/{id}/extract-frame` | Extracts the `"last"` (default) or `"first"` frame of a completed local MP4 via FFmpeg, registers it as a PNG asset (`Asset`), and returns it for **Extend** (`Nối tiếp`) or **Save Frame**. |
| `POST` | `/api/videos/{id}/poll` | Runs one immediate upstream poll and downloads the MP4 if `succeeded`. |
| `POST` | `/api/videos/{id}/cancel` | Cancels local polling, best-effort calls `DELETE /video_generation/{remoteJobId}`, marks job `canceled`, and publishes `video_job`. |
| `DELETE` | `/api/videos/{id}` | Removes the job from all project timelines and deletes the job record (`204`). Pass `?delete_video=true` to also delete its local `.mp4`. |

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
