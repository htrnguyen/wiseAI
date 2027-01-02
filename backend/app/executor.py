"""Persisted run-graph scheduler backed by the LiteLLM multi-provider client."""

import asyncio
import json
import logging
import re
import time
import unicodedata
from pathlib import Path
from typing import Any, Literal

from fastapi import HTTPException

from . import config, db, files, video_media, workflow_media
from .events import broker
from .provider import ProviderError, load_provider_config, provider_client

log = logging.getLogger("studio.executor")
ACTIVE = ("queued", "running")
ENDED = ("failed", "skipped", "canceled")
RESTART_MESSAGE = "Interrupted by an app restart"
REMOVE_BACKGROUND_PROMPT = "Remove the background cleanly and preserve the subject, outputting a PNG with transparent background."
SOURCE_NODE_TYPES = ("image", "kol", "product")
VIDEO_PRODUCING_TYPES = ("video", "stitchVideo")
TEXT_ONLY_WORK_TYPES = ("promptPlan", "socialCopy")
WORK_NODE_TYPES = (
    "generate",
    "removeBackground",
    "promptPlan",
    "video",
    "extractFrame",
    "stitchVideo",
    "bannerOverlay",
    "resizeCrop",
    "socialCopy",
)
VALID_VIDEO_RATIOS = ("9:16", "3:4", "4:5", "1:1", "4:3", "16:9")
MAX_KOL_ASSETS = 3
MAX_PRODUCT_ASSETS = 5

SOCIAL_COPY_SYSTEM = """You are a senior social-commerce copywriter writing high-converting posts for Vietnamese and global brands.
Preserve the user's language (default to natural Vietnamese when the brief is in Vietnamese or empty).
Use any attached reference images, product notes, and KOL notes to keep claims accurate and specific.
Return ONLY valid JSON with no markdown fences or extra text in this exact structure:
{
  "hooks": ["hook 1 (short scroll-stopper)", "hook 2", "hook 3"],
  "caption": "complete engaging caption tailored to the platform and tone",
  "cta": "single clear call-to-action line",
  "hashtags": ["#tag1", "#tag2", "#tag3", "#tag4", "#tag5"]
}"""


def _parse_social_copy(raw: str, platform: str, tone: str) -> dict[str, Any]:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE).strip()
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        try:
            parsed = json.loads(text[start : end + 1], strict=False)
            if isinstance(parsed, dict):
                hooks = [str(h).strip() for h in (parsed.get("hooks") or []) if str(h).strip()][:5]
                hashtags = [
                    str(tag).strip() if str(tag).strip().startswith("#") else f"#{str(tag).strip()}"
                    for tag in (parsed.get("hashtags") or [])
                    if str(tag).strip()
                ][:12]
                caption = str(parsed.get("caption") or "").strip()
                cta = str(parsed.get("cta") or "").strip()
                if caption or hooks:
                    return {
                        "platform": platform,
                        "tone": tone,
                        "hooks": hooks,
                        "caption": caption or text,
                        "cta": cta,
                        "hashtags": hashtags,
                    }
        except json.JSONDecodeError:
            pass
    return {"platform": platform, "tone": tone, "hooks": [], "caption": text, "cta": "", "hashtags": []}


class GraphError(ValueError):
    """The graph can't run as it is; the message is shown to the user."""


def node_units(node: dict) -> int:
    ntype = node["type"]
    data = node.get("data") or {}
    if ntype == "generate":
        return max(1, min(4, int(data.get("count") or 1)))
    if ntype == "resizeCrop":
        ratios = data.get("ratios")
        return max(1, min(6, len(ratios) if isinstance(ratios, list) and ratios else 1))
    return 1 if ntype in ("removeBackground", "video", "extractFrame", "stitchVideo", "bannerOverlay") else 0


def _edge_groups(node: dict, edges: list[dict], nodes: dict[str, dict]) -> tuple[list[str], list[dict]]:
    """Split incoming sources into image-producing node IDs (in order) and promptPlan edges."""
    image_sources: list[str] = []
    prompt_edges: list[dict] = []
    for edge in edges:
        if edge["target"] != node["id"]:
            continue
        source_id = edge["source"]
        source = nodes.get(source_id)
        if not source:
            continue
        if source.get("type") == "promptPlan":
            prompt_edges.append(edge)
        elif source_id not in image_sources:
            image_sources.append(source_id)
    preferred = [source for source in (node.get("data") or {}).get("inputs") or [] if source in image_sources]
    ordered_images = preferred + [source for source in image_sources if source not in preferred]
    return ordered_images, prompt_edges


def _effective_image_sources(node: dict, edges: list[dict], nodes: dict[str, dict]) -> tuple[list[str], list[dict]]:
    """Return effective image source IDs (inheriting Prompt Engine refs for generate nodes) and prompt edges."""
    direct_images, prompt_edges = _edge_groups(node, edges, nodes)
    if node.get("type") != "generate" or not prompt_edges:
        return direct_images, prompt_edges
    combined: list[str] = []
    for edge in prompt_edges:
        src = nodes.get(edge["source"])
        if src and src.get("type") == "promptPlan":
            inherited_images, _ = _edge_groups(src, edges, nodes)
            for sid in inherited_images:
                if sid not in combined:
                    combined.append(sid)
    for sid in direct_images:
        if sid not in combined:
            combined.append(sid)
    return combined, prompt_edges


def _parse_prompt_list(raw: str, expected: int) -> list[str]:
    text = raw.strip()
    tag_matches = re.findall(r"<prompt(?:\s+[^>]*)?>\s*(.*?)\s*</prompt>", text, flags=re.IGNORECASE | re.DOTALL)
    if tag_matches:
        if len(tag_matches) < expected:
            raise GraphError(f"Prompt must return exactly {expected} prompts (got {len(tag_matches)})")
        if len(tag_matches) > expected:
            log.info("Prompt returned %d <prompt> blocks; trimming to expected %d", len(tag_matches), expected)
            tag_matches = tag_matches[:expected]
        cleaned = [item.strip() for item in tag_matches]
        if any(not item for item in cleaned):
            raise GraphError("Every prompt returned by Prompt must be non-empty")
        return cleaned

    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE).strip()
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        log.warning("Prompt unparseable output (len=%d): %r", len(raw), raw[:400])
        raise GraphError("Prompt returned an unreadable response; try again")
    candidate = text[start : end + 1]
    try:
        payload = json.loads(candidate, strict=False)
    except json.JSONDecodeError:
        cleaned_json = re.sub(r",\s*([}\]])", r"\1", candidate)
        try:
            payload = json.loads(cleaned_json, strict=False)
        except json.JSONDecodeError as error:
            log.warning("Prompt unparseable output (len=%d): %r", len(raw), raw[:400])
            raise GraphError("Prompt returned an unreadable response; try again") from error
    prompts = payload.get("prompts") if isinstance(payload, dict) else None
    if not isinstance(prompts, list) or len(prompts) < expected:
        raise GraphError(f"Prompt must return exactly {expected} prompts")
    if len(prompts) > expected:
        log.info("Prompt returned %d JSON prompts; trimming to expected %d", len(prompts), expected)
        prompts = prompts[:expected]
    cleaned = [str(item).strip() for item in prompts]
    if any(not item for item in cleaned):
        raise GraphError("Every prompt returned by Prompt must be non-empty")
    return cleaned


def _prompt_slot_index(source_handle: str | None) -> int:
    if isinstance(source_handle, str):
        match = re.fullmatch(r"p(\d+)", source_handle.strip().lower())
        if match:
            return max(0, int(match.group(1)) - 1)
    return 0


def ordered_inputs(node: dict, edges: list[dict]) -> list[str]:
    """Sources in the node's chosen order (`data.inputs`), then any other connected source in edge order."""
    sources: list[str] = []
    for edge in edges:
        if edge["target"] == node["id"] and edge["source"] not in sources:
            sources.append(edge["source"])
    preferred = [source for source in (node.get("data") or {}).get("inputs") or [] if source in sources]
    return preferred + [source for source in sources if source not in preferred]


def parse_graph(graph: dict) -> tuple[dict[str, dict], list[dict]]:
    """Runnable nodes and valid connections. Sticky notes never run and connect to nothing."""
    nodes = {
        node["id"]: node for node in graph.get("nodes", []) if isinstance(node, dict) and node.get("id") and node.get("type") != "note"
    }
    edges = [
        edge for edge in graph.get("edges", []) if isinstance(edge, dict) and edge.get("source") in nodes and edge.get("target") in nodes
    ]
    return nodes, edges


def save_folder(raw: str) -> Path:
    try:
        return files.safe_dest(raw)
    except HTTPException as error:
        raise GraphError("That save folder isn't allowed") from error


def _source_asset_count(source: dict[str, Any]) -> int:
    stype = source.get("type")
    data = source.get("data") or {}
    if stype == "image":
        return 1 if data.get("asset") else 0
    if stype in ("kol", "product"):
        raw = data.get("assets")
        return len([aid for aid in raw if aid]) if isinstance(raw, list) else 0
    return 1


def validate(graph: dict) -> tuple[dict[str, dict], list[dict]]:
    nodes, edges = parse_graph(graph)
    if not any(node.get("type") in WORK_NODE_TYPES for node in nodes.values()):
        raise GraphError("Hãy thêm ít nhất một bước xử lý (Tạo ảnh, Prompt, Tạo video, Banner, Đa kích cỡ, Caption…)")

    for node in nodes.values():
        kind, data = node.get("type"), node.get("data") or {}
        image_inputs, prompt_edges = _effective_image_sources(node, edges, nodes)
        if data.get("folder"):
            save_folder(str(data["folder"]))
        if kind == "image":
            asset = db.get_asset(data.get("asset") or "")
            if not asset:
                raise GraphError("Choose a picture for every Image node")
            if not Path(asset["path"]).is_file():
                raise GraphError(f"The picture “{Path(asset['path']).name}” no longer exists")
        elif kind in ("kol", "product"):
            raw_assets = data.get("assets") or []
            if not isinstance(raw_assets, list):
                raise GraphError("Reference photos must be a list")
            cap = MAX_KOL_ASSETS if kind == "kol" else MAX_PRODUCT_ASSETS
            cleaned_ids = [str(aid) for aid in raw_assets if aid]
            if len(cleaned_ids) > cap:
                label = "KOL" if kind == "kol" else "Product"
                raise GraphError(f"{label} accepts at most {cap} photos")
            for aid in cleaned_ids:
                asset = db.get_asset(aid)
                if not asset or not Path(asset["path"]).is_file():
                    raise GraphError("A referenced photo no longer exists on disk")
        elif kind == "promptPlan":
            if not str(data.get("prompt") or "").strip():
                raise GraphError("Add a master prompt to every Prompt node")
            count = int(data.get("count") or 5)
            if not 1 <= count <= 6:
                raise GraphError("Prompt count must be between 1 and 6")
            total_refs = sum(_source_asset_count(nodes[sid]) for sid in image_inputs if sid in nodes)
            if total_refs > config.MAX_INPUTS:
                raise GraphError(f"Prompt takes at most {config.MAX_INPUTS} reference images total")
        elif kind == "generate":
            if not prompt_edges and not str(data.get("prompt") or "").strip():
                raise GraphError("Add a prompt to every Generate node (or connect a Prompt node)")
            if len(prompt_edges) > 1:
                raise GraphError("Connect at most one Prompt node to a Generate node")
            if prompt_edges:
                edge = prompt_edges[0]
                src = nodes.get(edge["source"])
                if src and src.get("type") == "promptPlan":
                    src_count = max(1, min(6, int((src.get("data") or {}).get("count") or 5)))
                    slot = _prompt_slot_index(edge.get("sourceHandle"))
                    if slot >= src_count:
                        raise GraphError(
                            f"A Generate node is connected to Prompt {slot + 1}, but Prompt only outputs {src_count} prompt(s)"
                        )
            total_refs = sum(_source_asset_count(nodes[sid]) for sid in image_inputs if sid in nodes)
            if total_refs > config.MAX_INPUTS:
                raise GraphError(f"A Generate node takes at most {config.MAX_INPUTS} reference images total")
        elif kind == "removeBackground":
            if prompt_edges:
                raise GraphError("Cutout only accepts an image input")
            total_refs = sum(_source_asset_count(nodes[sid]) for sid in image_inputs if sid in nodes)
            if total_refs < 1:
                raise GraphError("Connect an Image, KOL, or Product photo to Cutout")
        elif kind == "video":
            total_refs = sum(_source_asset_count(nodes[sid]) for sid in image_inputs if sid in nodes)
            if not prompt_edges and not str(data.get("prompt") or "").strip() and total_refs < 1:
                raise GraphError("Nhập mô tả hoặc nối ảnh đầu vào cho bước Tạo video")
        elif kind == "extractFrame":
            pos = str(data.get("position") or "last").strip().lower()
            if pos not in ("first", "last"):
                raise GraphError("Vị trí lấy khung hình phải là Đầu hoặc Cuối")
            if prompt_edges or len(image_inputs) != 1 or nodes.get(image_inputs[0], {}).get("type") not in VIDEO_PRODUCING_TYPES:
                raise GraphError("Bước Lấy ảnh khung cần nối đúng 1 nguồn Tạo video hoặc Ghép video")
        elif kind == "stitchVideo":
            ratio = str(data.get("ratio") or "9:16")
            if ratio not in VALID_VIDEO_RATIOS:
                raise GraphError("Tỷ lệ video ghép không hợp lệ")
            if prompt_edges or not image_inputs:
                raise GraphError("Bước Ghép video cần nối ít nhất 1 video đầu vào")
            if any(nodes.get(sid, {}).get("type") not in VIDEO_PRODUCING_TYPES for sid in image_inputs):
                raise GraphError("Bước Ghép video chỉ nhận đầu vào từ bước Tạo video hoặc Ghép video")
        elif kind == "bannerOverlay":
            if prompt_edges or not image_inputs or len(image_inputs) > 2:
                raise GraphError("Bước Banner & Chữ cần 1 ảnh nền (và tối đa 1 ảnh logo tùy chọn)")
            if any(nodes.get(sid, {}).get("type") in (*VIDEO_PRODUCING_TYPES, *TEXT_ONLY_WORK_TYPES) for sid in image_inputs):
                raise GraphError("Bước Banner & Chữ chỉ nhận đầu vào là hình ảnh")
        elif kind == "resizeCrop":
            if prompt_edges or len(image_inputs) != 1:
                raise GraphError("Bước Đa kích cỡ cần nối đúng 1 nguồn hình ảnh")
            if nodes.get(image_inputs[0], {}).get("type") in (*VIDEO_PRODUCING_TYPES, *TEXT_ONLY_WORK_TYPES):
                raise GraphError("Bước Đa kích cỡ chỉ nhận đầu vào là hình ảnh")
            raw_ratios = data.get("ratios")
            if not isinstance(raw_ratios, list) or not [r for r in raw_ratios if str(r) in VALID_VIDEO_RATIOS]:
                raise GraphError("Chọn ít nhất 1 tỷ lệ xuất hợp lệ cho bước Đa kích cỡ")
        elif kind == "socialCopy":
            has_any_in = bool(image_inputs or prompt_edges)
            if not has_any_in and not str(data.get("brief") or "").strip():
                raise GraphError("Nhập ghi chú nội dung hoặc nối ảnh/video vào bước Caption MXH")
        else:
            raise GraphError(f"Unknown node type: {kind}")

    indegree = dict.fromkeys(nodes, 0)
    for edge in edges:
        indegree[edge["target"]] += 1
    ready = [node_id for node_id, degree in indegree.items() if degree == 0]
    visited = 0
    while ready:
        node_id = ready.pop()
        visited += 1
        for edge in edges:
            if edge["source"] == node_id:
                indegree[edge["target"]] -= 1
                if indegree[edge["target"]] == 0:
                    ready.append(edge["target"])
    if visited != len(nodes):
        raise GraphError("The workflow has a loop; connections must flow one way")
    return nodes, edges


def slug(text: str, limit: int = 40) -> str:
    plain = "".join(char for char in unicodedata.normalize("NFKD", text) if not unicodedata.combining(char))
    return re.sub(r"[\W_]+", "-", plain.lower())[:limit].strip("-") or "image"


def asset_name(asset: dict) -> str:
    return (asset.get("meta") or {}).get("name") or Path(asset["path"]).name


def asset_json(asset: dict) -> dict:
    return {
        "id": asset["id"],
        "name": asset_name(asset),
        "path": asset["path"],
        "url": files.file_url(asset["path"]),
        "thumb": files.thumb_url(asset["path"]),
        "width": asset["width"] or 0,
        "height": asset["height"] or 0,
        "hasAlpha": bool(asset["has_alpha"]),
    }


def output_json(asset: dict) -> dict:
    is_video = asset.get("kind") == "video" or Path(asset["path"]).suffix.lower() in config.VIDEO_EXTENSIONS
    thumb = files.file_url(asset["path"]) if is_video else files.thumb_url(asset["path"])
    return {
        "id": asset["id"],
        "url": files.file_url(asset["path"]),
        "thumb": thumb,
        "path": asset["path"],
        "name": asset_name(asset),
        "kind": "video" if is_video else "image",
    }


def _outputs(ids: list[str], assets: dict[str, dict]) -> list[dict]:
    return [output_json(assets[aid]) for aid in ids if aid in assets and Path(assets[aid]["path"]).is_file()]


def _extract_enhanced_prompt(raw: str) -> str:
    """Handle either plain prompt text or JSON returned by prompt-enhancer instructions."""
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE).strip()
    if text.startswith("{") and text.endswith("}"):
        try:
            payload = json.loads(text)
            if isinstance(payload, dict):
                for key in ("prompt", "rewritten_prompt", "instruction", "text"):
                    value = payload.get(key)
                    if isinstance(value, str) and value.strip():
                        return value.strip()
        except ValueError:
            pass
    return raw.strip()


class Executor:
    """Coordinates DAG nodes, persists run state and publishes SSE events."""

    def __init__(self) -> None:
        self._tasks: dict[tuple[str, str], asyncio.Task] = {}
        self.canceled: set[str] = set()

    def recover(self) -> None:
        now = time.time()
        for row in db.all_rows("SELECT id FROM runs WHERE status IN ('queued', 'running')"):
            db.execute(
                "UPDATE run_nodes SET status = 'failed', error = ?, finished_at = ? WHERE run_id = ? AND status IN ('queued', 'running')",
                (RESTART_MESSAGE, now, row["id"]),
            )
            db.execute("UPDATE run_nodes SET status = 'skipped' WHERE run_id = ? AND status = 'waiting'", (row["id"],))
            db.execute(
                "UPDATE runs SET status = 'failed', error = ?, finished_at = ? WHERE id = ?",
                (RESTART_MESSAGE, now, row["id"]),
            )

    def summary(self, run: dict, rows: list[dict] | None = None) -> dict:
        rows = rows if rows is not None else db.all_rows("SELECT * FROM run_nodes WHERE run_id = ?", (run["id"],))
        nodes, _ = parse_graph(json.loads(run["graph"]))
        work = [row for row in rows if nodes.get(row["node_id"], {}).get("type") in WORK_NODE_TYPES]
        work.sort(key=lambda row: row["finished_at"] or row["started_at"] or float("inf"))
        ids = [
            aid
            for row in work
            if nodes.get(row["node_id"], {}).get("type") not in TEXT_ONLY_WORK_TYPES
            for aid in json.loads(row["outputs"])
        ]
        outputs = _outputs(ids, db.assets_by_ids(ids))[-16:]
        total = run["total"]
        if total > 0:
            image_work = [row for row in work if node_units(nodes[row["node_id"]]) > 0]
            progress = (
                sum((1.0 if row["status"] == "done" else row["progress"]) * node_units(nodes[row["node_id"]]) for row in image_work) / total
            )
        else:
            text_work = [row for row in work if nodes.get(row["node_id"], {}).get("type") in TEXT_ONLY_WORK_TYPES]
            progress = sum(1.0 if row["status"] == "done" else row["progress"] for row in text_work) / len(text_work) if text_work else 1.0
        current = next(
            (
                {
                    "nodeId": row["node_id"],
                    "nodeType": nodes.get(row["node_id"], {}).get("type"),
                    "step": 0,
                    "steps": 0,
                }
                for row in work
                if row["status"] == "running"
            ),
            None,
        )
        gen_data = (nodes.get("gen") or {}).get("data") or {}
        is_create = run["kind"] == "create"
        raw_user_msg = str(gen_data.get("userMessage") or gen_data.get("prompt") or run["name"]).strip()
        return {
            "id": run["id"],
            "kind": run["kind"],
            "workflowId": run.get("workflow_id"),
            "name": run["name"],
            "status": run["status"],
            "total": run["total"],
            "done": run["done"],
            "progress": round(min(1.0, progress), 4),
            "createdAt": run["created_at"],
            "startedAt": run["started_at"],
            "finishedAt": run["finished_at"],
            "error": run["error"],
            "thumbs": [output["thumb"] for output in reversed(outputs[-4:])],
            "outputs": outputs,
            "current": current,
            "threadId": (str(gen_data.get("threadId") or "").strip() or run["id"]) if is_create else None,
            "parentRunId": gen_data.get("parentRunId") if is_create else None,
            "editFromAssetId": gen_data.get("editFromAssetId") if is_create else None,
            "userMessage": raw_user_msg[:1000] if is_create else None,
        }

    def detail(self, run: dict) -> dict:
        rows = db.all_rows("SELECT * FROM run_nodes WHERE run_id = ?", (run["id"],))
        ids = [aid for row in rows if row.get("outputs") for aid in json.loads(row["outputs"])]
        assets = db.assets_by_ids(ids)
        return {
            **self.summary(run, rows),
            "graph": json.loads(run["graph"]),
            "folder": run["folder"],
            "nodes": {row["node_id"]: self._node_state(row, assets) for row in rows},
        }

    @staticmethod
    def _node_state(row: dict, assets: dict[str, dict]) -> dict:
        return {
            "status": row["status"],
            "progress": row["progress"],
            "step": 0,
            "steps": 0,
            "error": row["error"],
            "outputs": _outputs(json.loads(row["outputs"]), assets),
            "result": row.get("result"),
        }

    def publish_run(self, run_id: str) -> None:
        run = db.one("SELECT * FROM runs WHERE id = ?", (run_id,))
        if run:
            broker.publish("run", self.summary(run))

    def _publish_node(self, run_id: str, node_id: str) -> None:
        row = db.one("SELECT * FROM run_nodes WHERE run_id = ? AND node_id = ?", (run_id, node_id))
        if row:
            ids = json.loads(row["outputs"])
            broker.publish("node", {"runId": run_id, "nodeId": node_id, **self._node_state(row, db.assets_by_ids(ids))})

    def _set_node(self, run_id: str, node_id: str, **values: Any) -> None:
        columns = ", ".join(f"{column} = ?" for column in values)
        db.execute(
            f"UPDATE run_nodes SET {columns} WHERE run_id = ? AND node_id = ?",
            (*values.values(), run_id, node_id),
        )
        self._publish_node(run_id, node_id)

    def start(
        self,
        graph: dict,
        *,
        kind: str,
        name: str,
        folder: str,
        workflow_id: str | None = None,
        reuse: dict[str, list[str]] | None = None,
        reuse_states: dict[str, tuple[list[str], str | None]] | None = None,
    ) -> str:
        nodes, _ = validate(graph)
        reuse_map: dict[str, tuple[list[str], str | None]] = dict(reuse_states or {})
        if reuse:
            for nid, vals in reuse.items():
                if nid in reuse_map or nid not in nodes:
                    continue
                if nodes[nid]["type"] in TEXT_ONLY_WORK_TYPES:
                    reuse_map[nid] = ([], vals[0] if vals else None)
                else:
                    reuse_map[nid] = (list(vals), None)
        run_id, now = db.new_id(), time.time()
        total = sum(node_units(node) for node in nodes.values())
        done = sum(node_units(nodes[node_id]) for node_id in reuse_map if node_id in nodes)
        db.execute(
            "INSERT INTO runs(id, kind, workflow_id, name, graph, folder, status, total, done, created_at) "
            "VALUES(?, ?, ?, ?, ?, ?, 'queued', ?, ?, ?)",
            (run_id, kind, workflow_id, name[:120] or "Untitled", json.dumps(graph), folder, total, done, now),
        )
        for node_id, node in nodes.items():
            reused_result: str | None = None
            if node["type"] == "image":
                status, outputs = "done", [node["data"]["asset"]]
            elif node["type"] in ("kol", "product"):
                status = "done"
                outputs = [str(aid) for aid in (node["data"].get("assets") or []) if aid]
            elif node_id in reuse_map:
                status = "done"
                outputs, reused_result = reuse_map[node_id]
            else:
                status, outputs = "waiting", []
            db.execute(
                "INSERT INTO run_nodes(run_id, node_id, status, progress, outputs, result, finished_at) VALUES(?, ?, ?, ?, ?, ?, ?)",
                (
                    run_id,
                    node_id,
                    status,
                    1.0 if status == "done" else 0.0,
                    json.dumps(outputs),
                    reused_result,
                    now if status == "done" else None,
                ),
            )
        self.publish_run(run_id)
        self._advance(run_id)
        return run_id

    def _collect_reusable_states(
        self,
        source_run_id: str,
        nodes: dict[str, dict],
        exclude_ids: set[str] | None = None,
    ) -> dict[str, tuple[list[str], str | None]]:
        excluded = exclude_ids or set()
        reusable: dict[str, tuple[list[str], str | None]] = {}
        for row in db.all_rows("SELECT * FROM run_nodes WHERE run_id = ? AND status = 'done'", (source_run_id,)):
            nid = row["node_id"]
            if nid in excluded or nid not in nodes or nodes[nid].get("type") in SOURCE_NODE_TYPES:
                continue
            ids = [str(aid) for aid in json.loads(row["outputs"] or "[]")]
            result_str: str | None = row.get("result")
            assets = db.assets_by_ids(ids) if ids else {}
            files_ok = all(aid in assets and Path(assets[aid]["path"]).is_file() for aid in ids)
            if (ids and files_ok) or result_str:
                reusable[nid] = (ids if files_ok else [], result_str)
        return reusable

    def retry(self, run_id: str, fresh: bool = False) -> str:
        run = db.one("SELECT * FROM runs WHERE id = ?", (run_id,))
        if not run:
            raise GraphError("That run no longer exists")
        graph = json.loads(run["graph"])
        nodes, _ = parse_graph(graph)
        reuse_states = {} if fresh else self._collect_reusable_states(run_id, nodes)
        return self.start(
            graph,
            kind=run["kind"],
            name=run["name"],
            folder=run["folder"],
            workflow_id=run.get("workflow_id"),
            reuse_states=reuse_states,
        )

    def rerun_from_node(
        self,
        graph: dict,
        *,
        kind: str,
        name: str,
        folder: str,
        workflow_id: str | None,
        from_node_id: str,
        source_run_id: str,
    ) -> str:
        nodes, edges = parse_graph(graph)
        if from_node_id not in nodes:
            raise GraphError("Không tìm thấy bước cần chạy lại trong quy trình")
        downstream: set[str] = {from_node_id}
        stack = [from_node_id]
        while stack:
            cur = stack.pop()
            for edge in edges:
                if edge["source"] == cur and edge["target"] not in downstream:
                    downstream.add(edge["target"])
                    stack.append(edge["target"])
        reuse_states = self._collect_reusable_states(source_run_id, nodes, exclude_ids=downstream)
        return self.start(
            graph,
            kind=kind,
            name=name,
            folder=folder,
            workflow_id=workflow_id,
            reuse_states=reuse_states,
        )

    def _advance(self, run_id: str) -> None:
        run = db.one("SELECT * FROM runs WHERE id = ?", (run_id,))
        if not run or run["status"] not in ACTIVE:
            return
        nodes, edges = parse_graph(json.loads(run["graph"]))
        states = {row["node_id"]: row["status"] for row in db.all_rows("SELECT node_id, status FROM run_nodes WHERE run_id = ?", (run_id,))}
        canceled = run_id in self.canceled
        progressed = True
        while progressed:
            progressed = False
            for node_id, status in list(states.items()):
                if status != "waiting":
                    continue
                dependencies = [states[source] for source in ordered_inputs(nodes[node_id], edges)]
                if canceled:
                    next_status = "canceled"
                elif any(state in ENDED for state in dependencies):
                    next_status = "skipped"
                elif all(state == "done" for state in dependencies):
                    next_status = "queued"
                else:
                    continue
                states[node_id] = next_status
                progressed = True
                self._set_node(run_id, node_id, status=next_status)
                if next_status == "queued":
                    task = asyncio.get_running_loop().create_task(self._run_node(run_id, node_id))
                    self._tasks[(run_id, node_id)] = task

        if any(state in ("waiting", "queued", "running") for state in states.values()):
            return
        work = [states[node_id] for node_id, node in nodes.items() if node["type"] not in SOURCE_NODE_TYPES]
        status = "canceled" if canceled else "done" if all(state == "done" for state in work) else "failed"
        error = None
        if status == "failed":
            failed = db.one(
                "SELECT error FROM run_nodes WHERE run_id = ? AND status = 'failed' AND error IS NOT NULL LIMIT 1",
                (run_id,),
            )
            error = failed["error"] if failed else "Some steps didn't finish"
        db.execute("UPDATE runs SET status = ?, error = ?, finished_at = ? WHERE id = ?", (status, error, time.time(), run_id))
        self.canceled.discard(run_id)
        self.publish_run(run_id)

    async def _run_node(self, run_id: str, node_id: str) -> None:
        now = time.time()
        db.execute(
            "UPDATE runs SET status = 'running', started_at = COALESCE(started_at, ?) WHERE id = ? AND status = 'queued'",
            (now, run_id),
        )
        self._set_node(run_id, node_id, status="running", started_at=now, progress=0.0)
        self.publish_run(run_id)
        try:
            await self._execute(run_id, node_id)
        except asyncio.CancelledError:
            self._set_node(run_id, node_id, status="canceled", finished_at=time.time())
            raise
        except Exception as error:
            if not isinstance(error, (GraphError, ProviderError, OSError)):
                log.exception("node %s of run %s failed", node_id, run_id)
            self._set_node(run_id, node_id, status="failed", error=str(error) or type(error).__name__, finished_at=time.time())
        finally:
            self._tasks.pop((run_id, node_id), None)
            self._advance(run_id)

    def _collect_reference_inputs(
        self, run_id: str, source_ids: list[str], nodes: dict[str, dict]
    ) -> tuple[list[dict], list[str], list[str]]:
        assets: list[dict] = []
        labels: list[str] = []
        notes: list[str] = []
        kol_idx = 0
        product_idx = 0
        ref_idx = 0
        for source_id in source_ids:
            source = nodes.get(source_id) or {}
            stype = source.get("type")
            sdata = source.get("data") or {}
            note_text = str(sdata.get("notes") or "").strip()
            if stype == "kol" and note_text:
                notes.append(f"KOL notes: {note_text}")
            elif stype == "product" and note_text:
                notes.append(f"Product notes: {note_text}")

            row = db.one("SELECT outputs FROM run_nodes WHERE run_id = ? AND node_id = ?", (run_id, source_id))
            ids = json.loads(row["outputs"]) if row else []
            if stype in ("kol", "product") and not ids:
                continue
            if not ids:
                raise FileNotFoundError("An input image is missing")
            for aid in ids:
                if len(assets) >= config.MAX_INPUTS:
                    break
                asset = db.get_asset(aid)
                if not asset or not Path(asset["path"]).is_file():
                    raise FileNotFoundError("An input image is missing")
                assets.append(asset)
                if stype == "kol":
                    kol_idx += 1
                    labels.append(f"KOL {kol_idx}")
                elif stype == "product":
                    product_idx += 1
                    labels.append(f"PRODUCT {product_idx}")
                else:
                    ref_idx += 1
                    labels.append(f"REFERENCE {ref_idx}")
        return assets, labels, notes

    async def _execute(self, run_id: str, node_id: str) -> None:
        run = db.one("SELECT * FROM runs WHERE id = ?", (run_id,))
        if run is None:
            raise RuntimeError(f"Run {run_id} not found")
        nodes, edges = parse_graph(json.loads(run["graph"]))
        node = nodes[node_id]
        data = node.get("data") or {}
        image_sources, prompt_edges = _effective_image_sources(node, edges, nodes)
        inputs, ref_labels, ref_notes = self._collect_reference_inputs(run_id, image_sources, nodes)
        input_paths = [Path(asset["path"]) for asset in inputs]

        if node["type"] == "promptPlan":
            brief = str(data.get("prompt") or "").strip()
            if not brief:
                raise GraphError("Add a master prompt to Prompt")
            count = max(1, min(6, int(data.get("count") or 5)))
            style_format = str(data.get("styleFormat") or "").strip()
            slot_aspects: dict[int, str] = {}
            for edge in edges:
                if edge["source"] != node_id:
                    continue
                target_node = nodes.get(edge["target"])
                if not target_node or target_node.get("type") != "generate":
                    continue
                slot_num = _prompt_slot_index(edge.get("sourceHandle")) + 1
                aspect = str((target_node.get("data") or {}).get("aspect") or "auto")
                slot_aspects[slot_num] = aspect

            def _aspect_hint(aspect: str) -> str:
                if aspect == "16:9":
                    return "16:9 (wide horizontal banner framing)"
                if aspect == "1:1":
                    return "1:1 (balanced square framing)"
                if aspect in ("3:4", "4:5", "9:16"):
                    return f"{aspect} (vertical portrait framing)"
                if aspect in ("4:3", "3:2"):
                    return f"{aspect} (landscape framing)"
                return "auto (natural framing)"

            slot_lines = [f"- Prompt {idx}: target aspect {_aspect_hint(slot_aspects.get(idx, 'auto'))}" for idx in range(1, count + 1)]
            target_slots_block = "TARGET OUTPUT SLOTS:\n" + "\n".join(slot_lines)

            ref_lines: list[str] = []
            for label in ref_labels:
                if label.startswith("KOL"):
                    ref_lines.append(f"- {label}: strict face, hair, skin tone & identity reference")
                elif label.startswith("PRODUCT"):
                    ref_lines.append(f"- {label}: strict product packaging, silhouette, logo & label reference")
                else:
                    ref_lines.append(f"- {label}: visual reference image")
            ref_block = ""
            if ref_lines or ref_notes:
                parts = ref_lines + [f"- {note}" for note in ref_notes]
                ref_block = "\n\nATTACHED REFERENCES:\n" + "\n".join(parts)

            has_product_ref = any(label.startswith("PRODUCT") for label in ref_labels)
            product_consistency_rule = (
                "4. Anchor product bottle/packaging shape, cap, color, logo, and label strictly to the attached "
                "PRODUCT reference image(s) across every slot with zero brand drift. If the attached PRODUCT image "
                "shows a different product or category than mentioned in USER PROMPT (e.g. a supplement vs "
                "skincare/sunscreen), automatically adapt the product name, category, packaging description, and "
                "on-pack copy to match the ATTACHED PRODUCT IMAGE while preserving USER PROMPT's layout, lighting, "
                "styling, and section structure.\n"
                if has_product_ref
                else "4. NO PRODUCT reference image is attached: define ONE single consistent unbranded minimalist "
                "bottle/packaging design matching USER PROMPT and repeat that exact same bottle shape, color, cap, "
                "and blank/minimal label across ALL slots. NEVER invent real-world brand names or switch bottle colors "
                "between slots.\n"
            )
            long_blueprint_threshold = 2800
            if len(brief) > long_blueprint_threshold:
                rule_one = (
                    f"1. USER PROMPT is a long master specification ({len(brief)} chars). Distill it so EVERY "
                    "<prompt> block is a tight, production-ready image prompt of 1,200–2,000 characters (never exceed "
                    "~2,200 chars per block). Preserve every essential visual directive, KOL identity, attached "
                    "PRODUCT packaging/label/copy, lighting, color palette, typography, and negative constraints "
                    "without repeating bloated filler.\n"
                )
            else:
                rule_one = (
                    "1. Treat USER PROMPT as the authoritative master blueprint. Preserve its exact structure, section "
                    "headings, bullet formatting, tone, technical directives, lighting, styling, and constraints "
                    "(keep ~75–85%+ of the original prompt wording verbatim where unchanged).\n"
                )
            system_instructions = (
                "You are a precision commercial prompt engineer. "
                f"Generate exactly {count} prompts derived strictly from the user's master prompt.\n"
                "CRITICAL RULES:\n"
                f"{rule_one}"
                "2. ONLY modify what MUST change per slot:\n"
                "   (a) Adapt framing/aspect wording to match each slot's target ratio in TARGET OUTPUT SLOTS "
                "(full-bleed edge-to-edge, no white borders or letterboxing).\n"
                "   (b) Ensure VISIBLY DISTINCT pose, camera angle, framing distance, subject left/right placement, "
                "and hand/bottle interaction for every slot — never repeat the same head tilt and same-side hand grip "
                "across consecutive slots.\n"
                "   (c) Anchor subject identity to attached KOL reference image(s) and product packaging/label "
                "to attached PRODUCT reference image(s) when provided.\n"
                "3. Never rewrite a structured prompt into generic prose, and never invent conflicting clothing colors, "
                "props, slogans, or styles that contradict USER PROMPT.\n"
                f"{product_consistency_rule}"
                f"NEVER refuse, lecture, or ask clarifying questions. Always output ONLY {count} blocks in this exact "
                "format with no extra commentary before or after:\n"
                "<prompt>\n...full prompt 1...\n</prompt>\n"
                f"...repeated exactly {count} times..."
            )
            user_prompt = f"USER PROMPT:\n{brief}{ref_block}\n\n{target_slots_block}"
            if style_format:
                user_prompt += f"\n\nSLOT VARIATION GUIDE:\n{style_format}"
            plan_max_tokens = min(8192, max(2400, count * 1200 + 800))
            t_plan = time.monotonic()
            raw = await provider_client.enhance(user_prompt, input_paths, system_instructions, max_tokens=plan_max_tokens)
            try:
                prompts = _parse_prompt_list(raw, count)
            except GraphError as first_error:
                log.warning("Prompt parse failed on attempt 1 (%s); retrying with format correction", first_error)
                repair_prompt = (
                    f"{user_prompt}\n\n"
                    f"FORMAT CORRECTION: Your previous reply could not be parsed ({first_error}). "
                    f"Output EXACTLY {count} complete <prompt>...</prompt> blocks and nothing else."
                )
                raw_retry = await provider_client.enhance(repair_prompt, input_paths, system_instructions, max_tokens=plan_max_tokens)
                prompts = _parse_prompt_list(raw_retry, count)
            log.info(
                "Prompt node %s finished in %.1fs (%d prompts, lengths=%s)",
                node_id,
                time.monotonic() - t_plan,
                len(prompts),
                [len(p) for p in prompts],
            )
            encoded = json.dumps({"prompts": prompts}, ensure_ascii=False)
            self._set_node(run_id, node_id, status="done", progress=1.0, result=encoded, finished_at=time.time())
            self.publish_run(run_id)
            return

        if node["type"] == "video":
            await self._execute_video(run_id, node_id, run, data, inputs, input_paths, prompt_edges)
            return

        if node["type"] == "extractFrame":
            await self._execute_extract_frame(run_id, node_id, run, data, input_paths)
            return

        if node["type"] == "stitchVideo":
            await self._execute_stitch_video(run_id, node_id, run, data, input_paths)
            return

        if node["type"] == "bannerOverlay":
            await self._execute_banner_overlay(run_id, node_id, run, data, input_paths)
            return

        if node["type"] == "resizeCrop":
            await self._execute_resize_crop(run_id, node_id, run, data, input_paths)
            return

        if node["type"] == "socialCopy":
            await self._execute_social_copy(run_id, node_id, data, inputs, ref_labels, ref_notes, prompt_edges)
            return

        folder = save_folder(data.get("folder") or run["folder"])

        if node["type"] == "removeBackground":
            prompt = REMOVE_BACKGROUND_PROMPT
            quality = data.get("quality") or "standard"
            count = 1
            transparent = True
            aspect = "auto"
            size = "1k"
            avoid = ""
        else:
            extra_prompt = str(data.get("prompt") or "").strip()
            if prompt_edges:
                edge = prompt_edges[0]
                src_row = db.one("SELECT result FROM run_nodes WHERE run_id = ? AND node_id = ?", (run_id, edge["source"]))
                if not src_row or not src_row.get("result"):
                    raise GraphError("The connected Prompt step has no prompts")
                payload = json.loads(src_row["result"])
                planned = payload.get("prompts") if isinstance(payload, dict) else None
                if not isinstance(planned, list) or not planned:
                    raise GraphError("The connected Prompt step returned no prompts")
                slot = _prompt_slot_index(edge.get("sourceHandle"))
                if slot >= len(planned):
                    raise GraphError(f"Prompt only returned {len(planned)} prompt(s); slot {slot + 1} is out of range")
                base_prompt = str(planned[slot]).strip()
                prompt = f"{base_prompt}\n\n{extra_prompt}" if extra_prompt else base_prompt
            else:
                prompt = extra_prompt
            quality = data.get("quality") or "standard"
            count = node_units(node)
            transparent = bool(data.get("transparent"))
            aspect = data.get("aspect") or "auto"
            size = data.get("size") or "1k"
            avoid = str(data.get("avoid") or (data.get("advanced") or {}).get("negative") or "").strip()
            if data.get("autoImprove"):
                prompt = await self.enhance(prompt, input_paths)
            if data.get("editMode") and input_paths:
                if data.get("smartEdit"):
                    prompt = await self.enhance(prompt, input_paths)
                ref_labels = ["CURRENT IMAGE", *ref_labels[1:]] if ref_labels else ["CURRENT IMAGE"]
                prompt = (
                    "Edit CURRENT IMAGE (Image 1) according to the user's instruction below. "
                    "Preserve the existing composition, subject identity, pose, lighting, typography, and all untouched details "
                    "unless explicitly asked to change them.\n\n"
                    f"Requested edit:\n{prompt}"
                )

        cfg = load_provider_config()
        model_used = cfg.image_edit_model or cfg.image_model if input_paths else cfg.image_model
        meta_base = {
            "kind": node["type"],
            "prompt": prompt,
            "avoid": avoid,
            "quality": quality,
            "aspect": aspect,
            "size": size,
            "transparent": transparent,
            "inputs": [asset_name(asset) for asset in inputs],
            "model": model_used,
        }

        async def _save_generated_image(image_bytes: bytes, variation: int) -> None:
            meta = {**meta_base, "variation": variation, "createdAt": time.time()}
            if node["type"] == "removeBackground":
                filename = f"{slug(Path(asset_name(inputs[0])).stem, 60)}-cutout.png"
            else:
                suffix = f"-{variation}" if count > 1 else ""
                filename = f"{slug(prompt)}-{time.strftime('%Y%m%d-%H%M%S')}{suffix}.png"
            target, width, height, alpha = await asyncio.to_thread(
                files.save_result,
                image_bytes,
                folder,
                filename,
                meta,
                transparent,
            )
            asset = db.insert_asset(
                str(target),
                "generated",
                width,
                height,
                alpha,
                {**meta, "width": width, "height": height},
            )
            db.upsert_folder(str(folder), folder.name, touch=True)
            broker.publish("folder", {"path": str(folder)})
            row = db.one("SELECT outputs FROM run_nodes WHERE run_id = ? AND node_id = ?", (run_id, node_id))
            outputs = (json.loads(row["outputs"]) if row else []) + [asset["id"]]
            db.execute("UPDATE runs SET done = done + 1 WHERE id = ?", (run_id,))
            self._set_node(run_id, node_id, outputs=json.dumps(outputs), progress=variation / max(1, count))
            self.publish_run(run_id)

        saved_total = 0
        if count <= 1:
            if run_id in self.canceled:
                raise asyncio.CancelledError
            batch = await provider_client.generate(
                prompt=prompt,
                image_paths=input_paths,
                image_labels=ref_labels,
                aspect=aspect,
                size=size,
                quality=quality,
                count=1,
                transparent=transparent,
                avoid=avoid,
                prompt_grounded=bool(prompt_edges),
            )
            for image_bytes in batch[:count]:
                if run_id in self.canceled:
                    raise asyncio.CancelledError
                saved_total += 1
                await _save_generated_image(image_bytes, saved_total)
        else:
            tasks = [
                asyncio.create_task(
                    provider_client.generate(
                        prompt=prompt,
                        image_paths=input_paths,
                        image_labels=ref_labels,
                        aspect=aspect,
                        size=size,
                        quality=quality,
                        count=1,
                        transparent=transparent,
                        avoid=avoid,
                        prompt_grounded=bool(prompt_edges),
                    )
                )
                for _ in range(count)
            ]
            try:
                for done_task in asyncio.as_completed(tasks):
                    batch = await done_task
                    if run_id in self.canceled:
                        raise asyncio.CancelledError
                    if not batch:
                        continue
                    saved_total += 1
                    await _save_generated_image(batch[0], saved_total)
                    if saved_total >= count:
                        break
            finally:
                pending = [t for t in tasks if not t.done()]
                for t in pending:
                    t.cancel()
                if pending:
                    await asyncio.gather(*pending, return_exceptions=True)

        if saved_total == 0:
            raise ProviderError("Provider finished without returning an image.")
        self._set_node(run_id, node_id, status="done", progress=1.0, finished_at=time.time())

    async def _execute_video(
        self,
        run_id: str,
        node_id: str,
        run: dict[str, Any],
        data: dict[str, Any],
        inputs: list[dict[str, Any]],
        input_paths: list[Path],
        prompt_edges: list[dict[str, Any]],
    ) -> None:
        folder = save_folder(data.get("folder") or run["folder"])
        prompt_text = str(data.get("prompt") or "").strip()
        if prompt_edges:
            edge = prompt_edges[0]
            src_row = db.one("SELECT result FROM run_nodes WHERE run_id = ? AND node_id = ?", (run_id, edge["source"]))
            if src_row and src_row.get("result"):
                payload = json.loads(src_row["result"])
                planned = payload.get("prompts") if isinstance(payload, dict) else None
                slot = _prompt_slot_index(edge.get("sourceHandle"))
                if isinstance(planned, list) and slot < len(planned):
                    slot_text = str(planned[slot]).strip()
                    prompt_text = f"{slot_text}\n\n{prompt_text}" if prompt_text else slot_text
        if not prompt_text:
            prompt_text = "Smooth cinematic motion bringing the attached reference frame to life, natural light, subtle ambient audio."

        mode = str(data.get("mode") or ("frames" if input_paths else "text")).strip().lower()
        if mode not in ("text", "frames", "ingredients"):
            mode = "frames" if input_paths else "text"
        aspect = str(data.get("aspect") or "9:16")
        duration = max(2, min(30, int(float(data.get("duration") or config.DEFAULT_VIDEO_DURATION))))
        model_override = str(data.get("model") or "").strip() or None
        refs = input_paths[:3] if mode != "text" else []
        asset_ids = [str(a["id"]) for a in inputs[:3] if a.get("id")] if mode != "text" else []

        self._set_node(run_id, node_id, progress=0.05)
        self.publish_run(run_id)
        submitted = await provider_client.submit_video_generation(
            prompt=prompt_text,
            duration=duration,
            ratio=aspect,
            model=model_override,
            image_paths=refs,
        )
        remote_id = submitted.get("remoteJobId")
        init_status = str(submitted.get("status") or "queued")
        job = db.insert_video_job(
            mode=mode,
            remote_job_id=remote_id,
            provider_base=str(submitted.get("providerBase") or ""),
            model=str(submitted.get("model") or ""),
            prompt=prompt_text,
            ratio=aspect,
            duration=duration,
            assets=asset_ids,
            status="running" if init_status == "running" else "queued",
            remote_status=str(submitted.get("remoteStatus") or init_status),
            progress=float(submitted.get("progress") or 0.1),
            remote_video_url=submitted.get("videoUrl"),
            folder=str(folder),
            error=submitted.get("error"),
        )
        job_id = job["id"]

        video_url = submitted.get("videoUrl") if init_status == "succeeded" else None
        if not video_url:
            if init_status == "failed":
                err = str(submitted.get("error") or "Video generation failed on provider.")
                db.update_video_job(job_id, status="failed", error=err, finished_at=time.time())
                raise ProviderError(err)
            if not remote_id:
                raise ProviderError("Video API response did not include a job ID or video URL.")
            try:
                for poll_idx in range(240):
                    await asyncio.sleep(3.0)
                    polled = await provider_client.query_video_generation(
                        str(remote_id),
                        api_base_override=str(submitted.get("providerBase") or "") or None,
                    )
                    p_status = str(polled.get("status") or "running")
                    p_prog = max(0.15, min(0.88, float(polled.get("progress") or (0.15 + poll_idx * 0.01))))
                    db.update_video_job(
                        job_id, status="running", remote_status=str(polled.get("remoteStatus") or p_status), progress=p_prog
                    )
                    self._set_node(run_id, node_id, progress=p_prog)
                    self.publish_run(run_id)
                    if p_status == "succeeded":
                        video_url = polled.get("videoUrl")
                        break
                    if p_status == "failed":
                        err = str(polled.get("error") or "Video generation failed on provider.")
                        db.update_video_job(job_id, status="failed", error=err, finished_at=time.time())
                        raise ProviderError(err)
                    if p_status == "canceled":
                        db.update_video_job(job_id, status="canceled", finished_at=time.time())
                        raise GraphError("Video job was canceled on provider.")
            except asyncio.CancelledError:
                await provider_client.cancel_video_generation(
                    str(remote_id),
                    api_base_override=str(submitted.get("providerBase") or "") or None,
                )
                db.update_video_job(job_id, status="canceled", finished_at=time.time())
                raise

        if not video_url:
            err = "Video generation timed out before returning a video URL."
            db.update_video_job(job_id, status="failed", error=err, finished_at=time.time())
            raise ProviderError(err)

        self._set_node(run_id, node_id, progress=0.92)
        self.publish_run(run_id)
        config.VIDEO_JOBS_DIR.mkdir(parents=True, exist_ok=True)
        staged = config.VIDEO_JOBS_DIR / f"{job_id}.mp4"
        try:
            await provider_client.download_video_to_path(
                str(video_url),
                staged,
                api_base_override=str(submitted.get("providerBase") or "") or None,
            )
            filename = f"{slug(prompt_text)}-{time.strftime('%Y%m%d-%H%M%S')}.mp4"
            target = await asyncio.to_thread(files.save_video, staged, folder, filename)
        finally:
            staged.unlink(missing_ok=True)

        thumb_candidate = config.VIDEO_JOBS_DIR / f"{job_id}.jpg"
        has_thumb = await asyncio.to_thread(video_media.extract_thumbnail, target, thumb_candidate)
        thumb_path = str(thumb_candidate) if has_thumb else None

        w, h = video_media.video_dimensions(aspect)
        asset = db.insert_asset(
            str(target),
            "video",
            w,
            h,
            False,
            {
                "kind": "video_api",
                "jobId": job_id,
                "name": target.name,
                "model": job.get("model") or "",
                "prompt": prompt_text,
                "ratio": aspect,
                "duration": duration,
                "createdAt": time.time(),
            },
        )
        updated = db.update_video_job(
            job_id,
            status="done",
            remote_status="succeeded",
            progress=1.0,
            remote_video_url=str(video_url),
            video_path=str(target),
            thumb_path=thumb_path,
            error=None,
            finished_at=time.time(),
        )
        db.upsert_folder(str(folder), folder.name, touch=True)
        broker.publish("folder", {"path": str(folder)})
        if updated:
            broker.publish(
                "video_job",
                {
                    "id": updated["id"],
                    "projectId": updated.get("project_id"),
                    "mode": updated.get("mode") or "text",
                    "cameraMotion": updated.get("camera_motion") or "",
                    "favorite": bool(updated.get("favorite")),
                    "sourceJobId": updated.get("source_job_id"),
                    "remoteJobId": updated.get("remote_job_id"),
                    "model": updated.get("model") or "",
                    "prompt": updated.get("prompt") or "",
                    "ratio": updated.get("ratio") or "16:9",
                    "duration": int(updated.get("duration") or 8),
                    "assets": [asset_json(a) for a in inputs[:3] if a.get("id")] if mode != "text" else [],
                    "status": "done",
                    "remoteStatus": "succeeded",
                    "progress": 1.0,
                    "videoUrl": files.file_url(target),
                    "remoteVideoUrl": str(video_url),
                    "thumbUrl": files.file_url(thumb_path) if thumb_path else None,
                    "folder": str(folder),
                    "error": None,
                    "createdAt": updated["created_at"],
                    "updatedAt": updated["updated_at"],
                    "finishedAt": updated.get("finished_at"),
                },
            )
        result_payload = {
            "jobId": job_id,
            "videoUrl": files.file_url(target),
            "thumbUrl": files.file_url(thumb_path) if thumb_path else None,
            "name": target.name,
        }
        db.execute("UPDATE runs SET done = done + 1 WHERE id = ?", (run_id,))
        self._set_node(
            run_id,
            node_id,
            status="done",
            outputs=json.dumps([asset["id"]]),
            result=json.dumps(result_payload, ensure_ascii=False),
            progress=1.0,
            finished_at=time.time(),
        )
        self.publish_run(run_id)

    async def _execute_extract_frame(
        self,
        run_id: str,
        node_id: str,
        run: dict[str, Any],
        data: dict[str, Any],
        input_paths: list[Path],
    ) -> None:
        if not input_paths:
            raise GraphError("Bước Lấy ảnh khung chưa có video đầu vào")
        if not video_media.is_ffmpeg_available():
            raise GraphError("Cần FFmpeg trong container để trích xuất khung hình")
        position_raw = str(data.get("position") or "last").strip().lower()
        position: Literal["first", "last"] = "first" if position_raw == "first" else "last"
        folder = save_folder(data.get("folder") or run["folder"])
        config.VIDEO_JOBS_DIR.mkdir(parents=True, exist_ok=True)
        staged = config.VIDEO_JOBS_DIR / f"frame-{db.new_id()}.png"
        try:
            ok = await asyncio.to_thread(video_media.extract_frame, input_paths[0], staged, position=position)
            if not ok:
                raise GraphError("Không thể trích xuất khung hình từ video nguồn")
            frame_bytes = await asyncio.to_thread(staged.read_bytes)
        finally:
            staged.unlink(missing_ok=True)
        meta = {"kind": "extractFrame", "position": position, "createdAt": time.time()}
        filename = f"{slug(input_paths[0].stem, 32)}-{position}-frame-{time.strftime('%Y%m%d-%H%M%S')}.png"
        target, width, height, alpha = await asyncio.to_thread(files.save_result, frame_bytes, folder, filename, meta, False)
        asset = db.insert_asset(
            str(target), "generated", width, height, alpha, {**meta, "name": target.name, "width": width, "height": height}
        )
        db.upsert_folder(str(folder), folder.name, touch=True)
        broker.publish("folder", {"path": str(folder)})
        db.execute("UPDATE runs SET done = done + 1 WHERE id = ?", (run_id,))
        self._set_node(run_id, node_id, status="done", outputs=json.dumps([asset["id"]]), progress=1.0, finished_at=time.time())
        self.publish_run(run_id)

    async def _execute_stitch_video(
        self,
        run_id: str,
        node_id: str,
        run: dict[str, Any],
        data: dict[str, Any],
        input_paths: list[Path],
    ) -> None:
        clip_paths = [p for p in input_paths if p.is_file()]
        if not clip_paths:
            raise GraphError("Bước Ghép video không tìm thấy file MP4 hợp lệ")
        if not video_media.is_ffmpeg_available():
            raise GraphError("Cần FFmpeg trong container để ghép video")
        ratio = str(data.get("ratio") or "9:16")
        fps = 24 if int(data.get("fps") or 30) == 24 else 30
        folder = save_folder(data.get("folder") or run["folder"])
        config.VIDEO_JOBS_DIR.mkdir(parents=True, exist_ok=True)
        staged = config.VIDEO_JOBS_DIR / f"stitch-{db.new_id()}.mp4"
        self._set_node(run_id, node_id, progress=0.25)
        self.publish_run(run_id)
        try:
            await asyncio.to_thread(video_media.stitch_clips, clip_paths, staged, ratio=ratio, fps=fps)
            filename = f"video-ghep-{len(clip_paths)}canh-{time.strftime('%Y%m%d-%H%M%S')}.mp4"
            target = await asyncio.to_thread(files.save_video, staged, folder, filename)
        finally:
            staged.unlink(missing_ok=True)
        thumb_candidate = config.VIDEO_JOBS_DIR / f"stitch-{target.stem}.jpg"
        has_thumb = await asyncio.to_thread(video_media.extract_thumbnail, target, thumb_candidate)
        thumb_path = str(thumb_candidate) if has_thumb else None
        w, h = video_media.video_dimensions(ratio)
        asset = db.insert_asset(
            str(target),
            "video",
            w,
            h,
            False,
            {
                "kind": "stitchVideo",
                "name": target.name,
                "clipCount": len(clip_paths),
                "ratio": ratio,
                "fps": fps,
                "createdAt": time.time(),
            },
        )
        db.upsert_folder(str(folder), folder.name, touch=True)
        broker.publish("folder", {"path": str(folder)})
        result_payload = {
            "videoUrl": files.file_url(target),
            "thumbUrl": files.file_url(thumb_path) if thumb_path else None,
            "name": target.name,
            "clipCount": len(clip_paths),
        }
        db.execute("UPDATE runs SET done = done + 1 WHERE id = ?", (run_id,))
        self._set_node(
            run_id,
            node_id,
            status="done",
            outputs=json.dumps([asset["id"]]),
            result=json.dumps(result_payload, ensure_ascii=False),
            progress=1.0,
            finished_at=time.time(),
        )
        self.publish_run(run_id)

    async def _execute_banner_overlay(
        self,
        run_id: str,
        node_id: str,
        run: dict[str, Any],
        data: dict[str, Any],
        input_paths: list[Path],
    ) -> None:
        if not input_paths:
            raise GraphError("Bước Banner & Chữ chưa có ảnh nền đầu vào")
        folder = save_folder(data.get("folder") or run["folder"])
        headline = str(data.get("headline") or "").strip()
        subtext = str(data.get("subtext") or "").strip()
        badge = str(data.get("badge") or "").strip()
        cta = str(data.get("cta") or "").strip()
        brand = str(data.get("brand") or "").strip()
        pos_raw = str(data.get("position") or "bottom").strip().lower()
        position = pos_raw if pos_raw in ("bottom", "top", "center") else "bottom"
        theme_raw = str(data.get("theme") or "dark").strip().lower()
        theme = theme_raw if theme_raw in ("dark", "light", "promo", "luxury") else "dark"
        logo_path = input_paths[1] if len(input_paths) > 1 and input_paths[1].is_file() else None
        png_bytes = await asyncio.to_thread(
            workflow_media.render_banner_overlay,
            input_paths[0],
            headline=headline,
            subtext=subtext,
            badge=badge,
            cta=cta,
            brand=brand,
            position=position,  # type: ignore[arg-type]
            theme=theme,  # type: ignore[arg-type]
            logo_path=logo_path,
        )
        meta = {"kind": "bannerOverlay", "headline": headline, "theme": theme, "position": position, "createdAt": time.time()}
        filename = f"banner-{slug(headline or input_paths[0].stem, 28)}-{time.strftime('%Y%m%d-%H%M%S')}.png"
        target, width, height, alpha = await asyncio.to_thread(files.save_result, png_bytes, folder, filename, meta, False)
        asset = db.insert_asset(
            str(target), "generated", width, height, alpha, {**meta, "name": target.name, "width": width, "height": height}
        )
        db.upsert_folder(str(folder), folder.name, touch=True)
        broker.publish("folder", {"path": str(folder)})
        db.execute("UPDATE runs SET done = done + 1 WHERE id = ?", (run_id,))
        self._set_node(run_id, node_id, status="done", outputs=json.dumps([asset["id"]]), progress=1.0, finished_at=time.time())
        self.publish_run(run_id)

    async def _execute_resize_crop(
        self,
        run_id: str,
        node_id: str,
        run: dict[str, Any],
        data: dict[str, Any],
        input_paths: list[Path],
    ) -> None:
        if not input_paths:
            raise GraphError("Bước Đa kích cỡ chưa có ảnh đầu vào")
        raw_ratios = data.get("ratios")
        ratios = [str(r) for r in (raw_ratios if isinstance(raw_ratios, list) else []) if str(r) in VALID_VIDEO_RATIOS][:6]
        if not ratios:
            raise GraphError("Chọn ít nhất 1 tỷ lệ xuất hợp lệ cho bước Đa kích cỡ")
        fit_raw = str(data.get("fit") or "cover").strip().lower()
        fit = "contain" if fit_raw == "contain" else "cover"
        folder = save_folder(data.get("folder") or run["folder"])
        outputs: list[str] = []
        stem = slug(input_paths[0].stem, 24)
        for idx, ratio in enumerate(ratios, start=1):
            if run_id in self.canceled:
                raise asyncio.CancelledError
            png_bytes, tw, th = await asyncio.to_thread(
                workflow_media.render_resize_variant,
                input_paths[0],
                ratio=ratio,
                fit=fit,  # type: ignore[arg-type]
            )
            rtag = ratio.replace(":", "x")
            meta = {"kind": "resizeCrop", "ratio": ratio, "fit": fit, "createdAt": time.time()}
            filename = f"{stem}-{rtag}-{time.strftime('%Y%m%d-%H%M%S')}.png"
            target, width, height, alpha = await asyncio.to_thread(files.save_result, png_bytes, folder, filename, meta, False)
            asset = db.insert_asset(
                str(target),
                "generated",
                width,
                height,
                alpha,
                {**meta, "name": target.name, "width": tw, "height": th},
            )
            outputs.append(asset["id"])
            db.execute("UPDATE runs SET done = done + 1 WHERE id = ?", (run_id,))
            self._set_node(run_id, node_id, outputs=json.dumps(outputs), progress=idx / len(ratios))
            self.publish_run(run_id)
        db.upsert_folder(str(folder), folder.name, touch=True)
        broker.publish("folder", {"path": str(folder)})
        self._set_node(run_id, node_id, status="done", outputs=json.dumps(outputs), progress=1.0, finished_at=time.time())
        self.publish_run(run_id)

    async def _execute_social_copy(
        self,
        run_id: str,
        node_id: str,
        data: dict[str, Any],
        inputs: list[dict[str, Any]],
        ref_labels: list[str],
        ref_notes: list[str],
        prompt_edges: list[dict[str, Any]],
    ) -> None:
        platform = str(data.get("platform") or "tiktok").strip().lower()
        tone = str(data.get("tone") or "sales").strip().lower()
        brief = str(data.get("brief") or "").strip()
        image_paths: list[Path] = []
        for asset in inputs:
            p = Path(asset["path"])
            if p.suffix.lower() in config.IMAGE_EXTENSIONS and p.is_file():
                image_paths.append(p)
        image_paths = image_paths[:4]

        context_lines = [
            f"Platform: {platform}",
            f"Tone: {tone}",
        ]
        if brief:
            context_lines.append(f"Brand/Offer brief:\n{brief}")
        if ref_labels:
            context_lines.append(f"Attached media labels: {', '.join(ref_labels)}")
        if ref_notes:
            context_lines.extend(ref_notes)
        if prompt_edges:
            edge = prompt_edges[0]
            src_row = db.one("SELECT result FROM run_nodes WHERE run_id = ? AND node_id = ?", (run_id, edge["source"]))
            if src_row and src_row.get("result"):
                try:
                    planned = json.loads(src_row["result"]).get("prompts") or []
                    if planned:
                        context_lines.append(f"Campaign prompt context:\n{str(planned[0])[:1000]}")
                except (ValueError, TypeError):
                    pass

        raw = await provider_client.enhance("\n\n".join(context_lines), image_paths, SOCIAL_COPY_SYSTEM, max_tokens=1600)
        parsed = _parse_social_copy(raw, platform, tone)
        self._set_node(
            run_id,
            node_id,
            status="done",
            progress=1.0,
            result=json.dumps(parsed, ensure_ascii=False),
            finished_at=time.time(),
        )
        self.publish_run(run_id)

    async def enhance(self, prompt: str, image_paths: list[Path]) -> str:
        if not prompt.strip():
            raise GraphError("Write a prompt first")
        prompt_file = config.PROMPTS_DIR / ("pe_i2i.txt" if image_paths else "pe_t2i.txt")
        instructions = prompt_file.read_text(encoding="utf-8").strip()
        raw = await provider_client.enhance(prompt, image_paths, instructions)
        return _extract_enhanced_prompt(raw)

    async def cancel(self, run_id: str) -> None:
        run = db.one("SELECT status FROM runs WHERE id = ?", (run_id,))
        if not run or run["status"] not in ACTIVE:
            return
        self.canceled.add(run_id)
        active = [task for (rid, _), task in list(self._tasks.items()) if rid == run_id and not task.done()]
        for task in active:
            task.cancel()
        if active:
            await asyncio.gather(*active, return_exceptions=True)
        self._advance(run_id)


executor = Executor()
