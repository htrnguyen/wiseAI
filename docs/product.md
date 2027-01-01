# Product Guide

## Navigation Rail

Lazy-loaded screens show a centered loading indicator while their code chunk loads instead of a blank workspace.

- **Tạo ảnh** (`/`) — Canvas-first AI Image Studio with a floating frosted command dock, single-button visual popovers (ratio/size/quality/count/advanced), gallery/iPhone/Web views, collapsible **Caption MXH** drawer, and 1-click **Tạo video →** handoff.
- **Quy trình** (`/workflows`) — Node-based DAG pipelines for batch social-media sets and automated video reels.
- **Video** (`/video3d`) — Single-header Video Studio + proportional NLE timeline supporting both **`Ảnh → Motion`** (`photo_motion`) and **`3D Explainer`** (`editorial`), single-button aspect/audio/voice/export popovers, **`Clip` / `iPhone` / `Song song`**, **`Safe zone`**, and free local **KorvaTTS**.
- **Hoạt động** (`/activity`) — Active and recent runs with live SSE progress.
- **Thư viện** (`/library`) — Browse generated PNGs/MP4s, inspect metadata, send images back to **Tạo ảnh** or **Video**, or soft-delete into 30-day Trash.
- **API** (bottom-left status dot) — Opens the **API Provider Settings** modal with 2 independent endpoint tabs (**LLM**, **Image**).

## API Provider Settings (`LLM · Image`)

Each tab configures its own **Provider mode**, **API Base URL**, **API Key**, and **Model ID** independently, with 1-click **Copy URL & Key** between tabs when sharing a gateway:

- **LLM** — Text/vision model for **Improve**, **Prompt Engine**, **Video Studio** scripts, and automatic safety audits.
- **Image** — Image generation model, optional edit model, optional **Fallback model** (automatically retried when the primary image model fails on non-authentication errors), **Multi-image edit** toggle, and **Parallel tasks** (`1–12`).

Voiceover runs 100% locally via **KorvaTTS** with zero API keys required. All API keys are stored locally in SQLite and never sent back to the browser in plaintext.

## Tạo ảnh (2-Pane AI Image Chatbot Studio)

Uses Knowns UI `ink` monochrome studio tokens (`data-kn-style="ink"`) with Dark Graphite and Neutral Light themes:

- **Left Chat Pane (`396–436px`)**:
  - **44px Thread Header**: **Thread Picker** popover (recent threads with cover thumbnail, turn count, image count, and relative time), **`Mẫu`** (full-screen MuseAIGen-style **Visual Prompt Hub** gallery with image/video previews, topic pills like *Selfie Vlog*, *Thời trang & Cận cảnh*, *Boyfriend POV*, hover video preview, split detail inspector, 1-click **`Cập nhật ngay`**, **daily 24h auto-sync** toggle, built-in templates, MuseAIGen / GitHub GPT-Image-2 / AIGC-Hackers / Civitai SFW feeds, remote MCP client, **`Mở sang Video →`**, and 1-click **Remix**), and **`+ Mới`** button for a blank session. The same visual Prompt Hub is also accessible from the **Video** page topbar (`Mẫu`) and starter bar.
  - **Conversational Stream**: User bubbles (with `↩ Sửa ảnh` badge, input thumbnails, 4-line clamp / `Xem thêm` toggle for long prompts, and **`Lưu mẫu`** action) paired with studio reply cards numbered `#1`, `#2`, `#3`… featuring **`Sửa tiếp`**, **`Khoanh lỗi`**, **`Tải xuống`**, and inline error cards (`Thử lại`, `Sửa prompt`, `Nhật ký`).
  - **Pinned Composer**: Auto-locked **`Đang sửa Ảnh #N`** bar (with **`AI`** smart-edit toggle using `pe_i2i.txt`, **`Khoanh`** brush modal using `MarkArea`, and `×` to start a fresh image), quick-edit chips (`Sửa lỗi chi tiết`, `Sửa chữ trong ảnh`, `Đổi ánh sáng`, `Thay nền`, `Chỉnh màu sắc`), inline `ImageStrip` when adding references, `Enter` to send (`Shift+Enter` newline), and a single-row compact toolbar (`+ Ảnh`, Aspect Ratio popover, `1K/2K` & quality popover, `×1–×4`, Advanced `Avoid` + `FolderPicker`, **Tối ưu**, and **Sửa** / **Tạo**).
- **Right Preview Stage (`flex: 1`)**:
  - **44px Stage Header**: Aligned hairline across both columns with `Khung ảnh | iPhone | Web`, contextual platform pills (`Facebook | Instagram | Threads` + `Cắt Feed`), **`So sánh`** (side-by-side **Trước / Sau** for edited images), lightbox/download, **Caption MXH Studio Pro** drawer (Tone, Length, CTA/Goal, **Tạo 3 phương án A/B/C**, live iPhone preview sync, and SQLite persistence per thread), and **Tạo video →** handoff.
  - **Responsive (`< 1024px`)**: Collapses to a single `44px` `Chat | Xem trước` switcher while keeping both panes mounted so drafts and active runs survive resizes.

## Workflows

Build reusable DAG pipelines with **KOL Reference** (1–3 photos), **Product Reference** (1–5 photos), **Reference Image**, **Prompt Engine**, **Image Generator**, **Cutout**, **3D Video**, and **Note** nodes.

- **Social Campaign (`KOL + Product`)** starter generates **1 Banner (`16:9`) + 4 Square (`1:1`)** posts while preserving KOL identity and product packaging across all shots.
- **Prompt Engine** preserves your original prompt structure, adapts framing per output slot, and forwards connected KOL/Product references implicitly to downstream generators.
- **Export / Import** saves and restores complete workflow JSON graphs.

## Video Studio (`Ảnh → Motion` & `3D Explainer`)

Single-header studio workbench + proportional NLE timeline with two side-by-side modes:

- **Unified `48px` Header**: Project picker popover (`+ Dự án mới` / delete), mode switch (`Ảnh → Motion` | `3D Explainer`), stage view (`Clip` | `iPhone` | `Song song`), platform overlay popover (`TikTok` / `Reels` / `Shorts` + `Safe zone`), Inspector toggle, `Tải MP4`, and monochrome **Xuất MP4**.
- **Left Panel (`Phân cảnh` | `Ý tưởng & Ảnh`)**: Product reference locker (`Khóa`, up to 8 images), brief composer + starter chips + **Tạo kịch bản**, and storyboard scene list (`+ Thêm cảnh` / `Tạo ảnh thiếu`).
- **Collapsible Scene Inspector**: Scene preview with overlaid **Tạo ảnh cảnh** button, `$0` product photo swatches, **single-button Camera & Transition popover** (`Push-in`, `Orbit`, `Handheld`, `Parallax` + `Fade`/`Zoom`/`Slide`/`Cut`), image prompt, caption, MC voiceover, CTA label, and expandable timing pill.
- **NLE Timeline Dock**: Play/Pause, timecode scrubber, **single-button global capsules** (Aspect 6-ratio visual grid, KorvaTTS 10-voice popover with inline ▶ audition + speed + BGM/MP3 upload, Advanced export popover for duration/`24`/`30 fps`/HUD/SRT/folder), **Dựng preview**, proportional clip blocks, and waveform audio lane.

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
