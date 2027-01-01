"""HTTP API. Shapes match frontend/src/lib/api.ts."""

import asyncio
import hashlib
import json
import re
import shutil
import time
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from . import config, db, files, prompt_hub, starters, tts, video3d
from .events import broker
from .executor import GraphError, asset_json, executor
from .provider import ProviderError, ProviderMode, provider_client, save_provider_config

router = APIRouter(prefix="/api")

Aspect = Literal["auto", "1:1", "4:3", "3:4", "4:5", "3:2", "2:3", "16:9", "9:16"]
Quality = Literal["fast", "standard", "best"]
NODE_TYPES = {"image", "kol", "product", "generate", "removeBackground", "promptPlan", "video3d", "note"}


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
    kind: Literal["github_json", "huggingface", "custom_json", "civitai", "mcp"]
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
    copyKeyFrom: Literal["llm", "image"] | None = None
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
    multiImageEdit: bool | None = None
    maxConcurrency: int | None = Field(None, ge=1, le=12)
    llm: EndpointSettingsPatch | None = None
    image: EndpointSettingsPatch | None = None


class SettingsBody(BaseModel):
    defaultFolder: str | None = Field(None, min_length=1, max_length=4096)
    provider: ProviderSettingsPatch | None = None


class ProviderModelsRequest(BaseModel):
    kind: Literal["llm", "image"] | None = None
    copyKeyFrom: Literal["llm", "image"] | None = None
    providerMode: ProviderMode | None = None
    apiBase: str | None = Field(None, max_length=2048)
    apiKey: str | None = Field(None, max_length=4096)


class ProviderTestRequest(BaseModel):
    kind: Literal["text", "image"] = "text"


class WorkflowBody(BaseModel):
    name: str | None = None
    graph: dict[str, Any] | None = None
    folder: str | None = None
    starter: Literal["blank", "combine", "cutout", "social_set", "video_3d"] | None = None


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
    kind: Literal["text", "image"] = body.kind if body is not None else "text"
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


@router.post("/workflows/{workflow_id}/run")
async def run_workflow(workflow_id: str) -> dict:
    row = get_workflow(workflow_id)
    return start_run(
        json.loads(row["graph"]),
        kind="workflow",
        name=row["name"],
        folder=run_folder(row["folder"]),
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


# ---------- 3D video studio ----------
Video3DAspect = Literal["9:16", "3:4", "4:5", "1:1", "4:3", "16:9"]
Video3DStyle = Literal["editorial", "photo_motion"]
Video3DBgm = Literal["upbeat", "ambient", "custom", "none"]
_video3d_tasks: dict[str, asyncio.Task[None]] = {}


class SceneImageBody(BaseModel):
    prompt: str | None = Field(default=None, max_length=2000)
    assetId: str | None = Field(default=None, max_length=120)
    size: Literal["1k", "2k"] = "1k"
    quality: Quality = "standard"


class BatchSceneImagesBody(BaseModel):
    onlyMissing: bool = True
    size: Literal["1k", "2k"] = "1k"
    quality: Quality = "standard"


class Video3DCreateBody(BaseModel):
    name: str | None = Field(None, max_length=120)
    idea: str = Field("", max_length=8000)
    style: Video3DStyle = "editorial"
    aspect: Video3DAspect = "9:16"
    duration: float = Field(45.0, ge=4.0, le=120.0)
    fps: int = Field(30, ge=12, le=60)
    assets: list[str] = Field(default_factory=list)
    voice: str = Field(tts.DEFAULT_VOICE, max_length=180)
    voiceRate: str = Field("+0%", max_length=16)
    bgm: Video3DBgm = "ambient"
    hud: bool = False
    captions: bool = False
    folder: str | None = None


class Video3DPatchBody(BaseModel):
    name: str | None = Field(None, max_length=120)
    idea: str | None = Field(None, max_length=8000)
    style: Video3DStyle | None = None
    aspect: Video3DAspect | None = None
    duration: float | None = Field(None, ge=4.0, le=120.0)
    fps: int | None = Field(None, ge=12, le=60)
    assets: list[str] | None = None
    script: list[dict[str, Any]] | None = None
    audioAsset: str | None = None
    voice: str | None = Field(None, max_length=180)
    voiceRate: str | None = Field(None, max_length=16)
    bgm: Video3DBgm | None = None
    hud: bool | None = None
    captions: bool | None = None
    folder: str | None = None


class TtsPreviewBody(BaseModel):
    voice: str = Field(..., min_length=1, max_length=180)
    rate: str = Field("+0%", max_length=16)
    text: str | None = Field(None, max_length=320)


def _require_video3d(project_id: str) -> dict[str, Any]:
    row = db.get_video3d(project_id)
    if not row:
        raise HTTPException(404, "3D video project not found")
    return row


def _video3d_scene_asset_map(scenes: list[dict[str, Any]]) -> dict[str, Path]:
    scene_ids = list({str(sc.get("imageAssetId") or "").strip() for sc in scenes if sc.get("imageAssetId")})
    if not scene_ids:
        return {}
    found = db.assets_by_ids(scene_ids)
    return {aid: Path(found[aid]["path"]) for aid in scene_ids if aid in found and Path(found[aid]["path"]).is_file()}


def _video3d_json(row: dict[str, Any]) -> dict[str, Any]:
    asset_ids = [aid for aid in row.get("assets") or [] if isinstance(aid, str)]
    raw_scenes = list(row.get("script") or [])
    scene_asset_ids = [str(sc.get("imageAssetId") or "").strip() for sc in raw_scenes if sc.get("imageAssetId")]
    found = db.assets_by_ids(list(dict.fromkeys([*asset_ids, *scene_asset_ids])))
    asset_list = [asset_json(found[aid]) for aid in asset_ids if aid in found and Path(found[aid]["path"]).is_file()]
    enriched_scenes: list[dict[str, Any]] = []
    for sc in raw_scenes:
        if not isinstance(sc, dict):
            continue
        aid = str(sc.get("imageAssetId") or "").strip()
        if aid and aid in found and Path(found[aid]["path"]).is_file():
            asset_path = found[aid]["path"]
            enriched_scenes.append({**sc, "imageUrl": files.file_url(asset_path), "imageThumbUrl": files.thumb_url(asset_path)})
        else:
            enriched_scenes.append(dict(sc))
    video_path = row.get("video_path")
    thumb_path = row.get("thumb_path")
    sheet_path = row.get("sheet_path")
    ws_index = video3d.workspace_dir(row["id"]) / "case" / "index.html"
    return {
        "id": row["id"],
        "name": row["name"],
        "idea": row["idea"],
        "style": video3d.normalize_style(row.get("style")),
        "aspect": row["aspect"],
        "duration": row["duration"],
        "fps": row["fps"],
        "assets": asset_list,
        "script": enriched_scenes,
        "audioAsset": row.get("audio_asset"),
        "voice": tts.normalize_voice(row.get("voice")),
        "voiceRate": row.get("voice_rate") or "+6%",
        "bgm": row.get("bgm") or "upbeat",
        "hud": bool(row.get("hud", True)),
        "captions": bool(row.get("captions")),
        "status": row["status"],
        "progress": float(row.get("progress") or 0.0),
        "error": row.get("error"),
        "videoUrl": files.file_url(video_path) if video_path and Path(video_path).is_file() else None,
        "thumbUrl": files.file_url(thumb_path) if thumb_path and Path(thumb_path).is_file() else None,
        "sheetUrl": files.file_url(sheet_path) if sheet_path and Path(sheet_path).is_file() else None,
        "sceneUrl": f"/api/video3d/{row['id']}/scene/case/index.html" if ws_index.is_file() else None,
        "folder": row.get("folder"),
        "groupId": row.get("group_id"),
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


def _video3d_asset_paths(row: dict[str, Any]) -> list[Path]:
    asset_ids = [aid for aid in row.get("assets") or [] if isinstance(aid, str)]
    found = db.assets_by_ids(asset_ids)
    return [Path(found[aid]["path"]) for aid in asset_ids if aid in found and Path(found[aid]["path"]).is_file()]


@router.get("/video3d/presets")
async def video3d_presets() -> dict[str, Any]:
    return {
        "presets": video3d.list_presets(),
        "voices": tts.list_voice_options(),
        "bgmOptions": tts.BGM_OPTIONS,
        "ttsAvailable": tts.is_tts_available(),
        "playwrightAvailable": video3d.is_playwright_available(),
        "ffmpegAvailable": video3d.is_ffmpeg_available(),
    }


@router.post("/video3d/tts-preview")
async def video3d_tts_preview(body: TtsPreviewBody) -> Response:
    if body.voice == "none" or not tts.is_valid_voice(body.voice):
        raise HTTPException(400, "Chọn một giọng đọc hợp lệ để nghe thử.")
    try:
        audio = await tts.synthesize_preview(body.voice, body.rate, body.text)
    except RuntimeError as err:
        raise HTTPException(400, str(err)) from err
    return Response(content=audio, media_type="audio/mpeg")


@router.get("/video3d")
async def video3d_list() -> list[dict[str, Any]]:
    return [_video3d_json(r) for r in db.list_video3d()]


@router.post("/video3d", status_code=201)
async def video3d_create(body: Video3DCreateBody) -> dict[str, Any]:
    folder = run_folder(body.folder) if body.folder else default_folder()
    row = db.insert_video3d(
        name=body.name or "Untitled Video",
        idea=body.idea,
        style=video3d.normalize_style(body.style),
        aspect=body.aspect,
        duration=body.duration,
        fps=body.fps,
        assets=body.assets[:8],
        voice=tts.normalize_voice(body.voice),
        voice_rate=body.voiceRate,
        bgm=body.bgm,
        hud=body.hud,
        captions=body.captions,
        folder=folder,
    )
    return _video3d_json(row)


@router.get("/video3d/{project_id}")
async def video3d_get(project_id: str) -> dict[str, Any]:
    return _video3d_json(_require_video3d(project_id))


@router.patch("/video3d/{project_id}")
async def video3d_patch(project_id: str, body: Video3DPatchBody) -> dict[str, Any]:
    _require_video3d(project_id)
    fields: dict[str, Any] = {}
    if body.name is not None:
        fields["name"] = body.name.strip()[:120] or "Untitled 3D Video"
    if body.idea is not None:
        fields["idea"] = body.idea
    if body.style is not None:
        fields["style"] = video3d.normalize_style(body.style)
    if body.aspect is not None:
        fields["aspect"] = body.aspect
    if body.duration is not None:
        fields["duration"] = float(body.duration)
    if body.fps is not None:
        fields["fps"] = int(body.fps)
    if body.assets is not None:
        fields["assets"] = body.assets[:8]
    if body.script is not None:
        fields["script"] = body.script
    if body.audioAsset is not None:
        fields["audio_asset"] = body.audioAsset
    if body.voice is not None and tts.is_valid_voice(body.voice):
        fields["voice"] = body.voice
    elif body.voice is not None:
        fields["voice"] = tts.normalize_voice(body.voice)
    if body.voiceRate is not None:
        fields["voice_rate"] = body.voiceRate
    if body.bgm is not None:
        fields["bgm"] = body.bgm
    if body.hud is not None:
        fields["hud"] = body.hud
    if body.captions is not None:
        fields["captions"] = body.captions
    if body.folder is not None:
        fields["folder"] = run_folder(body.folder) if body.folder else default_folder()
    updated = _require_updated(db.update_video3d(project_id, **fields), "Video project")
    return _video3d_json(updated)


@router.delete("/video3d/{project_id}", status_code=204)
async def video3d_delete(project_id: str, delete_video: bool = False) -> Response:
    row = _require_video3d(project_id)
    task = _video3d_tasks.pop(project_id, None)
    if task and not task.done():
        task.cancel()
    db.delete_video3d(project_id)
    ws = video3d.workspace_dir(project_id).resolve()
    if ws.is_dir() and ws.is_relative_to(config.VIDEO3D_DIR.resolve()):
        await asyncio.to_thread(shutil.rmtree, ws, True)
    if delete_video and row.get("video_path"):
        try:
            vp = files.safe_path(str(row["video_path"]))
            if vp.is_file() and vp.suffix.lower() in config.VIDEO_EXTENSIONS:
                await asyncio.to_thread(vp.unlink, True)
        except HTTPException:
            pass
    return Response(status_code=204)


@router.post("/video3d/{project_id}/script")
async def video3d_generate_script(project_id: str) -> dict[str, Any]:
    row = _require_video3d(project_id)
    idea = str(row.get("idea") or "").strip()
    if not idea:
        raise HTTPException(400, "Write a video idea before generating a script")
    db.update_video3d(project_id, status="scripting", progress=0.1, error=None)
    broker.publish("video3d", _video3d_json(_require_video3d(project_id)))
    try:
        scenes = await video3d.generate_script(
            idea=idea,
            style=row["style"],
            aspect=row["aspect"],
            duration=float(row["duration"]),
            image_paths=_video3d_asset_paths(row),
        )
    except (ProviderError, ValueError) as err:
        db.update_video3d(project_id, status="failed", error=str(err))
        broker.publish("video3d", _video3d_json(_require_video3d(project_id)))
        raise HTTPException(400, str(err)) from err
    updated = _require_updated(db.update_video3d(project_id, script=scenes, status="scripted", progress=0.25, error=None), "Video project")
    payload = _video3d_json(updated)
    broker.publish("video3d", payload)
    return payload


@router.post("/video3d/{project_id}/audio")
async def video3d_upload_audio(project_id: str, file: Annotated[UploadFile, File()]) -> dict[str, Any]:
    _require_video3d(project_id)
    suffix = Path(file.filename or "bgm.mp3").suffix.lower()
    if suffix not in tts.ALLOWED_AUDIO_EXTENSIONS:
        raise HTTPException(400, "Upload an MP3, WAV, M4A, AAC, or OGG audio file")
    ws = video3d.workspace_dir(project_id)
    ws.mkdir(parents=True, exist_ok=True)
    dest = ws / f"bgm_custom{suffix}"
    max_audio_bytes = 25 * 1024 * 1024
    buf = bytearray()
    while chunk := await file.read(1024 * 1024):
        buf.extend(chunk)
        if len(buf) > max_audio_bytes:
            raise HTTPException(400, "Audio file must be under 25 MB")
    dest.write_bytes(buf)
    updated = _require_updated(db.update_video3d(project_id, audio_asset=str(dest), bgm="custom"), "Video project")
    return _video3d_json(updated)


async def _generate_single_scene_image(
    row: dict[str, Any],
    scenes: list[dict[str, Any]],
    pos: int,
    *,
    prompt_override: str | None = None,
    size: Literal["1k", "2k"] = "1k",
    quality: Quality = "standard",
) -> list[dict[str, Any]]:
    scene = dict(scenes[pos])
    prompt_text = (
        str(prompt_override).strip()
        if prompt_override and prompt_override.strip()
        else str(scene.get("imagePrompt") or scene.get("visual") or row.get("idea") or "").strip()
    )
    if not prompt_text:
        raise HTTPException(400, "Nhập prompt ảnh phân cảnh trước khi tạo ảnh")
    ref_paths = _video3d_asset_paths(row)
    ref_labels = [f"PRODUCT {i + 1}" for i in range(len(ref_paths))]
    try:
        generated = await provider_client.generate(
            prompt=prompt_text,
            image_paths=ref_paths,
            image_labels=ref_labels,
            aspect=str(row.get("aspect") or "9:16"),
            size=size,
            quality=quality,
            count=1,
            transparent=False,
        )
    except ProviderError as err:
        raise HTTPException(400, str(err)) from err
    if not generated:
        raise HTTPException(400, "Provider không trả về ảnh")
    folder = Path(row.get("folder") or default_folder())
    stem = re.sub(r"[\W_]+", "-", f"{row.get('name') or 'video'}-s{scene.get('index', pos + 1)}".lower()).strip("-")[:48] or "scene"
    filename = f"{stem}-{time.strftime('%Y%m%d-%H%M%S')}.png"
    meta = {
        "kind": "generate",
        "prompt": prompt_text,
        "aspect": row.get("aspect") or "9:16",
        "size": size,
        "quality": quality,
        "projectId": row["id"],
        "sceneIndex": scene.get("index", pos + 1),
        "createdAt": time.time(),
    }
    target, width, height, alpha = await asyncio.to_thread(files.save_result, generated[0], folder, filename, meta, False)
    asset = db.insert_asset(str(target), "generated", width, height, alpha, {**meta, "width": width, "height": height})
    db.upsert_folder(str(folder), folder.name, touch=True)
    broker.publish("folder", {"path": str(folder)})
    scene["imageAssetId"] = asset["id"]
    if prompt_override and prompt_override.strip():
        scene["imagePrompt"] = prompt_override.strip()
    next_scenes = list(scenes)
    next_scenes[pos] = scene
    return next_scenes


@router.post("/video3d/{project_id}/scenes/{scene_index}/image")
async def video3d_scene_image(project_id: str, scene_index: int, body: SceneImageBody | None = None) -> dict[str, Any]:
    row = _require_video3d(project_id)
    scenes = [dict(sc) for sc in (row.get("script") or []) if isinstance(sc, dict)]
    if not scenes:
        raise HTTPException(400, "Dự án chưa có phân cảnh nào")
    pos = next((i for i, sc in enumerate(scenes) if int(sc.get("index") or (i + 1)) == scene_index), None)
    if pos is None:
        raise HTTPException(404, f"Không tìm thấy phân cảnh số {scene_index}")
    req = body or SceneImageBody()
    if req.assetId is not None:
        asset = require_asset(req.assetId)
        scenes[pos]["imageAssetId"] = asset["id"]
        if req.prompt is not None and req.prompt.strip():
            scenes[pos]["imagePrompt"] = req.prompt.strip()
        updated = _require_updated(db.update_video3d(project_id, script=scenes), "Video project")
        payload = _video3d_json(updated)
        broker.publish("video3d", payload)
        return payload

    next_scenes = await _generate_single_scene_image(
        row,
        scenes,
        pos,
        prompt_override=req.prompt,
        size=req.size,
        quality=req.quality,
    )
    updated = _require_updated(db.update_video3d(project_id, script=next_scenes), "Video project")
    payload = _video3d_json(updated)
    broker.publish("video3d", payload)
    return payload


@router.post("/video3d/{project_id}/scene-images")
async def video3d_scene_images_batch(project_id: str, body: BatchSceneImagesBody | None = None) -> dict[str, Any]:
    row = _require_video3d(project_id)
    scenes = [dict(sc) for sc in (row.get("script") or []) if isinstance(sc, dict)]
    if not scenes:
        raise HTTPException(400, "Dự án chưa có phân cảnh nào")
    req = body or BatchSceneImagesBody()
    existing_map = _video3d_scene_asset_map(scenes)
    current_scenes = scenes
    for pos, sc in enumerate(scenes):
        aid = str(sc.get("imageAssetId") or "").strip()
        if req.onlyMissing and aid and aid in existing_map:
            continue
        current_scenes = await _generate_single_scene_image(
            row,
            current_scenes,
            pos,
            size=req.size,
            quality=req.quality,
        )
        updated_step = _require_updated(db.update_video3d(project_id, script=current_scenes), "Video project")
        broker.publish("video3d", _video3d_json(updated_step))
    return _video3d_json(_require_video3d(project_id))


@router.post("/video3d/{project_id}/generate")
async def video3d_generate_scene(project_id: str) -> dict[str, Any]:
    row = _require_video3d(project_id)
    idea = str(row.get("idea") or "").strip() or "3D Studio Motion showcase"
    scenes = row.get("script") or []
    if not scenes:
        raise HTTPException(400, "Generate or add at least one storyboard scene first")

    db.update_video3d(project_id, status="generating", progress=0.35, error=None)
    broker.publish("video3d", _video3d_json(_require_video3d(project_id)))
    try:
        result = await video3d.build_and_validate_scene(
            project_id=project_id,
            idea=idea,
            style=row["style"],
            scenes=scenes,
            aspect=row["aspect"],
            duration=float(row["duration"]),
            fps=int(row["fps"]),
            hud=bool(row.get("hud", False)),
            asset_paths=_video3d_asset_paths(row),
            scene_asset_map=_video3d_scene_asset_map(scenes),
        )
    except (ProviderError, ValueError, RuntimeError) as err:
        db.update_video3d(project_id, status="failed", error=str(err))
        broker.publish("video3d", _video3d_json(_require_video3d(project_id)))
        raise HTTPException(400, str(err)) from err

    fields: dict[str, Any] = {
        "status": "ready",
        "progress": 0.5,
        "error": result.get("warning"),
    }
    if result.get("firstFrame"):
        fields["thumb_path"] = result["firstFrame"]
    if result.get("sheet"):
        fields["sheet_path"] = result["sheet"]
    updated = _require_updated(db.update_video3d(project_id, **fields), "Video project")
    payload = _video3d_json(updated)
    broker.publish("video3d", payload)
    return payload


async def _run_video3d_render(project_id: str, *, reuse_voice_path: Path | None = None) -> None:
    row = _require_video3d(project_id)
    ws = video3d.workspace_dir(project_id)
    folder = Path(row.get("folder") or default_folder())
    loop = asyncio.get_running_loop()

    def _on_progress(frac: float) -> None:
        pct = round(min(0.98, max(0.05, frac)), 3)

        def _apply() -> None:
            db.update_video3d(project_id, progress=pct)
            broker.publish("video3d", {"id": project_id, "status": "rendering", "progress": pct})

        loop.call_soon_threadsafe(_apply)

    try:
        scenes = list(row.get("script") or [])
        duration = float(row.get("duration") or 8.0)
        voice = str(row.get("voice") or "none")
        voice_rate = str(row.get("voice_rate") or "+0%")
        bgm_mode = str(row.get("bgm") or "upbeat")
        hud_enabled = bool(row.get("hud", True))
        voice_path: Path | None = None

        if reuse_voice_path is not None and reuse_voice_path.is_file():
            ws.mkdir(parents=True, exist_ok=True)
            copied_voice = ws / "voiceover.mp3"
            if reuse_voice_path.resolve() != copied_voice.resolve():
                await asyncio.to_thread(shutil.copy2, reuse_voice_path, copied_voice)
            voice_path = copied_voice
            w, h = video3d.video_dimensions(row["aspect"])
            clamped_fps = max(12, min(60, int(row["fps"])))
            frames = max(clamped_fps, int(round(duration * clamped_fps)))
            video3d.write_scene_workspace(
                ws,
                settings={
                    "width": w,
                    "height": h,
                    "fps": clamped_fps,
                    "frames": frames,
                    "hud": hud_enabled,
                    "style": video3d.normalize_style(row.get("style")),
                },
                scenes=scenes,
                asset_paths=_video3d_asset_paths(row),
                scene_asset_map=_video3d_scene_asset_map(scenes),
            )
            db.update_video3d(project_id, progress=0.14)
        elif voice != "none" and scenes and tts.is_tts_available():
            broker.publish("video3d", {"id": project_id, "status": "rendering", "progress": 0.04})
            vo = await tts.synthesize_storyboard_voiceover(
                scenes,
                voice=voice,
                rate=voice_rate,
                work_dir=ws,
                on_progress=lambda frac: _on_progress(0.04 + 0.14 * frac),
            )
            voice_path = Path(vo["audioPath"])
            scenes = list(vo["scenes"])
            duration = float(vo["duration"])
            w, h = video3d.video_dimensions(row["aspect"])
            clamped_fps = max(12, min(60, int(row["fps"])))
            frames = max(clamped_fps, int(round(duration * clamped_fps)))
            video3d.write_scene_workspace(
                ws,
                settings={
                    "width": w,
                    "height": h,
                    "fps": clamped_fps,
                    "frames": frames,
                    "hud": hud_enabled,
                    "style": video3d.normalize_style(row.get("style")),
                },
                scenes=scenes,
                asset_paths=_video3d_asset_paths(row),
                scene_asset_map=_video3d_scene_asset_map(scenes),
            )
            db.update_video3d(project_id, script=scenes, duration=duration, progress=0.14)

        bgm_path: Path | None = None
        if bgm_mode == "custom" and row.get("audio_asset"):
            candidate = Path(str(row["audio_asset"]))
            if candidate.is_file():
                bgm_path = candidate
        elif bgm_mode in ("upbeat", "ambient"):
            bgm_path = await asyncio.to_thread(tts.generate_builtin_bgm, bgm_mode, duration + 1.0, ws / f"bgm_{bgm_mode}.mp3")

        sfx_path = await asyncio.to_thread(tts.generate_sfx_track, scenes, duration, ws / "sfx.mp3")

        rendered = await asyncio.to_thread(
            video3d.render_scene,
            ws,
            "video",
            captions=bool(row.get("captions")),
            hud=hud_enabled,
            scenes=scenes,
            audio_path=voice_path,
            bgm_path=bgm_path,
            sfx_path=sfx_path,
            on_progress=lambda frac: _on_progress(0.14 + 0.84 * frac),
        )
        stem = re.sub(r"[\W_]+", "-", str(row["name"]).lower()).strip("-")[:40] or "video3d"
        filename = f"{stem}-{time.strftime('%Y%m%d-%H%M%S')}.mp4"
        target = await asyncio.to_thread(files.save_video, Path(rendered["video"]), folder, filename)
        w, h = video3d.video_dimensions(row["aspect"])
        db.insert_asset(
            str(target),
            "video",
            w,
            h,
            False,
            {
                "kind": "video3d",
                "projectId": project_id,
                "name": target.name,
                "style": video3d.normalize_style(row.get("style")),
                "aspect": row["aspect"],
                "duration": duration,
                "fps": row["fps"],
                "voice": voice,
                "bgm": bgm_mode,
                "createdAt": time.time(),
            },
        )
        updated = _require_updated(
            db.update_video3d(
                project_id,
                status="done",
                progress=1.0,
                error=None,
                video_path=str(target),
                thumb_path=rendered.get("firstFrame"),
                sheet_path=rendered.get("sheet"),
            ),
            "Video project",
        )
        db.upsert_folder(str(folder), folder.name, touch=True)
        broker.publish("folder", {"path": str(folder)})
        broker.publish("video3d", _video3d_json(updated))
    except Exception as err:
        db.update_video3d(project_id, status="failed", error=str(err))
        row_after = db.get_video3d(project_id)
        if row_after:
            broker.publish("video3d", _video3d_json(row_after))
    finally:
        _video3d_tasks.pop(project_id, None)


@router.post("/video3d/{project_id}/render")
async def video3d_render(project_id: str) -> dict[str, Any]:
    row = _require_video3d(project_id)
    case_dir = video3d.workspace_dir(project_id) / "case"
    if not (case_dir / "host.js").is_file() or not (case_dir / "index.html").is_file():
        raise HTTPException(400, "Build the video scene before rendering MP4")
    if not video3d.is_playwright_available() or not video3d.is_ffmpeg_available():
        raise HTTPException(400, "MP4 rendering requires Playwright Chromium and FFmpeg in the container")
    existing = _video3d_tasks.get(project_id)
    if existing and not existing.done():
        return _video3d_json(row)
    updated = _require_updated(db.update_video3d(project_id, status="rendering", progress=0.02, error=None), "Video project")
    payload = _video3d_json(updated)
    broker.publish("video3d", payload)
    _video3d_tasks[project_id] = asyncio.create_task(_run_video3d_render(project_id))
    return payload


@router.get("/video3d/{project_id}/scene/{file_path:path}")
async def video3d_scene_file(project_id: str, file_path: str) -> FileResponse:
    if ".." in Path(file_path).parts or file_path.startswith("/"):
        raise HTTPException(403, "Invalid scene file path")
    normalized = file_path.lstrip("/")
    ws = video3d.workspace_dir(project_id).resolve()
    target = (ws / normalized).resolve()
    allowed = any(target.is_relative_to(ws / sub) for sub in ("case", "assets"))
    allowed_suffixes = {".html", ".js", ".mjs", ".css", ".json", ".png", ".jpg", ".jpeg", ".webp"}
    if not allowed or target.suffix.lower() not in allowed_suffixes:
        raise HTTPException(403, "Scene file access denied")
    if not target.is_file():
        raise HTTPException(404, "Scene file not found")
    media_type = "text/javascript" if target.suffix.lower() in {".js", ".mjs"} else None
    return FileResponse(target, media_type=media_type)


# ---------- live events ----------
@router.get("/events")
async def events() -> StreamingResponse:
    return StreamingResponse(
        broker.stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
    )
