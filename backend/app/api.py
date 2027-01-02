"""HTTP API. Shapes match frontend/src/lib/api.ts."""

import asyncio
import hashlib
import json
import re
import time
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from . import config, db, files, prompt_hub, starters, video_media
from .events import broker
from .executor import GraphError, asset_json, executor
from .provider import ProviderError, ProviderMode, provider_client, save_provider_config

router = APIRouter(prefix="/api")

Aspect = Literal["auto", "1:1", "4:3", "3:4", "4:5", "3:2", "2:3", "16:9", "9:16"]
Quality = Literal["fast", "standard", "best"]
NODE_TYPES = {
    "image",
    "kol",
    "product",
    "generate",
    "removeBackground",
    "promptPlan",
    "video",
    "extractFrame",
    "stitchVideo",
    "bannerOverlay",
    "resizeCrop",
    "socialCopy",
    "note",
}


class GenerateSettings(BaseModel):
    aspect: Aspect = "auto"
    size: Literal["1k", "2k"] = "1k"
    quality: Quality = "standard"
    count: int = Field(1, ge=1, le=4)
    transparent: bool = False
    avoid: str = Field("", max_length=4000)
    advanced: dict[str, Any] | None = None


class CreateBody(GenerateSettings):
    prompt: str = Field(min_length=1, max_length=32000)
    images: list[str] = Field(default_factory=list)
    folder: str | None = None
    threadId: str | None = Field(None, max_length=64)
    parentRunId: str | None = Field(None, max_length=64)
    editFromAssetId: str | None = Field(None, max_length=64)
    smartEdit: bool = False


class RemoveBackgroundBody(BaseModel):
    asset: str
    folder: str | None = None
    quality: Quality = "standard"


class EnhanceBody(BaseModel):
    prompt: str = Field(min_length=1, max_length=32000)
    images: list[str] = Field(default_factory=list)


SocialPlatform = Literal["facebook", "instagram", "threads"]
SocialCopyLength = Literal["short", "medium", "long"]


class SocialCopyBody(BaseModel):
    prompt: str = Field(min_length=1, max_length=8000)
    caption: str = Field("", max_length=4000)
    platform: SocialPlatform = "facebook"
    tone: str = Field("tự nhiên, thu hút", max_length=120)
    length: SocialCopyLength = "medium"
    goal: str = Field("", max_length=240)
    variants: int = Field(1, ge=1, le=3)
    images: list[str] = Field(default_factory=list)


class ThreadCaptionBody(BaseModel):
    platform: SocialPlatform = "facebook"
    tone: str = Field("tự nhiên, thu hút", max_length=120)
    length: SocialCopyLength = "medium"
    goal: str = Field("", max_length=240)
    caption: str = Field("", max_length=6000)
    variants: list[str] = Field(default_factory=list, max_length=5)


class PromptCreateBody(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    prompt: str = Field(min_length=1, max_length=8000)
    negative: str = Field("", max_length=2000)
    category: str = Field("custom", max_length=40)
    tags: list[str] = Field(default_factory=list, max_length=10)
    aspect: Aspect = "auto"
    previewUrl: str = Field("", max_length=1024)
    modelHint: str = Field("", max_length=64)
    mediaType: Literal["image", "video"] = "image"
    mediaUrl: str = Field("", max_length=1024)
    topic: str = Field("", max_length=64)
    externalUrl: str = Field("", max_length=1024)
    favorite: bool = True


class PromptSyncSettingsBody(BaseModel):
    autoSync: bool | None = None
    intervalHours: int | None = Field(None, ge=1, le=168)


class PromptPatchBody(BaseModel):
    title: str | None = Field(None, max_length=120)
    prompt: str | None = Field(None, max_length=8000)
    negative: str | None = Field(None, max_length=2000)
    category: str | None = Field(None, max_length=40)
    tags: list[str] | None = Field(None, max_length=10)
    aspect: Aspect | None = None
    favorite: bool | None = None


class PromptSourceCreateBody(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kind: Literal["github_json", "huggingface", "custom_json", "civitai", "prompthub_public", "mcp"]
    url: str = Field(min_length=1, max_length=2048)
    token: str = Field("", max_length=1024)
    tool: str = Field("", max_length=128)
    query: str = Field("", max_length=240)


class PromptSourceSyncBody(BaseModel):
    query: str = Field("", max_length=240)
    toolName: str = Field("", max_length=128)
    arguments: dict[str, Any] = Field(default_factory=dict)


class McpToolsProbeBody(BaseModel):
    url: str = Field(min_length=1, max_length=2048)
    token: str = Field("", max_length=1024)


class PromptRemixBody(BaseModel):
    templatePrompt: str = Field(min_length=1, max_length=8000)
    instruction: str = Field("", max_length=2000)
    aspect: Aspect = "auto"
    images: list[str] = Field(default_factory=list)


SOCIAL_COPY_SYSTEM_PROMPT = """You are a crisp social media copywriter.
Write ready-to-post social caption(s) tailored to the requested platform, tone, length, and goal in the exact same language as the user's prompt/caption (Vietnamese if Vietnamese).
Platform rules:
- facebook: engaging 1-line hook, concise benefits/story in short paragraphs, natural CTA. Max 2-3 relevant hashtags at the end.
- instagram: visual evocative tone, airy line breaks, subtle CTA, 3-5 relevant hashtags at the bottom.
- threads: punchy conversational 1-3 short lines, authentic voice, NO hashtag spam (0-1 tag max).
Length rules:
- short: 1-2 crisp sentences (under 180 chars).
- medium: balanced hook + 2 short lines + CTA (180-450 chars).
- long: mini-story with clear benefit bullets + strong CTA (450-900 chars).
When asked for a SINGLE caption, output ONLY the plain caption text — no fences, no quotes, no preamble.
When asked for MULTIPLE variants, output ONLY valid JSON: {"variants": ["caption 1", "caption 2", "caption 3"]} with genuinely distinct hooks/angles."""


class PathBody(BaseModel):
    path: str


class RestoreBody(BaseModel):
    id: str


class FolderBody(BaseModel):
    path: str
    pinned: bool | None = None


class FolderPatch(BaseModel):
    pinned: bool | None = None
    name: str | None = None


class MakeDirBody(BaseModel):
    parent: str
    name: str


class EndpointSettingsPatch(BaseModel):
    providerMode: ProviderMode | None = None
    apiBase: str | None = Field(None, max_length=2048)
    apiKey: str | None = Field(None, max_length=4096)
    clearApiKey: bool = False
    copyKeyFrom: Literal["llm", "image", "video"] | None = None
    model: str | None = Field(None, max_length=256)
    editModel: str | None = Field(None, max_length=256)
    fallbackModel: str | None = Field(None, max_length=256)
    multiImageEdit: bool | None = None
    maxConcurrency: int | None = Field(None, ge=1, le=12)


class ProviderSettingsPatch(BaseModel):
    providerMode: ProviderMode | None = None
    apiBase: str | None = Field(None, max_length=2048)
    apiKey: str | None = Field(None, max_length=4096)
    clearApiKey: bool = False
    imageModel: str | None = Field(None, max_length=256)
    imageEditModel: str | None = Field(None, max_length=256)
    imageFallbackModel: str | None = Field(None, max_length=256)
    textModel: str | None = Field(None, max_length=256)
    videoModel: str | None = Field(None, max_length=256)
    multiImageEdit: bool | None = None
    maxConcurrency: int | None = Field(None, ge=1, le=12)
    llm: EndpointSettingsPatch | None = None
    image: EndpointSettingsPatch | None = None
    video: EndpointSettingsPatch | None = None


class SettingsBody(BaseModel):
    defaultFolder: str | None = Field(None, min_length=1, max_length=4096)
    provider: ProviderSettingsPatch | None = None


class ProviderModelsRequest(BaseModel):
    kind: Literal["llm", "image", "video"] | None = None
    copyKeyFrom: Literal["llm", "image", "video"] | None = None
    providerMode: ProviderMode | None = None
    apiBase: str | None = Field(None, max_length=2048)
    apiKey: str | None = Field(None, max_length=4096)


class ProviderTestRequest(BaseModel):
    kind: Literal["text", "image", "video"] = "text"


class WorkflowBody(BaseModel):
    name: str | None = None
    graph: dict[str, Any] | None = None
    folder: str | None = None
    starter: Literal["blank", "combine", "cutout", "social_set", "ecommerce_kit", "video_story", "video_reel"] | None = None


class WorkflowPatch(BaseModel):
    name: str | None = None
    graph: dict[str, Any] | None = None
    folder: str | None = None


# ---------- helpers ----------
def default_folder() -> str:
    return db.get_setting("defaultFolder") or str(config.DEFAULT_FOLDER)


def run_folder(raw: str | None) -> str:
    return str(files.safe_dest(raw)) if raw else default_folder()


def require_asset(asset_id: str) -> dict:
    asset = db.get_asset(asset_id)
    if not asset or not Path(asset["path"]).is_file():
        raise HTTPException(404, "That image is no longer available")
    return asset


def folder_json(row: dict) -> dict:
    path = Path(row["path"])
    exists = path.is_dir()
    entries = files.image_entries(path) if exists else []
    return {
        "id": row["id"],
        "path": row["path"],
        "name": row["name"],
        "pinned": bool(row["pinned"]),
        "count": len(entries),
        "cover": files.thumb_url(entries[0][0]) if entries else None,
        "exists": exists,
        "lastUsedAt": row["last_used_at"],
    }


def check_graph(graph: dict[str, Any] | None) -> dict[str, Any]:
    graph = graph or {"nodes": [], "edges": []}
    nodes, edges = graph.get("nodes"), graph.get("edges")
    if not isinstance(nodes, list) or not isinstance(edges, list):
        raise HTTPException(400, "A workflow needs nodes and edges")
    for n in nodes:
        if (
            not isinstance(n, dict)
            or not isinstance(n.get("id"), str)
            or n.get("type") not in NODE_TYPES
            or not isinstance(n.get("data") or {}, dict)
        ):
            raise HTTPException(400, "The workflow has a step WiseAI Studio doesn't know")
    for e in edges:
        if not isinstance(e, dict) or not isinstance(e.get("source"), str) or not isinstance(e.get("target"), str):
            raise HTTPException(400, "The workflow has a broken connection")
    return graph


def unique_name(name: str, copy: bool, word: str = "copy") -> str:
    name = name.strip()[:120] or "Untitled workflow"
    taken = {r["name"] for r in db.all_rows("SELECT name FROM workflows")}
    if not copy and name not in taken:
        return name
    stem = f" {word}" if word else ""
    base = re.sub(rf"{stem}(?: \d+)?$", "", name) or name
    candidate, n = (f"{base}{stem}", 2) if word else (f"{base} 2", 3)
    while candidate in taken:
        candidate, n = f"{base}{stem} {n}", n + 1
    return candidate


def workflow_json(row: dict) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "graph": json.loads(row["graph"]),
        "folder": row["folder"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


def get_workflow(workflow_id: str) -> dict:
    row = db.one("SELECT * FROM workflows WHERE id = ?", (workflow_id,))
    if not row:
        raise HTTPException(404, "That workflow no longer exists")
    return row


def insert_workflow(name: str, graph: dict, folder: str | None) -> dict:
    wid, now = db.new_id(), time.time()
    db.execute(
        "INSERT INTO workflows(id, name, graph, folder, created_at, updated_at) VALUES(?, ?, ?, ?, ?, ?)",
        (wid, name.strip()[:120] or "Untitled workflow", json.dumps(graph), folder, now, now),
    )
    return workflow_json(get_workflow(wid))


def get_run(run_id: str) -> dict:
    row = db.one("SELECT * FROM runs WHERE id = ?", (run_id,))
    if not row:
        raise HTTPException(404, "That run no longer exists")
    return row


def start_run(graph: dict, **kwargs: Any) -> dict:
    try:
        return {"runId": executor.start(graph, **kwargs)}
    except GraphError as e:
        raise HTTPException(400, str(e)) from e


def _static_build_id() -> str:
    index = config.STATIC_DIR / "index.html"
    try:
        st = index.stat()
        return f"{st.st_mtime_ns}-{st.st_size}"
    except OSError:
        return "dev"


# ---------- status and settings ----------
@router.get("/status")
async def status() -> dict:
    return {"provider": provider_client.status(), "defaultFolder": default_folder(), "buildId": _static_build_id()}


@router.get("/settings")
async def get_settings() -> dict:
    return {"defaultFolder": default_folder(), "provider": provider_client.status()}


@router.put("/settings")
async def put_settings(body: SettingsBody) -> dict:
    if body.defaultFolder is not None:
        folder = files.safe_dest_dir(body.defaultFolder)
        db.set_setting("defaultFolder", str(folder))
        db.upsert_folder(str(folder), folder.name, touch=True)
    if body.provider is not None:
        try:
            save_provider_config(body.provider.model_dump(exclude_unset=True))
        except ProviderError as error:
            raise HTTPException(400, str(error)) from error
        broker.publish("provider", provider_client.status())
    return {"defaultFolder": default_folder(), "provider": provider_client.status()}


@router.post("/provider/models")
async def list_provider_models(body: ProviderModelsRequest | None = None) -> dict:
    override = body.model_dump(exclude_unset=True) if body is not None else None
    return await provider_client.list_models(override)


@router.post("/provider/test")
async def test_provider(body: ProviderTestRequest | None = None) -> dict:
    kind: Literal["text", "image", "video"] = body.kind if body is not None else "text"
    return await provider_client.test_connection(kind=kind)


# ---------- folders ----------
@router.get("/fs")
async def list_dir(path: str | None = None) -> dict:
    return await asyncio.to_thread(files.list_dir, path, default_folder())


@router.post("/fs/folder")
async def make_dir(body: MakeDirBody) -> dict:
    return {"path": files.make_dir(body.parent, body.name)}


@router.get("/folders")
async def folders() -> list[dict]:
    rows = db.all_rows("SELECT * FROM folders ORDER BY pinned DESC, last_used_at DESC")
    return await asyncio.to_thread(lambda: [folder_json(r) for r in rows])


@router.post("/folders")
async def add_folder(body: FolderBody) -> dict:
    folder = files.safe_dest_dir(body.path)
    row = db.upsert_folder(str(folder), folder.name, pinned=body.pinned, touch=True)
    return await asyncio.to_thread(folder_json, row)


def _require_updated(row: dict[str, Any] | None, label: str = "Record") -> dict[str, Any]:
    if row is None:
        raise HTTPException(404, f"{label} not found")
    return row


@router.patch("/folders/{folder_id}")
async def update_folder(folder_id: str, body: FolderPatch) -> dict:
    row = db.one("SELECT * FROM folders WHERE id = ?", (folder_id,))
    if not row:
        raise HTTPException(404, "That folder isn't saved")
    if body.pinned is not None:
        db.execute("UPDATE folders SET pinned = ? WHERE id = ?", (int(body.pinned), folder_id))
    if body.name is not None and body.name.strip():
        db.execute("UPDATE folders SET name = ? WHERE id = ?", (body.name.strip()[:120], folder_id))
    updated = _require_updated(db.one("SELECT * FROM folders WHERE id = ?", (folder_id,)), "Folder")
    return await asyncio.to_thread(folder_json, updated)


@router.delete("/folders/{folder_id}", status_code=204)
async def forget_folder(folder_id: str) -> Response:
    db.execute("DELETE FROM folders WHERE id = ?", (folder_id,))
    return Response(status_code=204)


@router.get("/folders/images")
async def folder_images(path: str, offset: int = 0, limit: int = 120) -> dict:
    folder = files.safe_dir(path)

    def listing() -> dict:
        entries = files.image_entries(folder)
        items = []
        for p, name, mtime in entries[max(0, offset) : max(0, offset) + max(1, min(limit, 500))]:
            width, height = files.image_size(p, mtime)
            items.append(
                {
                    "path": p,
                    "name": name,
                    "mtime": mtime,
                    "width": width,
                    "height": height,
                    "thumb": files.thumb_url(p),
                    "url": files.file_url(p),
                }
            )
        return {"items": items, "total": len(entries)}

    return await asyncio.to_thread(listing)


# ---------- files ----------
def _image_file(path: str) -> Path:
    p = files.safe_path(path)
    if not p.is_file() or p.suffix.lower() not in config.UPLOAD_EXTENSIONS:
        raise HTTPException(404, "That image no longer exists")
    return p


def _media_file(path: str) -> Path:
    p = files.safe_path(path)
    allowed = config.UPLOAD_EXTENSIONS | config.VIDEO_EXTENSIONS
    if not p.is_file() or p.suffix.lower() not in allowed:
        raise HTTPException(404, "That file no longer exists")
    return p


@router.get("/file")
async def get_file(path: str) -> FileResponse:
    return FileResponse(_media_file(path), headers={"Cache-Control": "no-cache"})


@router.get("/thumb")
async def get_thumb(path: str) -> FileResponse:
    p = _image_file(path)
    try:
        thumb = await asyncio.to_thread(files.thumbnail, p)
    except OSError as e:
        raise HTTPException(415, "Can't make a preview of this image") from e
    return FileResponse(thumb, media_type="image/webp", headers={"Cache-Control": "no-cache"})


@router.get("/files/info")
async def file_info(path: str) -> dict:
    p = _image_file(path)
    try:
        return await asyncio.to_thread(files.file_info, p)
    except OSError as e:
        raise HTTPException(415, "Can't read this image") from e


@router.post("/files/trash")
async def trash(body: PathBody) -> dict:
    p = _image_file(body.path)
    trash_id = await asyncio.to_thread(files.move_to_trash, p)
    broker.publish("folder", {"path": str(p.parent)})
    return {"id": trash_id}


@router.post("/files/restore")
async def restore(body: RestoreBody) -> dict:
    p = await asyncio.to_thread(files.restore_from_trash, body.id)
    broker.publish("folder", {"path": str(p.parent)})
    return {"path": str(p)}


# ---------- assets ----------
@router.post("/assets/upload")
async def upload(files_: Annotated[list[UploadFile], File(alias="files")], meta: str | None = Form(None)) -> list[dict]:
    try:
        extra = json.loads(meta) if meta else {}
    except ValueError:
        extra = None
    if not isinstance(extra, dict):
        raise HTTPException(400, "meta must be a JSON object")
    config.UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

    async def _process_upload(item: UploadFile) -> dict:
        name = Path(item.filename or "image.png").name
        suffix = Path(name).suffix.lower() or ".png"
        if suffix not in config.UPLOAD_EXTENSIONS:
            raise HTTPException(400, f"“{name}” isn't a supported image")
        data = await item.read()
        digest = hashlib.sha256(data).hexdigest()
        existing = db.find_upload(digest)
        if existing and Path(existing["path"]).is_file():
            return asset_json(existing)
        target = config.UPLOADS_DIR / f"{db.new_id()}{suffix}"
        await asyncio.to_thread(target.write_bytes, data)
        try:
            target = await asyncio.to_thread(files.convert_upload, target)
            width, height, alpha = await asyncio.to_thread(files.open_image, target)
        except Exception as e:
            target.unlink(missing_ok=True)
            raise HTTPException(400, f"WiseAI Studio can't read “{name}”") from e
        return asset_json(db.insert_asset(str(target), "upload", width, height, alpha, {**extra, "name": name, "sha256": digest}))

    return list(await asyncio.gather(*(_process_upload(item) for item in files_)))


@router.post("/assets/from-path")
async def asset_from_path(body: PathBody) -> dict:
    p = _image_file(body.path)
    existing = db.one("SELECT id FROM assets WHERE path = ? ORDER BY created_at DESC LIMIT 1", (str(p),))
    if existing:
        return asset_json(db.get_asset(existing["id"]))  # type: ignore[arg-type]
    try:
        width, height, alpha = await asyncio.to_thread(files.open_image, p)
    except Exception as e:
        raise HTTPException(400, f"WiseAI Studio can't read “{p.name}”") from e
    return asset_json(db.insert_asset(str(p), "file", width, height, alpha))


@router.get("/assets/{asset_id}")
async def get_asset(asset_id: str) -> dict:
    return asset_json(require_asset(asset_id))


# ---------- generation ----------
@router.post("/create")
async def create(body: CreateBody) -> dict:
    prompt = body.prompt.strip()
    if not prompt:
        raise HTTPException(400, "Write a prompt first")
    thread_id = (body.threadId or "").strip() or db.new_id()
    parent_run_id = (body.parentRunId or "").strip() or None
    edit_asset_id = (body.editFromAssetId or "").strip() or None
    image_ids: list[str] = []
    if edit_asset_id:
        base_asset = require_asset(edit_asset_id)
        image_ids.append(base_asset["id"])
    for aid in body.images:
        resolved_id = require_asset(aid)["id"]
        if resolved_id not in image_ids:
            image_ids.append(resolved_id)
    if len(image_ids) > config.MAX_INPUTS:
        raise HTTPException(400, f"Use at most {config.MAX_INPUTS} images")
    inputs = [f"in{i}" for i in range(1, len(image_ids) + 1)]
    nodes: list[dict[str, Any]] = [
        {"id": nid, "type": "image", "position": {"x": 0, "y": i * 160}, "data": {"asset": aid}}
        for i, (nid, aid) in enumerate(zip(inputs, image_ids, strict=True))
    ]
    data = body.model_dump(exclude={"prompt", "images", "folder", "advanced", "threadId", "parentRunId", "editFromAssetId", "smartEdit"})
    if not data["avoid"] and isinstance(body.advanced, dict):
        data["avoid"] = str(body.advanced.get("negative") or "")
    nodes.append(
        {
            "id": "gen",
            "type": "generate",
            "position": {"x": 340, "y": 0},
            "data": {
                **data,
                "prompt": prompt,
                "inputs": inputs,
                "autoImprove": False,
                "folder": None,
                "threadId": thread_id,
                "parentRunId": parent_run_id,
                "editFromAssetId": edit_asset_id,
                "editMode": bool(edit_asset_id),
                "smartEdit": bool(body.smartEdit and edit_asset_id),
                "userMessage": prompt,
            },
        }
    )
    graph = {"nodes": nodes, "edges": [{"id": f"e-{nid}", "source": nid, "target": "gen"} for nid in inputs]}
    res = start_run(graph, kind="create", name=prompt.splitlines()[0][:80], folder=run_folder(body.folder))
    return {"runId": res["runId"], "threadId": thread_id}


@router.post("/remove-background")
async def remove_background(body: RemoveBackgroundBody) -> dict:
    asset = require_asset(body.asset)
    graph = {
        "nodes": [
            {"id": "in1", "type": "image", "position": {"x": 0, "y": 0}, "data": {"asset": asset["id"]}},
            {"id": "cut", "type": "removeBackground", "position": {"x": 340, "y": 0}, "data": {"folder": None, "quality": body.quality}},
        ],
        "edges": [{"id": "e-in1", "source": "in1", "target": "cut"}],
    }
    return start_run(graph, kind="create", name=f"Remove background · {asset_json(asset)['name']}", folder=run_folder(body.folder))


@router.post("/enhance")
async def enhance(body: EnhanceBody) -> dict:
    if not body.prompt.strip():
        raise HTTPException(400, "Write a prompt first")
    paths = [Path(require_asset(a)["path"]) for a in body.images[: config.MAX_INPUTS]]
    prompt = await executor.enhance(body.prompt, paths)
    return {"prompt": prompt}


@router.post("/social-copy")
async def social_copy(body: SocialCopyBody) -> dict[str, Any]:
    prompt_text = body.prompt.strip()
    if not prompt_text:
        raise HTTPException(400, "Nhập mô tả ảnh trước khi tối ưu caption")
    paths = [Path(require_asset(a)["path"]) for a in body.images[: config.MAX_INPUTS]]
    count = max(1, min(3, int(body.variants)))
    parts = [
        f"Platform: {body.platform}",
        f"Tone: {body.tone.strip() or 'tự nhiên, thu hút'}",
        f"Length: {body.length}",
        f"Visual / product brief: {prompt_text}",
    ]
    if body.goal.strip():
        parts.append(f"Goal / CTA / key offer: {body.goal.strip()}")
    if body.caption.strip():
        parts.append(f"Current draft caption (improve it while keeping key info): {body.caption.strip()}")
    if count > 1:
        parts.append(f'Return {count} distinct caption options strictly as JSON: {{"variants": ["...", "..."]}}')
    try:
        raw = await provider_client.enhance(
            "\n".join(parts),
            paths,
            SOCIAL_COPY_SYSTEM_PROMPT,
            max_tokens=1600 if count > 1 else 1024,
        )
    except ProviderError as err:
        raise HTTPException(400, str(err)) from err
    cleaned = re.sub(r"^```[a-zA-Z]*\s*\n?", "", raw.strip())
    cleaned = re.sub(r"\n?```\s*$", "", cleaned).strip()
    if count > 1:
        variants: list[str] = []
        try:
            parsed = json.loads(cleaned)
            raw_list = parsed.get("variants") if isinstance(parsed, dict) else parsed if isinstance(parsed, list) else []
            if isinstance(raw_list, list):
                variants = [str(v).strip() for v in raw_list if str(v).strip()][:count]
        except json.JSONDecodeError:
            variants = [chunk.strip() for chunk in re.split(r"\n-{3,}\n|\n\n(?=\d+[\.\)])", cleaned) if chunk.strip()][:count]
        if not variants:
            variants = [cleaned]
        return {"caption": variants[0], "variants": variants}
    return {"caption": cleaned, "variants": [cleaned]}


@router.get("/threads/{thread_id}/caption")
async def get_thread_caption(thread_id: str) -> dict[str, Any]:
    row = db.one("SELECT * FROM thread_captions WHERE thread_id = ?", (thread_id,))
    if not row:
        return {
            "threadId": thread_id,
            "platform": "facebook",
            "tone": "tự nhiên, thu hút",
            "length": "medium",
            "goal": "",
            "caption": "",
            "variants": [],
        }
    raw_variants = json.loads(row.get("variants_json") or "[]") if isinstance(row.get("variants_json"), str) else []
    return {
        "threadId": row["thread_id"],
        "platform": row["platform"],
        "tone": row["tone"],
        "length": row["length"],
        "goal": row["goal"],
        "caption": row["caption"],
        "variants": [str(v) for v in raw_variants] if isinstance(raw_variants, list) else [],
        "updatedAt": row["updated_at"],
    }


@router.put("/threads/{thread_id}/caption")
async def put_thread_caption(thread_id: str, body: ThreadCaptionBody) -> dict[str, Any]:
    clean_id = thread_id.strip()[:64]
    if not clean_id:
        raise HTTPException(400, "Thread ID is required")
    now = time.time()
    variants = [v.strip()[:6000] for v in body.variants if v.strip()][:5]
    db.execute(
        "INSERT INTO thread_captions(thread_id, platform, tone, length, goal, caption, variants_json, updated_at) "
        "VALUES(?, ?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(thread_id) DO UPDATE SET platform=excluded.platform, tone=excluded.tone, length=excluded.length, "
        "goal=excluded.goal, caption=excluded.caption, variants_json=excluded.variants_json, updated_at=excluded.updated_at",
        (
            clean_id,
            body.platform,
            body.tone.strip(),
            body.length,
            body.goal.strip(),
            body.caption,
            json.dumps(variants, ensure_ascii=False),
            now,
        ),
    )
    return {
        "threadId": clean_id,
        "platform": body.platform,
        "tone": body.tone.strip(),
        "length": body.length,
        "goal": body.goal.strip(),
        "caption": body.caption,
        "variants": variants,
        "updatedAt": now,
    }


# ---------- Prompt Hub & MCP client ----------
@router.get("/prompts")
async def list_prompt_templates(
    q: str = "",
    category: str = "",
    topic: str = "",
    collection: str = "",
    mediaType: str = "",
    sourceId: str = "",
    favorite: bool = False,
    hasImage: bool = False,
    limit: int = 180,
) -> dict[str, Any]:
    return prompt_hub.list_prompts(
        q=q,
        category=category,
        topic=topic,
        collection=collection,
        media_type=mediaType,
        source_id=sourceId,
        favorite_only=favorite,
        has_image=hasImage,
        limit=limit,
    )


@router.get("/prompts/settings")
async def get_prompt_sync_settings() -> dict[str, Any]:
    return prompt_hub.get_sync_settings()


@router.put("/prompts/settings")
async def put_prompt_sync_settings(body: PromptSyncSettingsBody) -> dict[str, Any]:
    return prompt_hub.update_sync_settings(auto_sync=body.autoSync, interval_hours=body.intervalHours)


@router.post("/prompts/sync-all")
async def sync_all_prompt_sources() -> dict[str, Any]:
    return await prompt_hub.sync_all_sources(reason="manual")


@router.post("/prompts")
async def create_prompt_template(body: PromptCreateBody) -> dict[str, Any]:
    try:
        return prompt_hub.create_prompt(
            title=body.title,
            prompt=body.prompt,
            negative=body.negative,
            category=body.category,
            tags=body.tags,
            aspect=body.aspect,
            preview_url=body.previewUrl,
            model_hint=body.modelHint,
            media_type=body.mediaType,
            media_url=body.mediaUrl,
            topic=body.topic,
            external_url=body.externalUrl,
            favorite=body.favorite,
        )
    except ValueError as err:
        raise HTTPException(400, str(err)) from err


@router.patch("/prompts/{prompt_id}")
async def patch_prompt_template(prompt_id: str, body: PromptPatchBody) -> dict[str, Any]:
    try:
        return prompt_hub.update_prompt(prompt_id, body.model_dump(exclude_unset=True))
    except KeyError as err:
        raise HTTPException(404, "Không tìm thấy mẫu prompt") from err


@router.delete("/prompts/{prompt_id}", status_code=204)
async def remove_prompt_template(prompt_id: str) -> Response:
    try:
        prompt_hub.delete_prompt(prompt_id)
    except KeyError as err:
        raise HTTPException(404, "Không tìm thấy mẫu prompt") from err
    return Response(status_code=204)


@router.get("/prompts/sources")
async def list_prompt_sources() -> list[dict[str, Any]]:
    return prompt_hub.list_sources()


@router.post("/prompts/sources")
async def add_prompt_source(body: PromptSourceCreateBody) -> dict[str, Any]:
    try:
        return prompt_hub.add_source(
            name=body.name,
            kind=body.kind,
            url=body.url,
            config={"token": body.token, "tool": body.tool, "query": body.query},
        )
    except ValueError as err:
        raise HTTPException(400, str(err)) from err


@router.delete("/prompts/sources/{source_id}", status_code=204)
async def delete_prompt_source(source_id: str) -> Response:
    try:
        prompt_hub.delete_source(source_id)
    except ValueError as err:
        raise HTTPException(400, str(err)) from err
    except KeyError as err:
        raise HTTPException(404, "Không tìm thấy nguồn prompt") from err
    return Response(status_code=204)


@router.post("/prompts/sources/{source_id}/sync")
async def sync_prompt_source(source_id: str, body: PromptSourceSyncBody | None = None) -> dict[str, Any]:
    req = body or PromptSourceSyncBody(query="", toolName="")
    try:
        return await prompt_hub.sync_source(
            source_id,
            query=req.query,
            tool_name=req.toolName,
            arguments=req.arguments,
        )
    except KeyError as err:
        raise HTTPException(404, "Không tìm thấy nguồn prompt") from err
    except RuntimeError as err:
        raise HTTPException(502, str(err)) from err


@router.post("/prompts/mcp/tools")
async def probe_mcp_tools(body: McpToolsProbeBody) -> dict[str, Any]:
    try:
        tools = await prompt_hub.mcp_list_tools(body.url, token=body.token)
        return {"tools": tools}
    except ValueError as err:
        raise HTTPException(400, str(err)) from err
    except Exception as err:
        raise HTTPException(502, str(err)[:260]) from err


@router.post("/prompts/remix")
async def remix_prompt_template(body: PromptRemixBody) -> dict[str, str]:
    paths = [Path(require_asset(a)["path"]) for a in body.images[: config.MAX_INPUTS]]
    remix_input = prompt_hub.build_remix_input(body.templatePrompt, body.instruction, body.aspect)
    try:
        raw = await provider_client.enhance(
            remix_input,
            paths,
            prompt_hub.PROMPT_REMIX_SYSTEM_PROMPT,
            max_tokens=2048,
        )
    except ProviderError as err:
        raise HTTPException(400, str(err)) from err
    cleaned = re.sub(r"^```[a-zA-Z]*\s*\n?", "", raw.strip())
    cleaned = re.sub(r"\n?```\s*$", "", cleaned).strip()
    return {"prompt": cleaned}


# ---------- workflows ----------
@router.get("/workflows")
async def workflows() -> list[dict]:
    out = []
    for row in db.all_rows("SELECT * FROM workflows ORDER BY updated_at DESC"):
        graph = json.loads(row["graph"])
        last = db.one("SELECT * FROM runs WHERE workflow_id = ? ORDER BY created_at DESC LIMIT 1", (row["id"],))
        cover = None
        if last:
            summary = executor.summary(last)
            cover = summary["thumbs"][0] if summary["thumbs"] else None
        if not cover:
            for node in graph.get("nodes", []):
                ntype = node.get("type")
                data = node.get("data") or {}
                candidate_ids: list[str] = []
                if ntype == "image" and data.get("asset"):
                    candidate_ids = [data["asset"]]
                elif ntype in ("kol", "product") and isinstance(data.get("assets"), list):
                    candidate_ids = [str(aid) for aid in data["assets"] if aid]
                for aid in candidate_ids:
                    asset = db.get_asset(aid)
                    if asset and Path(asset["path"]).is_file():
                        cover = files.thumb_url(asset["path"])
                        break
                if cover:
                    break
        out.append(
            {
                "id": row["id"],
                "name": row["name"],
                "updatedAt": row["updated_at"],
                "nodeCount": len(graph.get("nodes", [])),
                "cover": cover,
                "lastRun": ({"id": last["id"], "status": last["status"], "total": last["total"], "done": last["done"]} if last else None),
            }
        )
    return out


@router.post("/workflows")
async def create_workflow(body: WorkflowBody) -> dict:
    if body.graph is not None:
        name, graph = body.name or "Untitled workflow", check_graph(body.graph)
    else:
        starter_name, graph = starters.build(body.starter or "blank")
        name = body.name or starter_name
    return insert_workflow(unique_name(name, copy=False, word=""), graph, body.folder)


@router.get("/workflows/{workflow_id}")
async def read_workflow(workflow_id: str) -> dict:
    return workflow_json(get_workflow(workflow_id))


@router.put("/workflows/{workflow_id}")
@router.patch("/workflows/{workflow_id}")
async def update_workflow(workflow_id: str, body: WorkflowPatch) -> dict:
    get_workflow(workflow_id)
    fields = body.model_dump(exclude_unset=True)
    if "name" in fields and fields["name"] is not None:
        db.execute("UPDATE workflows SET name = ? WHERE id = ?", (fields["name"].strip()[:120] or "Untitled workflow", workflow_id))
    if "graph" in fields and fields["graph"] is not None:
        db.execute("UPDATE workflows SET graph = ? WHERE id = ?", (json.dumps(check_graph(fields["graph"])), workflow_id))
    if "folder" in fields:
        db.execute("UPDATE workflows SET folder = ? WHERE id = ?", (fields["folder"], workflow_id))
    db.execute("UPDATE workflows SET updated_at = ? WHERE id = ?", (time.time(), workflow_id))
    return workflow_json(get_workflow(workflow_id))


@router.delete("/workflows/{workflow_id}", status_code=204)
async def delete_workflow(workflow_id: str) -> Response:
    db.execute("DELETE FROM workflows WHERE id = ?", (workflow_id,))
    return Response(status_code=204)


@router.post("/workflows/{workflow_id}/duplicate")
async def duplicate_workflow(workflow_id: str) -> dict:
    row = get_workflow(workflow_id)
    return insert_workflow(unique_name(row["name"], copy=True), json.loads(row["graph"]), row["folder"])


@router.get("/workflows/{workflow_id}/export")
async def export_workflow(workflow_id: str) -> dict:
    row = get_workflow(workflow_id)
    graph = json.loads(row["graph"])
    assets = {}
    for node in graph.get("nodes", []):
        ntype = node.get("type")
        data = node.get("data") or {}
        if ntype == "image" and data.get("asset"):
            asset = db.get_asset(data["asset"])
            if asset:
                assets[asset["id"]] = asset["path"]
        elif ntype in ("kol", "product") and isinstance(data.get("assets"), list):
            for aid in data["assets"]:
                asset = db.get_asset(str(aid))
                if asset:
                    assets[asset["id"]] = asset["path"]
    return {
        "format": "wiseai-studio.workflow",
        "version": 1,
        "name": row["name"],
        "graph": graph,
        "folder": row["folder"],
        "assets": assets,
    }


@router.post("/workflows/import")
async def import_workflow(body: dict[str, Any]) -> dict:
    if body.get("format") not in ("wiseai-studio.workflow", "image-studio.workflow") or not isinstance(body.get("graph"), dict):
        raise HTTPException(400, "That isn't a WiseAI Studio workflow")
    graph = check_graph(body["graph"])
    raw_assets = body.get("assets")
    paths: dict[str, Any] = raw_assets if isinstance(raw_assets, dict) else {}
    for node in graph["nodes"]:
        data = node.get("data") or {}
        ntype = node.get("type")
        if ntype == "image" and data.get("asset"):
            asset = db.get_asset(data["asset"])
            if asset and Path(asset["path"]).is_file():
                continue
            path = paths.get(data["asset"])
            try:
                data["asset"] = (await asset_from_path(PathBody(path=path)))["id"] if isinstance(path, str) and path else None
            except HTTPException:
                data["asset"] = None
        elif ntype in ("kol", "product") and isinstance(data.get("assets"), list):
            relinked: list[str] = []
            for aid in data["assets"]:
                asset = db.get_asset(str(aid))
                if asset and Path(asset["path"]).is_file():
                    relinked.append(str(aid))
                    continue
                path = paths.get(str(aid))
                try:
                    if isinstance(path, str) and path:
                        relinked.append((await asset_from_path(PathBody(path=path)))["id"])
                except HTTPException:
                    continue
            data["assets"] = relinked
    folder = body.get("folder") if isinstance(body.get("folder"), str) else None
    return insert_workflow(unique_name(str(body.get("name") or "Imported workflow"), copy=False), graph, folder)


class WorkflowRunBody(BaseModel):
    fromNodeId: str | None = None
    reuseFromRunId: str | None = None


@router.post("/workflows/{workflow_id}/run")
async def run_workflow(workflow_id: str, body: WorkflowRunBody | None = None) -> dict:
    row = get_workflow(workflow_id)
    graph = json.loads(row["graph"])
    folder = run_folder(row["folder"])
    if body and body.fromNodeId and body.reuseFromRunId:
        get_run(body.reuseFromRunId)
        try:
            run_id = executor.rerun_from_node(
                graph,
                kind="workflow",
                name=row["name"],
                folder=folder,
                workflow_id=workflow_id,
                from_node_id=body.fromNodeId,
                source_run_id=body.reuseFromRunId,
            )
        except GraphError as e:
            raise HTTPException(400, str(e)) from e
        return {"runId": run_id}
    return start_run(
        graph,
        kind="workflow",
        name=row["name"],
        folder=folder,
        workflow_id=workflow_id,
    )


# ---------- runs ----------
@router.get("/runs")
async def runs(limit: int = 60) -> list[dict]:
    rows = db.all_rows("SELECT * FROM runs ORDER BY created_at DESC LIMIT ?", (max(1, min(limit, 500)),))
    return [executor.summary(r) for r in rows]


@router.get("/runs/{run_id}")
async def run_detail(run_id: str) -> dict:
    return executor.detail(get_run(run_id))


@router.post("/runs/{run_id}/cancel", status_code=204)
async def cancel_run(run_id: str) -> Response:
    get_run(run_id)
    await executor.cancel(run_id)
    return Response(status_code=204)


class RetryBody(BaseModel):
    fresh: bool = False


@router.post("/runs/{run_id}/retry")
async def retry_run(run_id: str, body: RetryBody | None = None) -> dict:
    get_run(run_id)
    try:
        return {"runId": executor.retry(run_id, fresh=bool(body and body.fresh))}
    except GraphError as e:
        raise HTTPException(400, str(e)) from e


@router.delete("/runs")
async def clear_finished_runs() -> dict[str, int]:
    rows = db.all_rows("SELECT id FROM runs WHERE status NOT IN ('queued', 'running')")
    ids = [row["id"] for row in rows]
    for rid in ids:
        db.execute("DELETE FROM run_nodes WHERE run_id = ?", (rid,))
        db.execute("DELETE FROM runs WHERE id = ?", (rid,))
    return {"deleted": len(ids)}


@router.delete("/runs/{run_id}", status_code=204)
async def delete_run(run_id: str) -> Response:
    if get_run(run_id)["status"] in ("queued", "running"):
        await executor.cancel(run_id)
    db.execute("DELETE FROM run_nodes WHERE run_id = ?", (run_id,))
    db.execute("DELETE FROM runs WHERE id = ?", (run_id,))
    return Response(status_code=204)


# ---------- Google Flow AI Video Studio ----------
VideoGenRatio = Literal["16:9", "9:16", "1:1", "4:3", "3:4", "4:5"]
VideoMode = Literal["text", "frames", "ingredients"]
VideoCameraMotion = Literal[
    "",
    "static",
    "dolly_in",
    "dolly_out",
    "pan_left",
    "pan_right",
    "tilt_up",
    "orbit",
    "tracking",
    "handheld",
]

CAMERA_MOTION_CUES: dict[str, str] = {
    "static": "locked-off static tripod shot, steady frame",
    "dolly_in": "smooth slow dolly-in camera movement toward the subject",
    "dolly_out": "smooth slow dolly-out pullback camera reveal",
    "pan_left": "gentle horizontal camera pan to the left",
    "pan_right": "gentle horizontal camera pan to the right",
    "tilt_up": "smooth upward vertical camera tilt reveal",
    "orbit": "fluid 360-style arc orbit camera moving around the subject",
    "tracking": "smooth lateral tracking shot following the subject in motion",
    "handheld": "subtle organic handheld camera movement with natural breathing shake",
}

DIRECTOR_PROMPT_SYSTEM = """You are a film director writing concise, production-ready prompts for AI video generation (Veo / Google Flow style).
Preserve the user's language and core subject/action. If reference images are attached, anchor visual identity/props/setting accurately.
Structure the output as ONE vivid, cohesive paragraph covering: subject & opening framing, environment & lighting, exact camera movement, timed action flow, and subtle ambient audio cues.
Keep the final prompt concise and under 1800 characters so all AI video gateways accept it.
Avoid buzzword spam, markdown fences, headings, quotes, or meta commentary. Output ONLY the final video prompt text."""

_video_job_tasks: dict[str, asyncio.Task[None]] = {}
_VIDEO_POLL_INTERVAL_SECONDS = 3.0
_VIDEO_MAX_POLLS = 240
_VIDEO_MAX_POLL_ERRORS = 5


class VideoProjectCreateBody(BaseModel):
    name: str | None = Field(None, max_length=120)
    ratio: VideoGenRatio = "16:9"
    folder: str | None = None


class VideoProjectPatchBody(BaseModel):
    name: str | None = Field(None, max_length=120)
    ratio: VideoGenRatio | None = None
    timeline: list[str] | None = Field(None, max_length=60)
    folder: str | None = None


class VideoEnhanceBody(BaseModel):
    prompt: str = Field(min_length=1, max_length=12000)
    mode: VideoMode = "text"
    cameraMotion: VideoCameraMotion = ""
    ratio: VideoGenRatio = "16:9"
    duration: int = Field(config.DEFAULT_VIDEO_DURATION, ge=2, le=30)
    images: list[str] = Field(default_factory=list, max_length=3)


class VideoGenerateBody(BaseModel):
    prompt: str = Field(min_length=1, max_length=12000)
    mode: VideoMode = "text"
    cameraMotion: VideoCameraMotion = ""
    duration: int = Field(config.DEFAULT_VIDEO_DURATION, ge=2, le=30)
    ratio: VideoGenRatio = "16:9"
    model: str | None = Field(None, max_length=256)
    images: list[str] = Field(default_factory=list, max_length=3)
    projectId: str | None = Field(None, max_length=64)
    sourceJobId: str | None = Field(None, max_length=64)
    folder: str | None = None


class VideoJobPatchBody(BaseModel):
    favorite: bool | None = None
    projectId: str | None = Field(None, max_length=64)


class VideoExtractFrameBody(BaseModel):
    position: Literal["last", "first"] = "last"


def _require_video_project(project_id: str) -> dict[str, Any]:
    row = db.get_video_project(project_id)
    if not row:
        raise HTTPException(404, "Video project not found")
    return row


def _require_video_job(job_id: str) -> dict[str, Any]:
    row = db.get_video_job(job_id)
    if not row:
        raise HTTPException(404, "Video job not found")
    return row


def _video_project_json(row: dict[str, Any]) -> dict[str, Any]:
    clips = db.list_video_jobs(limit=200, project_id=row["id"])
    cover_url: str | None = None
    for clip in clips:
        tp = clip.get("thumb_path")
        if tp and Path(tp).is_file():
            cover_url = files.file_url(tp)
            break
    export_path = row.get("export_path")
    return {
        "id": row["id"],
        "name": row["name"],
        "ratio": row.get("ratio") or "16:9",
        "folder": row.get("folder"),
        "timeline": list(row.get("timeline") or []),
        "clipCount": len(clips),
        "coverUrl": cover_url,
        "exportUrl": files.file_url(export_path) if export_path and Path(export_path).is_file() else None,
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


def _video_job_json(row: dict[str, Any]) -> dict[str, Any]:
    asset_ids = [aid for aid in row.get("assets") or [] if isinstance(aid, str)]
    found = db.assets_by_ids(asset_ids) if asset_ids else {}
    asset_list = [asset_json(found[aid]) for aid in asset_ids if aid in found and Path(found[aid]["path"]).is_file()]
    video_path = row.get("video_path")
    thumb_path = row.get("thumb_path")
    return {
        "id": row["id"],
        "projectId": row.get("project_id"),
        "mode": row.get("mode") or "text",
        "cameraMotion": row.get("camera_motion") or "",
        "favorite": bool(row.get("favorite")),
        "sourceJobId": row.get("source_job_id"),
        "remoteJobId": row.get("remote_job_id"),
        "model": row.get("model") or "",
        "prompt": row.get("prompt") or "",
        "ratio": row.get("ratio") or "16:9",
        "duration": int(row.get("duration") or 8),
        "assets": asset_list,
        "status": row.get("status") or "queued",
        "remoteStatus": row.get("remote_status") or row.get("status") or "queued",
        "progress": float(row.get("progress") or 0.0),
        "videoUrl": files.file_url(video_path) if video_path and Path(video_path).is_file() else None,
        "remoteVideoUrl": row.get("remote_video_url"),
        "thumbUrl": files.file_url(thumb_path) if thumb_path and Path(thumb_path).is_file() else None,
        "folder": row.get("folder"),
        "error": row.get("error"),
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
        "finishedAt": row.get("finished_at"),
    }


def _apply_camera_cue(prompt: str, camera_motion: str) -> str:
    cue = CAMERA_MOTION_CUES.get(camera_motion, "")
    base = prompt.strip()
    if not cue:
        return base
    if cue.lower() in base.lower():
        return base
    return f"{base}. Camera: {cue}."


def _remove_job_from_timelines(job_id: str) -> None:
    for proj in db.list_video_projects():
        tl = list(proj.get("timeline") or [])
        if job_id in tl:
            db.update_video_project(proj["id"], timeline=[x for x in tl if x != job_id])


async def _finalize_video_job_download(job_id: str, remote_video_url: str) -> dict[str, Any]:
    row = _require_video_job(job_id)
    config.VIDEO_JOBS_DIR.mkdir(parents=True, exist_ok=True)
    staged_mp4 = config.VIDEO_JOBS_DIR / f"{job_id}.mp4"
    await provider_client.download_video_to_path(
        remote_video_url,
        staged_mp4,
        api_base_override=row.get("provider_base") or None,
    )
    folder = Path(row.get("folder") or default_folder())
    stem = re.sub(r"[\W_]+", "-", str(row.get("prompt") or "video").lower()).strip("-")[:36] or "video"
    filename = f"{stem}-{time.strftime('%Y%m%d-%H%M%S')}.mp4"
    target = await asyncio.to_thread(files.save_video, staged_mp4, folder, filename)
    staged_mp4.unlink(missing_ok=True)

    thumb_candidate = config.VIDEO_JOBS_DIR / f"{job_id}.jpg"
    has_thumb = await asyncio.to_thread(video_media.extract_thumbnail, target, thumb_candidate)
    thumb_path = str(thumb_candidate) if has_thumb else None

    ratio = str(row.get("ratio") or "16:9")
    w, h = video_media.video_dimensions(ratio)
    db.insert_asset(
        str(target),
        "video",
        w,
        h,
        False,
        {
            "kind": "video_api",
            "jobId": job_id,
            "projectId": row.get("project_id"),
            "name": target.name,
            "model": row.get("model") or "",
            "prompt": row.get("prompt") or "",
            "ratio": ratio,
            "duration": int(row.get("duration") or 8),
            "createdAt": time.time(),
        },
    )
    updated = _require_updated(
        db.update_video_job(
            job_id,
            status="done",
            remote_status="succeeded",
            progress=1.0,
            remote_video_url=remote_video_url,
            video_path=str(target),
            thumb_path=thumb_path,
            error=None,
            finished_at=time.time(),
        ),
        "Video job",
    )
    db.upsert_folder(str(folder), folder.name, touch=True)
    broker.publish("folder", {"path": str(folder)})
    payload = _video_job_json(updated)
    broker.publish("video_job", payload)
    return payload


async def _poll_video_job_once(job_id: str) -> dict[str, Any]:
    row = _require_video_job(job_id)
    if row["status"] in ("done", "failed", "canceled"):
        return _video_job_json(row)
    remote_id = str(row.get("remote_job_id") or "").strip()
    if not remote_id:
        return _video_job_json(row)

    res = await provider_client.query_video_generation(
        remote_id,
        api_base_override=row.get("provider_base") or None,
    )
    r_status = str(res.get("status") or "running")
    r_remote_status = str(res.get("remoteStatus") or r_status)
    r_progress = float(res.get("progress") or 0.0)
    r_video_url = res.get("videoUrl")
    r_error = res.get("error")

    if r_status == "succeeded":
        if r_video_url:
            return await _finalize_video_job_download(job_id, str(r_video_url))
        updated = _require_updated(
            db.update_video_job(
                job_id,
                status="failed",
                remote_status=r_remote_status,
                error="Provider reported success without returning a video URL.",
                finished_at=time.time(),
            ),
            "Video job",
        )
        payload = _video_job_json(updated)
        broker.publish("video_job", payload)
        return payload

    if r_status == "failed":
        updated = _require_updated(
            db.update_video_job(
                job_id,
                status="failed",
                remote_status=r_remote_status,
                error=r_error or "Video generation failed on provider.",
                finished_at=time.time(),
            ),
            "Video job",
        )
        payload = _video_job_json(updated)
        broker.publish("video_job", payload)
        return payload

    if r_status == "canceled":
        updated = _require_updated(
            db.update_video_job(
                job_id,
                status="canceled",
                remote_status=r_remote_status,
                finished_at=time.time(),
            ),
            "Video job",
        )
        payload = _video_job_json(updated)
        broker.publish("video_job", payload)
        return payload

    mapped_status = "running" if r_status == "running" else "queued"
    updated = _require_updated(
        db.update_video_job(
            job_id,
            status=mapped_status,
            remote_status=r_remote_status,
            progress=max(float(row.get("progress") or 0.0), r_progress),
            error=None,
        ),
        "Video job",
    )
    payload = _video_job_json(updated)
    broker.publish("video_job", payload)
    return payload


async def _poll_video_job(job_id: str) -> None:
    consecutive_errors = 0
    try:
        for _ in range(_VIDEO_MAX_POLLS):
            await asyncio.sleep(_VIDEO_POLL_INTERVAL_SECONDS)
            row = db.get_video_job(job_id)
            if not row or row["status"] in ("done", "failed", "canceled"):
                return
            try:
                payload = await _poll_video_job_once(job_id)
                consecutive_errors = 0
                if payload["status"] in ("done", "failed", "canceled"):
                    return
            except asyncio.CancelledError:
                raise
            except Exception as err:
                consecutive_errors += 1
                if consecutive_errors >= _VIDEO_MAX_POLL_ERRORS:
                    updated = db.update_video_job(
                        job_id,
                        status="failed",
                        error=str(err)[:300],
                        finished_at=time.time(),
                    )
                    if updated:
                        broker.publish("video_job", _video_job_json(updated))
                    return
        updated = db.update_video_job(
            job_id,
            status="failed",
            error="Timed out waiting for video generation to complete.",
            finished_at=time.time(),
        )
        if updated:
            broker.publish("video_job", _video_job_json(updated))
    except asyncio.CancelledError:
        pass
    finally:
        _video_job_tasks.pop(job_id, None)


# --- Video Projects & Scenebuilder ---
@router.get("/videos/projects")
async def list_video_projects() -> list[dict[str, Any]]:
    return [_video_project_json(r) for r in db.list_video_projects()]


@router.post("/videos/projects", status_code=201)
async def create_video_project(body: VideoProjectCreateBody) -> dict[str, Any]:
    folder = run_folder(body.folder) if body.folder else default_folder()
    row = db.insert_video_project(name=body.name or "Untitled Video", ratio=body.ratio, folder=folder)
    return _video_project_json(row)


@router.get("/videos/projects/{project_id}")
async def get_video_project(project_id: str) -> dict[str, Any]:
    return _video_project_json(_require_video_project(project_id))


@router.patch("/videos/projects/{project_id}")
async def patch_video_project(project_id: str, body: VideoProjectPatchBody) -> dict[str, Any]:
    _require_video_project(project_id)
    fields: dict[str, Any] = {}
    if body.name is not None:
        fields["name"] = body.name.strip()[:120] or "Untitled Video"
    if body.ratio is not None:
        fields["ratio"] = body.ratio
    if body.timeline is not None:
        fields["timeline"] = body.timeline
    if body.folder is not None:
        fields["folder"] = run_folder(body.folder) if body.folder else default_folder()
    updated = _require_updated(db.update_video_project(project_id, **fields), "Video project")
    return _video_project_json(updated)


@router.delete("/videos/projects/{project_id}", status_code=204)
async def delete_video_project(project_id: str, delete_videos: bool = False) -> Response:
    proj = _require_video_project(project_id)
    clips = db.list_video_jobs(limit=200, project_id=project_id)
    for clip in clips:
        if delete_videos:
            task = _video_job_tasks.pop(clip["id"], None)
            if task and not task.done():
                task.cancel()
            db.delete_video_job(clip["id"])
            thumb = config.VIDEO_JOBS_DIR / f"{clip['id']}.jpg"
            if thumb.is_file():
                await asyncio.to_thread(thumb.unlink, True)
            if clip.get("video_path"):
                try:
                    vp = files.safe_path(str(clip["video_path"]))
                    if vp.is_file() and vp.suffix.lower() in config.VIDEO_EXTENSIONS:
                        await asyncio.to_thread(vp.unlink, True)
                except HTTPException:
                    pass
        else:
            db.update_video_job(clip["id"], project_id=None)
    if delete_videos and proj.get("export_path"):
        try:
            ep = files.safe_path(str(proj["export_path"]))
            if ep.is_file() and ep.suffix.lower() in config.VIDEO_EXTENSIONS:
                await asyncio.to_thread(ep.unlink, True)
        except HTTPException:
            pass
    db.delete_video_project(project_id)
    return Response(status_code=204)


@router.post("/videos/projects/{project_id}/export")
async def export_video_project(project_id: str) -> dict[str, Any]:
    proj = _require_video_project(project_id)
    timeline = list(proj.get("timeline") or [])
    if not timeline:
        raise HTTPException(400, "Add at least one clip to Scenebuilder before exporting.")
    if not video_media.is_ffmpeg_available():
        raise HTTPException(400, "Sequence export requires FFmpeg and ffprobe in the container.")

    clip_paths: list[Path] = []
    for cid in timeline:
        job = db.get_video_job(cid)
        vp = job.get("video_path") if job else None
        if vp and Path(vp).is_file():
            clip_paths.append(Path(vp))
    if not clip_paths:
        raise HTTPException(400, "None of the timeline clips have a local MP4 file yet.")

    config.VIDEO_JOBS_DIR.mkdir(parents=True, exist_ok=True)
    staged_out = config.VIDEO_JOBS_DIR / f"export-{project_id}.mp4"
    ratio = str(proj.get("ratio") or "16:9")
    try:
        await asyncio.to_thread(video_media.stitch_clips, clip_paths, staged_out, ratio=ratio, fps=30)
    except (RuntimeError, ValueError) as err:
        raise HTTPException(400, str(err)) from err

    folder = Path(proj.get("folder") or default_folder())
    stem = re.sub(r"[\W_]+", "-", str(proj.get("name") or "sequence").lower()).strip("-")[:40] or "sequence"
    filename = f"{stem}-sequence-{time.strftime('%Y%m%d-%H%M%S')}.mp4"
    target = await asyncio.to_thread(files.save_video, staged_out, folder, filename)
    staged_out.unlink(missing_ok=True)

    w, h = video_media.video_dimensions(ratio)
    db.insert_asset(
        str(target),
        "video",
        w,
        h,
        False,
        {
            "kind": "video_sequence",
            "projectId": project_id,
            "name": target.name,
            "clipCount": len(clip_paths),
            "ratio": ratio,
            "createdAt": time.time(),
        },
    )
    updated = _require_updated(db.update_video_project(project_id, export_path=str(target)), "Video project")
    db.upsert_folder(str(folder), folder.name, touch=True)
    broker.publish("folder", {"path": str(folder)})
    return _video_project_json(updated)


# --- Director Prompt Enhancer ---
@router.post("/videos/enhance-prompt")
async def enhance_video_prompt(body: VideoEnhanceBody) -> dict[str, str]:
    raw = body.prompt.strip()
    if not raw:
        raise HTTPException(400, "Prompt cannot be empty")
    image_paths = [Path(require_asset(aid)["path"]) for aid in body.images[:3] if aid.strip()]
    cue = CAMERA_MOTION_CUES.get(body.cameraMotion, "")
    context_lines = [
        f"Mode: {body.mode} to video | Ratio: {body.ratio} | Duration: {body.duration}s",
    ]
    if cue:
        context_lines.append(f"Requested camera movement: {cue}")
    context_lines.append(f"User idea:\n{raw}")
    enhanced = await provider_client.enhance("\n".join(context_lines), image_paths, DIRECTOR_PROMPT_SYSTEM)
    return {"prompt": enhanced.strip() or raw}


# --- Video Clips / Generation Jobs ---
@router.get("/videos")
async def list_video_jobs(project_id: str | None = None, limit: int = 80) -> list[dict[str, Any]]:
    return [_video_job_json(r) for r in db.list_video_jobs(limit=limit, project_id=project_id)]


@router.post("/videos/generate", status_code=201)
async def generate_video_job(body: VideoGenerateBody) -> dict[str, Any]:
    raw_prompt = body.prompt.strip()
    if not raw_prompt:
        raise HTTPException(400, "Prompt cannot be empty")
    if body.projectId:
        _require_video_project(body.projectId)

    image_ids = [aid for aid in body.images[:3] if isinstance(aid, str) and aid.strip()] if body.mode != "text" else []
    image_paths: list[Path] = []
    for aid in image_ids:
        asset = require_asset(aid)
        image_paths.append(Path(asset["path"]))
    folder = run_folder(body.folder) if body.folder else default_folder()
    final_prompt = _apply_camera_cue(raw_prompt, body.cameraMotion)

    submitted = await provider_client.submit_video_generation(
        prompt=final_prompt,
        duration=body.duration,
        ratio=body.ratio,
        model=body.model,
        image_paths=image_paths,
    )
    init_status = str(submitted.get("status") or "queued")
    if init_status == "succeeded" and submitted.get("videoUrl"):
        local_status = "running"
    elif init_status == "running":
        local_status = "running"
    elif init_status == "failed":
        local_status = "failed"
    elif init_status == "canceled":
        local_status = "canceled"
    else:
        local_status = "queued"

    row = db.insert_video_job(
        project_id=body.projectId,
        mode=body.mode,
        camera_motion=body.cameraMotion,
        source_job_id=body.sourceJobId,
        remote_job_id=submitted.get("remoteJobId"),
        provider_base=str(submitted.get("providerBase") or ""),
        model=str(submitted.get("model") or ""),
        prompt=raw_prompt,
        ratio=body.ratio,
        duration=body.duration,
        assets=image_ids,
        status=local_status,
        remote_status=str(submitted.get("remoteStatus") or init_status),
        progress=float(submitted.get("progress") or 0.0),
        remote_video_url=submitted.get("videoUrl"),
        folder=folder,
        error=submitted.get("error"),
    )
    job_id = row["id"]
    if init_status == "succeeded" and submitted.get("videoUrl"):
        return await _finalize_video_job_download(job_id, str(submitted["videoUrl"]))

    payload = _video_job_json(row)
    broker.publish("video_job", payload)
    if local_status in ("queued", "running") and row.get("remote_job_id"):
        _video_job_tasks[job_id] = asyncio.create_task(_poll_video_job(job_id))
    return payload


@router.get("/videos/{job_id}")
async def get_video_job(job_id: str, refresh: bool = False) -> dict[str, Any]:
    row = _require_video_job(job_id)
    if refresh and row["status"] in ("queued", "running") and row.get("remote_job_id"):
        return await _poll_video_job_once(job_id)
    return _video_job_json(row)


@router.patch("/videos/{job_id}")
async def patch_video_job(job_id: str, body: VideoJobPatchBody) -> dict[str, Any]:
    _require_video_job(job_id)
    fields: dict[str, Any] = {}
    if body.favorite is not None:
        fields["favorite"] = body.favorite
    if body.projectId is not None:
        if body.projectId:
            _require_video_project(body.projectId)
            fields["project_id"] = body.projectId
        else:
            fields["project_id"] = None
    updated = _require_updated(db.update_video_job(job_id, **fields), "Video job")
    payload = _video_job_json(updated)
    broker.publish("video_job", payload)
    return payload


@router.post("/videos/{job_id}/extract-frame")
async def extract_video_frame(job_id: str, body: VideoExtractFrameBody | None = None) -> dict[str, Any]:
    row = _require_video_job(job_id)
    video_path_raw = row.get("video_path")
    if not video_path_raw or not Path(video_path_raw).is_file():
        raise HTTPException(400, "Clip does not have a local MP4 file yet.")
    if not video_media.is_ffmpeg_available():
        raise HTTPException(400, "Frame extraction requires FFmpeg in the container.")

    position: Literal["last", "first"] = body.position if body else "last"
    config.UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    target = config.UPLOADS_DIR / f"{db.new_id()}.png"
    ok = await asyncio.to_thread(video_media.extract_frame, Path(video_path_raw), target, position=position)
    if not ok:
        target.unlink(missing_ok=True)
        raise HTTPException(400, "Could not extract frame from video clip.")
    width, height, alpha = await asyncio.to_thread(files.open_image, target)
    name = f"{position}-frame-{job_id[:6]}.png"
    asset = db.insert_asset(
        str(target),
        "upload",
        width,
        height,
        alpha,
        {"name": name, "sourceJobId": job_id, "framePosition": position},
    )
    return asset_json(asset)


@router.post("/videos/{job_id}/poll")
async def poll_video_job(job_id: str) -> dict[str, Any]:
    _require_video_job(job_id)
    return await _poll_video_job_once(job_id)


@router.post("/videos/{job_id}/cancel")
async def cancel_video_job(job_id: str) -> dict[str, Any]:
    row = _require_video_job(job_id)
    task = _video_job_tasks.pop(job_id, None)
    if task and not task.done():
        task.cancel()
    if row["status"] in ("queued", "running"):
        remote_id = str(row.get("remote_job_id") or "").strip()
        if remote_id:
            await provider_client.cancel_video_generation(remote_id, api_base_override=row.get("provider_base") or None)
        row = _require_updated(
            db.update_video_job(job_id, status="canceled", remote_status="canceled", finished_at=time.time()),
            "Video job",
        )
    payload = _video_job_json(row)
    broker.publish("video_job", payload)
    return payload


@router.delete("/videos/{job_id}", status_code=204)
async def delete_video_job(job_id: str, delete_video: bool = False) -> Response:
    row = _require_video_job(job_id)
    task = _video_job_tasks.pop(job_id, None)
    if task and not task.done():
        task.cancel()
    _remove_job_from_timelines(job_id)
    db.delete_video_job(job_id)
    thumb = config.VIDEO_JOBS_DIR / f"{job_id}.jpg"
    if thumb.is_file():
        await asyncio.to_thread(thumb.unlink, True)
    if delete_video and row.get("video_path"):
        try:
            vp = files.safe_path(str(row["video_path"]))
            if vp.is_file() and vp.suffix.lower() in config.VIDEO_EXTENSIONS:
                await asyncio.to_thread(vp.unlink, True)
        except HTTPException:
            pass
    return Response(status_code=204)


# ---------- live events ----------
@router.get("/events")
async def events() -> StreamingResponse:
    return StreamingResponse(
        broker.stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
    )
