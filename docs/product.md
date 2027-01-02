# Product Guide

## Navigation Rail

Lazy-loaded screens show a centered loading indicator while their code chunk loads instead of a blank workspace.

- **Tạo ảnh** (`/`) — Canvas-first AI Image Studio with a floating frosted command dock, single-button visual popovers (ratio/size/quality/count/advanced), gallery/iPhone/Web views, collapsible **Caption MXH** drawer, and 1-click **Tạo video →** handoff.
- **Quy trình** (`/workflows`) — Commercial automation DAG pipelines with **Sơ đồ (Canvas)** & **Chạy nhanh (Form Mode)**, single-node cached re-run (`Chạy từ đây`), and 13 node types including **Banner & Chữ**, **Đa kích cỡ**, **Lấy ảnh khung**, **Ghép video**, and **Caption MXH**.
- **Video** (`/video`) — AI Video Studio backed by your configured async Video Generation API (compatible with `XAH.io v2` / `Veo 3.1`): Projects, **Danh sách** & **Ghép cảnh**, **Màn hình** / **Điện thoại** previews (`TikTok` / `Reels` / `Shorts` + safe zone), **Văn bản / Ảnh đầu–cuối / Ảnh tham chiếu** to Video, **Chuyển động camera**, **Tối ưu mô tả / Rút gọn AI**, **Batch ×1/×2**, **Nối cảnh tiếp (`Lấy ảnh cuối`)**, Favorites, and FFmpeg MP4 sequence export. (`/video3d/*` redirects to `/video`.)
- **Hoạt động** (`/activity`) — Active and recent runs with live SSE progress.
- **Thư viện** (`/library`) — Browse generated PNGs/MP4s, inspect metadata, send images back to **Tạo ảnh** or **Video**, or soft-delete into 30-day Trash.
- **API** (bottom-left status dot) — Opens the **API Provider Settings** modal with 3 independent endpoint tabs (**LLM**, **Image**, **Video**).

## API Provider Settings (`LLM · Image · Video`)

Each tab configures its own **Provider mode**, **API Base URL**, **API Key**, and **Model ID** independently, with 1-click **Copy URL & Key** between tabs when sharing a gateway:

- **LLM** — Text/vision model for **Improve**, **Prompt Engine**, **Video Studio** scripts, and automatic safety audits.
- **Image** — Image generation model, optional edit model, optional **Fallback model** (automatically retried when the primary image model fails on non-authentication errors), **Multi-image edit** toggle, and **Parallel tasks** (`1–12`).
- **Video** — Isolated async Video Task API v2 endpoint (`POST /video_generation`, `GET /query/video_generation/{id}`, `DELETE /video_generation/{id}`), including a 1-click **XAH.io v2 · Veo 3.1** preset. Testing connectivity probes `/models` (or reachability) and never submits a billable job.

All API keys are stored locally in SQLite and never sent back to the browser in plaintext.

## Tạo ảnh (2-Pane AI Image Chatbot Studio)

Uses Knowns UI `ink` monochrome studio tokens (`data-kn-style="ink"`) with Dark Graphite and Neutral Light themes:

- **Left Chat Pane (`396–436px`)**:
  - **44px Thread Header**: **Thread Picker** popover (recent threads with cover thumbnail, turn count, image count, and relative time), **`Mẫu`** (full-screen **Visual Prompt Hub** organized around commercial goal pills — *Affiliate & KOC*, *Bán hàng & Ads*, *Làm Content*, *Review & Unboxing*, *Mỹ phẩm*, *Thời trang*, *Gia dụng & F&B*, *Yêu thích*, *Của tôi* — plus a secondary compact topic strip for *Selfie Vlog*, *Thời trang*, *POV*, *Retro*, etc.; ships with **52 curated Vietnamese-titled built-in Image & Video templates** alongside 600+ auto-classified synced visual previews from MuseAIGen / GitHub GPT-Image-2 / AIGC-Hackers / Civitai SFW / **PromptHub.xin**, hover video preview, curated-pack-first ordering on commercial tabs, split detail inspector, 1-click **`Cập nhật ngay`**, **daily 24h auto-sync** toggle, remote MCP client, **`Sang Video`**, and 1-click **Remix**), and **`+ Mới`** button for a blank session. The same visual Prompt Hub is also accessible from the **Video** page topbar (`Kho mẫu`).
  - **Conversational Stream**: User bubbles (with `↩ Sửa ảnh` badge, input thumbnails, 4-line clamp / `Xem thêm` toggle for long prompts, and **`Lưu mẫu`** action) paired with studio reply cards numbered `#1`, `#2`, `#3`… featuring **`Sửa tiếp`**, **`Khoanh lỗi`**, **`Tải xuống`**, and inline error cards (`Thử lại`, `Sửa prompt`, `Nhật ký`).
  - **Pinned Composer**: Auto-locked **`Đang sửa Ảnh #N`** bar (with **`AI`** smart-edit toggle using `pe_i2i.txt`, **`Khoanh`** brush modal using `MarkArea`, and `×` to start a fresh image), quick-edit chips (`Sửa lỗi chi tiết`, `Sửa chữ trong ảnh`, `Đổi ánh sáng`, `Thay nền`, `Chỉnh màu sắc`), inline `ImageStrip` when adding references, `Enter` to send (`Shift+Enter` newline), and a single-row compact toolbar (`+ Ảnh`, Aspect Ratio popover, `1K/2K` & quality popover, `×1–×4`, Advanced `Avoid` + `FolderPicker`, **Tối ưu**, and **Sửa** / **Tạo**).
- **Right Preview Stage (`flex: 1`)**:
  - **44px Stage Header**: Aligned hairline across both columns with `Khung ảnh | iPhone | Web`, contextual platform pills (`Facebook | Instagram | Threads` + `Cắt Feed`), **`So sánh`** (side-by-side **Trước / Sau** for edited images), lightbox/download, **Caption MXH Studio Pro** drawer (Tone, Length, CTA/Goal, **Tạo 3 phương án A/B/C**, live iPhone preview sync, and SQLite persistence per thread), and **Tạo video →** handoff.
  - **Responsive (`< 1024px`)**: Collapses to a single `44px` `Chat | Xem trước` switcher while keeping both panes mounted so drafts and active runs survive resizes.

## Workflows (Commercial Automation Studio)

Dual-mode creative automation workbench supporting **`Sơ đồ` (Canvas)** and **`Chạy nhanh` (Form Mode)** with **partial cached re-run** (`Chạy từ đây`, reusing upstream completed node outputs without re-calling paid APIs).

- **Input nodes**: **KOL** (1–3 photos), **Sản phẩm** (1–5 photos), **Ảnh mẫu** (single image + Mark area).
- **AI Generation nodes**: **Kế hoạch Prompt** (`promptPlan`), **Tạo ảnh** (`generate`), **Tách nền** (`removeBackground`), **Tạo video** (`video`).
- **Commercial Post-Production & Copy nodes (local Pillow / FFmpeg / LLM)**:
  - **Lấy ảnh khung (`extractFrame`)**: extracts first or last PNG frame from an upstream video via FFmpeg for seamless multi-scene chaining.
  - **Ghép video (`stitchVideo`)**: normalizes and concatenates multiple video clips into one H.264/AAC MP4.
  - **Banner & Chữ (`bannerOverlay`)**: composites Vietnamese-ready headline, subtext, badge, CTA pill, brand tag, and optional PNG logo across 4 themes (`Tối`, `Sáng`, `Sale`, `Sang`).
  - **Đa kích cỡ (`resizeCrop`)**: exports 1 image across up to 6 ratios (`1:1`, `4:5`, `16:9`, `9:16`, `3:4`, `4:3`) with smart face-aware crop or blurred ambient contain.
  - **Caption MXH (`socialCopy`)**: generates platform-specific hooks, caption, CTA, and hashtags (`TikTok`, `Facebook`, `Instagram`, `Threads`, `Shopee`) with 1-click Copy.
- **Commercial Starters**: **Bộ ảnh E-commerce (Banner + Đa kích cỡ)** (`ecommerce_kit`), **Video Quảng cáo 16s (2 cảnh nối tiếp)** (`video_story`), **Chiến dịch Social (KOL + Sản phẩm)** (`social_set`), **Video Reel Nhanh (8s)** (`video_reel`), **Tách nền & Đặt bối cảnh** (`cutout`), and **Quy trình trống** (`blank`).
- **Topological Auto-Layout & Export/Import**: automatically arranges multi-stage pipelines into depth columns, and saves/restores complete workflow JSON graphs.

## Video Studio (Google Flow style at `/video`)

Single-header AI video workbench designed around the Google Flow workflow:

- **Unified `48px` Header**: **Project Picker** popover (switch projects, `+ Dự án mới`, rename, delete with optional MP4 cleanup), view switch (`Danh sách` | `Ghép cảnh`), stage preview (`Màn hình` | `Điện thoại` with `TikTok` / `Reels` / `Shorts` + safe zone popover), Favorites filter (`Star`), **`Kho mẫu`** (opens Visual Prompt Hub filtered to `video`), Video API status pill (opens **API → Video**), and **`Xuất video ghép`** (FFmpeg stitch in Ghép cảnh).
- **Danh sách View**: Active Màn hình / Điện thoại stage with **Action Bar** (`Ghép cảnh` / `Đã ghép`, **`Nối cảnh tiếp`** extracts the last frame into **Ảnh đầu–cuối → Ảnh đầu**, **`Lấy ảnh cuối`**, favorite, reuse, `Tải MP4`, delete) above a responsive **Video Grid** (hover silent preview when motion allowed, live SSE progress overlays with `Kiểm tra` / `Hủy`, starter chips on empty state).
- **Ghép cảnh View**: Sequential player (`onEnded` advances automatically, Play/Pause, `Cảnh X / N`, total duration) and horizontal **Storyboard Strip** (reorder left/right, **`Nối cảnh tiếp`**, remove, **`Thêm video`**, and **FFmpeg Sequence Export** to a single MP4).
- **Floating Bottom Composer**:
  - **Mode Tabs**: **`Văn bản`**, **`Ảnh đầu–cuối`** (Start Frame + optional End Frame + swap), **`Ảnh tham chiếu`** (up to 3 ordered reference images).
  - **AI Prompt Tools (`Tối ưu mô tả` / `Rút gọn AI`)**: expands short ideas or condenses long prompts (`> 3.800 ký tự`) using your LLM/vision endpoint and attached frames, with character counter, expand/collapse, and clear controls in the composer header.
  - **Parameter Bar**: 6-ratio visual aspect picker, **Camera Control** popover (`Tự động`, `Giữ cố định`, `Tiến lại gần`, `Lùi ra xa`, `Quay sang trái/phải`, `Ngẩng lên trên`, `Xoay quanh chủ thể`, `Đi theo chủ thể`, `Quay cầm tay`), duration pills (`5s / 8s / 10s`), batch toggle (`×1 / ×2`), and settings popover (model override, save folder, API Video shortcut).

## Activity & Run View

- Track active and recent runs with live progress and clear error details.
- Click **Clear finished** to remove completed/failed/canceled runs without touching active work.
- Click **View prompts** inside a Run View to inspect and copy all generated prompts.

## Library

Browse `./outputs` and any pinned folder, inspect PNG metadata, download images/videos, send images back to **Create**, or soft-delete into 30-day Trash.

## Keyboard Shortcuts

- `Ctrl+Enter` / `⌘Enter` — Run **Create** or current workflow (`Enter` submits in **Video Studio**)
- `Ctrl+Z` / `⌘Z` — Undo in Workflow Editor
- `Ctrl+Y` / `⇧⌘Z` — Redo in Workflow Editor
- `Ctrl+D` / `⌘D` — Duplicate selected nodes
- `Ctrl+A` / `⌘A` — Select all nodes
- `Delete` / `Backspace` — Delete selected nodes or edges
- `Space + Drag` — Pan workflow canvas
