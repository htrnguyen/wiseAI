"""Local Streamable HTTP MCP Server (JSON-RPC 2.0) exposed at POST /mcp."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from . import db, prompt_hub
from .api import CreateBody, SocialCopyBody, create, social_copy
from .executor import executor

mcp_router = APIRouter()

MCP_PROTOCOL_VERSION = "2025-03-26"

MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "wiseai_search_prompts",
        "description": "Search cached raw prompt templates inside WiseAI Studio Prompt Hub.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Keyword to match title, prompt, or tags"},
                "collection": {
                    "type": "string",
                    "description": "affiliate | sales | content | review | beauty | fashion | lifestyle",
                },
                "category": {
                    "type": "string",
                    "description": "affiliate | sales | content | review | product | poster | editorial | vlog | social | typography | 3d | custom",
                },
                "favorite_only": {"type": "boolean"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
            },
        },
    },
    {
        "name": "wiseai_save_prompt",
        "description": "Save a raw prompt template into WiseAI Studio Prompt Hub favorites.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "prompt": {"type": "string"},
                "category": {"type": "string"},
                "tags": {"type": "array", "items": {"type": "string"}},
                "aspect": {"type": "string"},
            },
            "required": ["title", "prompt"],
        },
    },
    {
        "name": "wiseai_social_copy",
        "description": "Generate ready-to-post social captions (Facebook, Instagram, Threads) with tone, length, and optional 3 A/B/C variants.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string"},
                "platform": {"type": "string", "enum": ["facebook", "instagram", "threads"]},
                "tone": {"type": "string"},
                "length": {"type": "string", "enum": ["short", "medium", "long"]},
                "goal": {"type": "string"},
                "variants": {"type": "integer", "minimum": 1, "maximum": 3},
            },
            "required": ["prompt"],
        },
    },
    {
        "name": "wiseai_create_image",
        "description": "Queue an image generation or conversational edit run in WiseAI Studio.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string"},
                "aspect": {"type": "string"},
                "size": {"type": "string", "enum": ["1k", "2k"]},
                "quality": {"type": "string", "enum": ["fast", "standard", "best"]},
                "count": {"type": "integer", "minimum": 1, "maximum": 4},
                "edit_from_asset_id": {"type": "string"},
                "thread_id": {"type": "string"},
            },
            "required": ["prompt"],
        },
    },
    {
        "name": "wiseai_get_run",
        "description": "Fetch status, progress, outputs, and error details for a WiseAI Studio run ID.",
        "inputSchema": {
            "type": "object",
            "properties": {"run_id": {"type": "string"}},
            "required": ["run_id"],
        },
    },
]


def _rpc_result(req_id: Any, result: Any) -> JSONResponse:
    return JSONResponse({"jsonrpc": "2.0", "id": req_id, "result": result})


def _rpc_error(req_id: Any, code: int, message: str, status_code: int = 200) -> JSONResponse:
    return JSONResponse({"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}, status_code=status_code)


async def _call_tool(name: str, args: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    if name == "wiseai_search_prompts":
        res = prompt_hub.list_prompts(
            q=str(args.get("query") or ""),
            category=str(args.get("category") or ""),
            collection=str(args.get("collection") or ""),
            favorite_only=bool(args.get("favorite_only")),
            limit=int(args.get("limit") or 20),
        )
        return res, False

    if name == "wiseai_save_prompt":
        created = prompt_hub.create_prompt(
            title=str(args.get("title") or ""),
            prompt=str(args.get("prompt") or ""),
            category=str(args.get("category") or "custom"),
            tags=list(args.get("tags") or []) if isinstance(args.get("tags"), list) else [],
            aspect=str(args.get("aspect") or "auto"),
        )
        return created, False

    if name == "wiseai_social_copy":
        copy_body = SocialCopyBody(
            prompt=str(args.get("prompt") or ""),
            caption="",
            platform=args.get("platform") or "facebook",
            tone=str(args.get("tone") or "tự nhiên, thu hút"),
            length=args.get("length") or "medium",
            goal=str(args.get("goal") or ""),
            variants=int(args.get("variants") or 1),
        )
        return await social_copy(copy_body), False

    if name == "wiseai_create_image":
        create_body = CreateBody(
            prompt=str(args.get("prompt") or ""),
            aspect=args.get("aspect") or "auto",
            size=args.get("size") or "1k",
            quality=args.get("quality") or "standard",
            count=int(args.get("count") or 1),
            avoid="",
            parentRunId=None,
            editFromAssetId=args.get("edit_from_asset_id"),
            threadId=args.get("thread_id"),
        )
        return await create(create_body), False

    if name == "wiseai_get_run":
        run_id = str(args.get("run_id") or "").strip()
        row = db.one("SELECT * FROM runs WHERE id = ?", (run_id,))
        if not row:
            return {"error": f"Run {run_id} not found"}, True
        return executor.summary(row), False

    return {"error": f"Unknown tool: {name}"}, True


@mcp_router.post("/mcp")
async def mcp_endpoint(request: Request) -> Response:
    try:
        payload = await request.json()
    except Exception:
        return _rpc_error(None, -32700, "Invalid JSON payload", status_code=400)
    if not isinstance(payload, dict) or payload.get("jsonrpc") != "2.0":
        return _rpc_error(payload.get("id") if isinstance(payload, dict) else None, -32600, "Invalid JSON-RPC 2.0 request")

    req_id = payload.get("id")
    method = str(payload.get("method") or "")
    raw_params = payload.get("params")
    params: dict[str, Any] = raw_params if isinstance(raw_params, dict) else {}

    if method.startswith("notifications/"):
        return Response(status_code=204)
    if method == "ping":
        return _rpc_result(req_id, {})
    if method == "initialize":
        return _rpc_result(
            req_id,
            {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "wiseai-studio", "version": "1.0.0"},
            },
        )
    if method == "tools/list":
        return _rpc_result(req_id, {"tools": MCP_TOOLS})
    if method == "tools/call":
        name = str(params.get("name") or "")
        raw_args = params.get("arguments")
        arguments: dict[str, Any] = raw_args if isinstance(raw_args, dict) else {}
        try:
            data, is_error = await _call_tool(name, arguments)
        except Exception as err:
            data, is_error = {"error": str(err)}, True
        return _rpc_result(
            req_id,
            {
                "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}],
                "structuredContent": data,
                "isError": is_error,
            },
        )

    return _rpc_error(req_id, -32601, f"Method not found: {method}")
