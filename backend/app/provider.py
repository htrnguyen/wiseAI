"""Multi-provider AI adapter powered by LiteLLM with UI-editable SQLite config."""

from __future__ import annotations

import asyncio
import base64
import html
import io
import json
import logging
import math
import os
import re
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote, urljoin, urlsplit

import aiohttp
from PIL import Image, ImageDraw, ImageFont, ImageOps

from . import config, db
from .image_requests import IMAGE_LIMIT, format_prompt, image_size, quality_level

log = logging.getLogger("studio.provider")

MAX_INPUT_EDGE = 2048
MAX_VISION_EDGE = 768
MAX_IMAGE_BYTES = 12 * 1024 * 1024
MAX_OUTPUT_BYTES = 40 * 1024 * 1024
MAX_VIDEO_BYTES = 250 * 1024 * 1024
MAX_MODELS_BYTES = 5 * 1024 * 1024
REQUEST_TIMEOUT_SECONDS = 300
MAX_TRANSIENT_RETRIES = 2
TRANSIENT_RETRY_DELAYS = (2.0, 5.0)
MAX_UPSTREAM_RETRIES = 2
UPSTREAM_RETRY_DELAYS = (1.5, 3.0)
MAX_SAFETY_REWRITES = 1
TRANSIENT_STATUS_CODES = frozenset({429, 500, 502, 503, 504, 520, 521, 522, 523, 524})
MAX_DOWNLOAD_REDIRECTS = 3
_HTML_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_CODE_FENCE_RE = re.compile(r"^```[a-zA-Z0-9_-]*\s*\n(.*?)\n```$", re.DOTALL)
_TRANSIENT_STATUS_RE = re.compile(r"\b(?:429|500|502|503|504|520|521|522|523|524)\b")
_CONTENT_POLICY_MARKERS = (
    "contentpolicyviolation",
    "content_policy_violation",
    "content safety policy",
    "content policy",
    "safety system",
    "safety policy",
    "safety filter",
    "moderation",
    "policy violation",
    "violates our",
    "nsfw",
    "sensitive content",
    "blocked by",
)
_UPSTREAM_REJECTED_MARKERS = (
    "upstream rejected",
    "check the request format",
    "invalid_request_error",
    "rejected the request",
)
VISION_GROUNDING_INSTRUCTIONS = (
    "You are a precision visual prompt engineer. Preserve the user's exact prompt structure, headings, wording, "
    "and creative rules intact. Only enrich or anchor the subject and product details using concrete visual "
    "observations from the attached KOL / Product reference image(s) (face, hair, skin tone, outfit, packaging, "
    "colors, logo, label) without rewriting, summarizing, or contradicting the user's blueprint. "
    "Output ONLY the final prompt text with no explanations or markdown fences."
)
SAFETY_AUDIT_INSTRUCTIONS = (
    "You are a content-safety compliance editor for commercial AI image generation prompts. "
    "Audit the prompt for anything that could trigger content-safety or moderation policies "
    "(explicit, overly revealing, lingerie, intimate, suggestive, or voyeuristic framing; violence; hate; "
    "self-harm; or sensitive phrasing) and rewrite it into a strictly safe-for-work (SFW), tasteful, "
    "commercial/editorial photography prompt that legitimately complies with AI image-generation safety policies. "
    "Preserve the benign subject/KOL identity lock, product details, lighting, mood, color palette, composition "
    "quality, and the original language of the prompt. "
    "Output ONLY the revised prompt text with no explanations, warnings, or markdown fences."
)

ProviderMode = Literal["auto", "openai", "gemini", "openrouter", "azure", "custom_openai"]
VALID_MODES: set[str] = {"auto", "openai", "gemini", "openrouter", "azure", "custom_openai"}

_IMAGE_MODEL_RE = re.compile(
    r"image|imagen|flux|dall|banana|seedream|ideogram|recraft|midjourney|sdxl|stable-diffusion|kling-image|kling-.*multi-image",
    re.IGNORECASE,
)
_VIDEO_MODEL_RE = re.compile(
    r"veo|sora|kling(?!-image)|seedance|runway|luma|minimax|hailuo|pika|vidu|wan\d|hunyuan.*video|video",
    re.IGNORECASE,
)
_NON_CHAT_RE = re.compile(r"embedding|tts|whisper|veo|sora|moderation|audio", re.IGNORECASE)


def classify_models(model_ids: list[str]) -> dict[str, Any]:
    """Deduplicate, sort, and categorize model IDs into image, video, and text lists."""
    unique = sorted({mid.strip() for mid in model_ids if isinstance(mid, str) and mid.strip()})
    image_models = [mid for mid in unique if _IMAGE_MODEL_RE.search(mid) and not _NON_CHAT_RE.search(mid)]
    image_set = set(image_models)
    video_models = [mid for mid in unique if _VIDEO_MODEL_RE.search(mid) and mid not in image_set]
    text_models = [mid for mid in unique if mid not in image_set and not _NON_CHAT_RE.search(mid)]
    return {
        "imageModels": image_models,
        "videoModels": video_models,
        "textModels": text_models,
        "allModels": unique,
        "total": len(unique),
    }


class ProviderError(Exception):
    """A safe, user-facing provider request or configuration error."""

    def __init__(self, message: str, *, allow_fallback: bool = True) -> None:
        super().__init__(message)
        self.allow_fallback = allow_fallback


@dataclass(frozen=True)
class ProviderConfig:
    provider_mode: ProviderMode
    api_base: str
    api_key: str
    image_model: str
    image_edit_model: str
    text_model: str
    multi_image_edit: bool
    max_concurrency: int = config.DEFAULT_MAX_CONCURRENCY
    has_stored_key: bool = False
    has_env_key: bool = False
    llm_mode: ProviderMode = "auto"
    llm_api_base: str = ""
    llm_api_key: str = ""
    llm_has_stored_key: bool = False
    llm_has_env_key: bool = False
    image_fallback_model: str = ""
    video_mode: ProviderMode = "custom_openai"
    video_api_base: str = ""
    video_api_key: str = ""
    video_model: str = config.DEFAULT_VIDEO_MODEL
    video_has_stored_key: bool = False
    video_has_env_key: bool = False


def _import_litellm() -> Any:
    """Import litellm lazily with telemetry and noisy logging disabled."""
    os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
    import litellm

    litellm.telemetry = False
    litellm.suppress_debug_info = True
    litellm.drop_params = True
    logging.getLogger("LiteLLM").setLevel(logging.WARNING)
    return litellm


def mask_api_key(key: str) -> str:
    """Return a non-reversible preview of a configured API key."""
    key = key.strip()
    if not key:
        return ""
    if len(key) <= 8:
        return "••••"
    return f"{key[:3]}•••{key[-4:]}"


def _clean_error_body(text: str) -> str:
    """Extract a concise title or plain snippet when upstream returns an HTML error page (e.g. Cloudflare 524)."""
    low = text.lower()
    if "<html" in low or "<!doctype" in low or "<title" in low:
        match = _HTML_TITLE_RE.search(text)
        if match:
            title = " ".join(html.unescape(match.group(1)).split())
            if title:
                return title[:220]
        stripped = " ".join(html.unescape(_HTML_TAG_RE.sub(" ", text)).split())
        if stripped:
            return stripped[:220]
    return text


def _is_transient_status(status_code: int) -> bool:
    return status_code in TRANSIENT_STATUS_CODES


def _is_transient_exception(error: Exception) -> bool:
    name = type(error).__name__
    if name in ("CancelledError", "AuthenticationError", "PermissionDeniedError", "NotFoundError", "BadRequestError"):
        return False
    status_code = getattr(error, "status_code", None)
    if isinstance(status_code, int):
        if _is_transient_status(status_code):
            return True
        if 400 <= status_code < 500:
            return False
    if name in ("RateLimitError", "Timeout", "APIConnectionError", "ServiceUnavailableError", "InternalServerError", "TimeoutError"):
        return True
    low = str(error).lower()
    if _TRANSIENT_STATUS_RE.search(low):
        return True
    return any(
        tok in low
        for tok in (
            "rate limit",
            "too many requests",
            "timed out",
            "timeout",
            "bad gateway",
            "gateway time-out",
            "service unavailable",
            "temporarily unavailable",
            "overloaded",
            "connection reset",
            "server disconnected",
        )
    )


def _standard_openai_size(aspect: str) -> str:
    if aspect in ("16:9", "3:2", "4:3"):
        return "1536x1024"
    if aspect in ("9:16", "2:3", "3:4", "4:5"):
        return "1024x1536"
    return "1024x1024"


def _is_size_rejection(error: Exception, secret: str) -> bool:
    status_code = getattr(error, "status_code", None)
    name = type(error).__name__
    if name != "BadRequestError" and status_code != 400:
        return False
    return "size" in _sanitize_error_message(str(error), secret).lower()


def _is_content_policy_error(error: Exception, secret: str) -> bool:
    if type(error).__name__ == "ContentPolicyViolationError":
        return True
    low = _sanitize_error_message(str(error), secret).lower()
    return any(marker in low for marker in _CONTENT_POLICY_MARKERS)


def _is_upstream_rejected_error(error: Exception, secret: str) -> bool:
    status_code = getattr(error, "status_code", None)
    name = type(error).__name__
    if name != "BadRequestError" and status_code != 400:
        return False
    low = _sanitize_error_message(str(error), secret).lower()
    return any(marker in low for marker in _UPSTREAM_REJECTED_MARKERS)


def _strip_code_fences(text: str) -> str:
    stripped = text.strip()
    match = _CODE_FENCE_RE.match(stripped)
    if match:
        return match.group(1).strip()
    return stripped


def _sanitize_error_message(message: str, secret: str) -> str:
    text = str(message or "").strip()
    if secret:
        text = text.replace(secret, "***")
    text = _clean_error_body(text)
    first_line = text.splitlines()[0].strip() if text else "Provider request failed"
    return first_line[:260]


def _validate_api_base(raw: str) -> str:
    base = raw.strip().rstrip("/")
    if not base:
        return ""
    parsed = urlsplit(base)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
        raise ProviderError("API Base URL must be a valid http(s) URL without embedded credentials.")
    return base


def _stored_settings() -> dict[str, Any]:
    raw = db.get_setting("provider", {})
    return raw if isinstance(raw, dict) else {}


def _normalize_mode(raw: Any, fallback: ProviderMode = "auto") -> ProviderMode:
    val = str(raw or "").strip().lower()
    return val if val in VALID_MODES else fallback  # type: ignore[return-value]


def load_provider_config() -> ProviderConfig:
    """Merge SQLite UI settings (3-endpoint llm/image/video + legacy flat keys) over env defaults."""
    stored = _stored_settings()
    legacy_mode = _normalize_mode(stored.get("providerMode") or config.DEFAULT_PROVIDER_MODE or "auto")
    legacy_base = str(stored.get("apiBase") or "").strip().rstrip("/") if "apiBase" in stored else config.DEFAULT_API_BASE
    legacy_stored_key = str(stored.get("apiKey") or "").strip()

    raw_img_sub = stored.get("image")
    raw_llm_sub = stored.get("llm")
    raw_video_sub = stored.get("video")
    img_sub: dict[str, Any] = raw_img_sub if isinstance(raw_img_sub, dict) else {}
    llm_sub: dict[str, Any] = raw_llm_sub if isinstance(raw_llm_sub, dict) else {}
    video_sub: dict[str, Any] = raw_video_sub if isinstance(raw_video_sub, dict) else {}

    img_env_mode = _normalize_mode(config.DEFAULT_IMAGE_PROVIDER_MODE, legacy_mode)
    img_mode = _normalize_mode(img_sub.get("providerMode") or stored.get("providerMode") or img_env_mode, img_env_mode)
    if "apiBase" in img_sub:
        img_base = str(img_sub.get("apiBase") or "").strip().rstrip("/")
    else:
        img_base = config.DEFAULT_IMAGE_API_BASE or legacy_base
    img_stored_key = str(img_sub.get("apiKey") or "").strip() or legacy_stored_key
    img_env_key = config.DEFAULT_IMAGE_API_KEY or config.DEFAULT_API_KEY
    img_key = img_stored_key or img_env_key

    llm_env_mode = _normalize_mode(config.DEFAULT_LLM_PROVIDER_MODE, legacy_mode)
    llm_mode = _normalize_mode(llm_sub.get("providerMode") or stored.get("providerMode") or llm_env_mode, llm_env_mode)
    if "apiBase" in llm_sub:
        llm_base = str(llm_sub.get("apiBase") or "").strip().rstrip("/")
    else:
        llm_base = config.DEFAULT_LLM_API_BASE or legacy_base
    llm_stored_key = str(llm_sub.get("apiKey") or "").strip() or legacy_stored_key
    llm_env_key = config.DEFAULT_LLM_API_KEY or config.DEFAULT_API_KEY
    llm_key = llm_stored_key or llm_env_key

    image_model = str(img_sub.get("model") or stored.get("imageModel") or "").strip() or config.DEFAULT_IMAGE_MODEL
    if "editModel" in img_sub:
        image_edit_model = str(img_sub.get("editModel") or "").strip()
    elif "imageEditModel" in stored:
        image_edit_model = str(stored.get("imageEditModel") or "").strip()
    else:
        image_edit_model = config.DEFAULT_IMAGE_EDIT_MODEL
    if "fallbackModel" in img_sub:
        image_fallback_model = str(img_sub.get("fallbackModel") or "").strip()
    elif "imageFallbackModel" in stored:
        image_fallback_model = str(stored.get("imageFallbackModel") or "").strip()
    else:
        image_fallback_model = config.DEFAULT_IMAGE_FALLBACK_MODEL
    text_model = str(llm_sub.get("model") or stored.get("textModel") or "").strip() or config.DEFAULT_TEXT_MODEL

    if "multiImageEdit" in img_sub:
        multi_image_edit = bool(img_sub.get("multiImageEdit"))
    elif "multiImageEdit" in stored:
        multi_image_edit = bool(stored.get("multiImageEdit"))
    else:
        multi_image_edit = config.DEFAULT_MULTI_IMAGE_EDIT

    raw_concurrency = img_sub.get("maxConcurrency") if "maxConcurrency" in img_sub else stored.get("maxConcurrency")
    try:
        max_concurrency = max(1, min(12, int(raw_concurrency))) if raw_concurrency is not None else config.DEFAULT_MAX_CONCURRENCY
    except (TypeError, ValueError):
        max_concurrency = config.DEFAULT_MAX_CONCURRENCY

    # Video endpoint stays isolated from llm/image apiBase and apiKey.
    video_env_mode = _normalize_mode(config.DEFAULT_VIDEO_PROVIDER_MODE, "custom_openai")
    video_mode = _normalize_mode(video_sub.get("providerMode") or video_env_mode, video_env_mode)
    if "apiBase" in video_sub:
        video_base = str(video_sub.get("apiBase") or "").strip().rstrip("/")
    else:
        video_base = config.DEFAULT_VIDEO_API_BASE
    video_stored_key = str(video_sub.get("apiKey") or "").strip()
    video_env_key = config.DEFAULT_VIDEO_API_KEY
    video_key = video_stored_key or video_env_key
    video_model = str(video_sub.get("model") or stored.get("videoModel") or "").strip() or config.DEFAULT_VIDEO_MODEL

    return ProviderConfig(
        provider_mode=img_mode,
        api_base=img_base,
        api_key=img_key,
        image_model=image_model,
        image_edit_model=image_edit_model,
        text_model=text_model,
        multi_image_edit=multi_image_edit,
        max_concurrency=max_concurrency,
        has_stored_key=bool(img_stored_key),
        has_env_key=bool(img_env_key),
        llm_mode=llm_mode,
        llm_api_base=llm_base,
        llm_api_key=llm_key,
        llm_has_stored_key=bool(llm_stored_key),
        llm_has_env_key=bool(llm_env_key),
        image_fallback_model=image_fallback_model,
        video_mode=video_mode,
        video_api_base=video_base,
        video_api_key=video_key,
        video_model=video_model,
        video_has_stored_key=bool(video_stored_key),
        video_has_env_key=bool(video_env_key),
    )


def _resolve_copy_key(source_kind: str, patch: dict[str, Any], prev_cfg: ProviderConfig) -> str:
    """Resolve an API key from another endpoint server-side without ever exposing it to clients."""
    src_patch = patch.get(source_kind)
    if isinstance(src_patch, dict):
        typed = str(src_patch.get("apiKey") or "").strip()
        if typed:
            return typed
    if source_kind == "llm":
        return prev_cfg.llm_api_key
    if source_kind == "image":
        return prev_cfg.api_key
    if source_kind == "video":
        return prev_cfg.video_api_key
    return ""


def _apply_endpoint_patch(
    target: dict[str, Any],
    sub_patch: dict[str, Any],
    *,
    kind: Literal["llm", "image", "video"],
    full_patch: dict[str, Any],
    prev_cfg: ProviderConfig,
) -> dict[str, Any]:
    out = dict(target)
    if "providerMode" in sub_patch and sub_patch["providerMode"] is not None:
        mode = str(sub_patch["providerMode"]).strip().lower()
        if mode not in VALID_MODES:
            raise ProviderError(f"Unsupported provider mode: {mode}")
        out["providerMode"] = mode
    if "apiBase" in sub_patch and sub_patch["apiBase"] is not None:
        out["apiBase"] = _validate_api_base(str(sub_patch["apiBase"]))
    if sub_patch.get("clearApiKey"):
        out["apiKey"] = ""
    elif isinstance(sub_patch.get("apiKey"), str) and str(sub_patch["apiKey"]).strip():
        out["apiKey"] = str(sub_patch["apiKey"]).strip()
    elif isinstance(sub_patch.get("copyKeyFrom"), str) and sub_patch["copyKeyFrom"] in ("llm", "image", "video"):
        copied = _resolve_copy_key(str(sub_patch["copyKeyFrom"]), full_patch, prev_cfg)
        if copied:
            out["apiKey"] = copied
    if "model" in sub_patch and sub_patch["model"] is not None:
        model = str(sub_patch["model"]).strip()
        if model:
            out["model"] = model
    if kind == "image":
        if "editModel" in sub_patch and sub_patch["editModel"] is not None:
            out["editModel"] = str(sub_patch["editModel"]).strip()
        if "fallbackModel" in sub_patch and sub_patch["fallbackModel"] is not None:
            out["fallbackModel"] = str(sub_patch["fallbackModel"]).strip()
        if "multiImageEdit" in sub_patch and sub_patch["multiImageEdit"] is not None:
            out["multiImageEdit"] = bool(sub_patch["multiImageEdit"])
        if "maxConcurrency" in sub_patch and sub_patch["maxConcurrency"] is not None:
            try:
                out["maxConcurrency"] = max(1, min(12, int(sub_patch["maxConcurrency"])))
            except (TypeError, ValueError) as error:
                raise ProviderError("Parallel tasks must be a number between 1 and 12.") from error
    return out


def save_provider_config(patch: dict[str, Any]) -> ProviderConfig:
    """Persist unified 3-endpoint settings (llm, image, video) plus legacy flat keys to SQLite."""
    prev_cfg = load_provider_config()
    current = dict(_stored_settings())
    img_cur = dict(current["image"]) if isinstance(current.get("image"), dict) else {}
    llm_cur = dict(current["llm"]) if isinstance(current.get("llm"), dict) else {}
    video_cur = dict(current["video"]) if isinstance(current.get("video"), dict) else {}

    # Backfill sub-dicts from legacy flat keys so partial updates never wipe existing values.
    if not img_cur and (current.get("apiBase") or current.get("apiKey") or current.get("providerMode")):
        img_cur = {
            "providerMode": current.get("providerMode", prev_cfg.provider_mode),
            "apiBase": current.get("apiBase", prev_cfg.api_base),
            "apiKey": current.get("apiKey", ""),
            "model": current.get("imageModel", prev_cfg.image_model),
            "editModel": current.get("imageEditModel", prev_cfg.image_edit_model),
            "fallbackModel": current.get("imageFallbackModel", prev_cfg.image_fallback_model),
        }
    if not llm_cur and (current.get("apiBase") or current.get("apiKey") or current.get("providerMode")):
        llm_cur = {
            "providerMode": current.get("providerMode", prev_cfg.llm_mode),
            "apiBase": current.get("apiBase", prev_cfg.llm_api_base),
            "apiKey": current.get("apiKey", ""),
            "model": current.get("textModel", prev_cfg.text_model),
        }

    # Legacy flat field handling
    if "providerMode" in patch and patch["providerMode"] is not None:
        mode = str(patch["providerMode"]).strip().lower()
        if mode not in VALID_MODES:
            raise ProviderError(f"Unsupported provider mode: {mode}")
        current["providerMode"] = mode
        img_cur.setdefault("providerMode", mode)
        llm_cur.setdefault("providerMode", mode)

    if "apiBase" in patch and patch["apiBase"] is not None:
        validated_base = _validate_api_base(str(patch["apiBase"]))
        current["apiBase"] = validated_base
        if not isinstance(patch.get("image"), dict):
            img_cur["apiBase"] = validated_base
        if not isinstance(patch.get("llm"), dict):
            llm_cur["apiBase"] = validated_base

    if patch.get("clearApiKey"):
        current.pop("apiKey", None)
        if not isinstance(patch.get("image"), dict):
            img_cur["apiKey"] = ""
        if not isinstance(patch.get("llm"), dict):
            llm_cur["apiKey"] = ""
    elif "apiKey" in patch and patch["apiKey"] is not None:
        candidate = str(patch["apiKey"]).strip()
        if candidate:
            current["apiKey"] = candidate
            if not isinstance(patch.get("image"), dict):
                img_cur["apiKey"] = candidate
            if not isinstance(patch.get("llm"), dict):
                llm_cur["apiKey"] = candidate

    if "imageModel" in patch and patch["imageModel"] is not None:
        model = str(patch["imageModel"]).strip()
        if model:
            current["imageModel"] = model
            img_cur["model"] = model

    if "imageEditModel" in patch and patch["imageEditModel"] is not None:
        edit_m = str(patch["imageEditModel"]).strip()
        current["imageEditModel"] = edit_m
        img_cur["editModel"] = edit_m

    if "imageFallbackModel" in patch and patch["imageFallbackModel"] is not None:
        fb_m = str(patch["imageFallbackModel"]).strip()
        current["imageFallbackModel"] = fb_m
        img_cur["fallbackModel"] = fb_m

    if "textModel" in patch and patch["textModel"] is not None:
        model = str(patch["textModel"]).strip()
        if model:
            current["textModel"] = model
            llm_cur["model"] = model

    if "videoModel" in patch and patch["videoModel"] is not None:
        model = str(patch["videoModel"]).strip()
        if model:
            current["videoModel"] = model
            video_cur["model"] = model

    if "multiImageEdit" in patch and patch["multiImageEdit"] is not None:
        current["multiImageEdit"] = bool(patch["multiImageEdit"])
        img_cur["multiImageEdit"] = bool(patch["multiImageEdit"])

    if "maxConcurrency" in patch and patch["maxConcurrency"] is not None:
        try:
            conc = max(1, min(12, int(patch["maxConcurrency"])))
        except (TypeError, ValueError) as error:
            raise ProviderError("Parallel tasks must be a number between 1 and 12.") from error
        current["maxConcurrency"] = conc
        img_cur["maxConcurrency"] = conc

    # Structured 3-endpoint patches
    if isinstance(patch.get("image"), dict):
        img_cur = _apply_endpoint_patch(img_cur, patch["image"], kind="image", full_patch=patch, prev_cfg=prev_cfg)
        if "providerMode" in img_cur:
            current["providerMode"] = img_cur["providerMode"]
        if "apiBase" in img_cur:
            current["apiBase"] = img_cur["apiBase"]
        if "model" in img_cur:
            current["imageModel"] = img_cur["model"]
        if "editModel" in img_cur:
            current["imageEditModel"] = img_cur["editModel"]
        if "fallbackModel" in img_cur:
            current["imageFallbackModel"] = img_cur["fallbackModel"]
        if "multiImageEdit" in img_cur:
            current["multiImageEdit"] = bool(img_cur["multiImageEdit"])
        if "maxConcurrency" in img_cur:
            current["maxConcurrency"] = img_cur["maxConcurrency"]
        # Keep legacy flat apiKey cleared if user explicitly cleared image key
        if patch["image"].get("clearApiKey"):
            current.pop("apiKey", None)

    if isinstance(patch.get("llm"), dict):
        llm_cur = _apply_endpoint_patch(llm_cur, patch["llm"], kind="llm", full_patch=patch, prev_cfg=prev_cfg)
        if "model" in llm_cur:
            current["textModel"] = llm_cur["model"]
        if patch["llm"].get("clearApiKey"):
            current.pop("apiKey", None)

    if isinstance(patch.get("video"), dict):
        video_cur = _apply_endpoint_patch(video_cur, patch["video"], kind="video", full_patch=patch, prev_cfg=prev_cfg)
        if "model" in video_cur:
            current["videoModel"] = video_cur["model"]

    if img_cur:
        current["image"] = img_cur
    if llm_cur:
        current["llm"] = llm_cur
    if video_cur:
        current["video"] = video_cur

    db.set_setting("provider", current)
    return load_provider_config()


def public_status(cfg: ProviderConfig | None = None) -> dict[str, Any]:
    """Safe, non-secret status object (legacy flat fields + structured 3-endpoint map)."""
    active = cfg or load_provider_config()
    return {
        "configured": bool(active.api_key or active.llm_api_key or active.video_api_key),
        "hasStoredKey": active.has_stored_key,
        "hasEnvKey": active.has_env_key,
        "apiKeyPreview": mask_api_key(active.api_key),
        "providerMode": active.provider_mode,
        "apiBase": active.api_base,
        "imageModel": active.image_model,
        "imageEditModel": active.image_edit_model,
        "imageFallbackModel": active.image_fallback_model,
        "textModel": active.text_model,
        "videoModel": active.video_model,
        "multiImageEdit": active.multi_image_edit,
        "maxConcurrency": active.max_concurrency,
        "endpoints": {
            "llm": {
                "configured": bool(active.llm_api_key),
                "hasStoredKey": active.llm_has_stored_key,
                "hasEnvKey": active.llm_has_env_key,
                "apiKeyPreview": mask_api_key(active.llm_api_key),
                "providerMode": active.llm_mode,
                "apiBase": active.llm_api_base,
                "model": active.text_model,
            },
            "image": {
                "configured": bool(active.api_key),
                "hasStoredKey": active.has_stored_key,
                "hasEnvKey": active.has_env_key,
                "apiKeyPreview": mask_api_key(active.api_key),
                "providerMode": active.provider_mode,
                "apiBase": active.api_base,
                "model": active.image_model,
                "editModel": active.image_edit_model,
                "fallbackModel": active.image_fallback_model,
                "multiImageEdit": active.multi_image_edit,
                "maxConcurrency": active.max_concurrency,
            },
            "video": {
                "configured": bool(active.video_api_key and active.video_api_base),
                "hasStoredKey": active.video_has_stored_key,
                "hasEnvKey": active.video_has_env_key,
                "apiKeyPreview": mask_api_key(active.video_api_key),
                "providerMode": active.video_mode,
                "apiBase": active.video_api_base,
                "model": active.video_model,
            },
        },
    }


def build_litellm_kwargs(cfg: ProviderConfig, model: str, *, kind: Literal["image", "llm"] = "image") -> dict[str, Any]:
    """Build common LiteLLM request arguments routed to the matching endpoint (image vs llm)."""
    if kind == "llm":
        mode = cfg.llm_mode or cfg.provider_mode
        api_base = cfg.llm_api_base or cfg.api_base
        api_key = cfg.llm_api_key or cfg.api_key
    else:
        mode = cfg.provider_mode
        api_base = cfg.api_base
        api_key = cfg.api_key
    kwargs: dict[str, Any] = {
        "model": model,
        "api_key": api_key,
        "drop_params": True,
        "timeout": REQUEST_TIMEOUT_SECONDS,
    }
    if api_base:
        kwargs["api_base"] = api_base

    if mode == "custom_openai" or (mode == "auto" and api_base):
        kwargs["custom_llm_provider"] = "openai"
    elif mode in {"openai", "gemini", "openrouter", "azure"}:
        kwargs["custom_llm_provider"] = mode
    return kwargs


@lru_cache(maxsize=32)
def _normalized_image_cached(
    path_str: str,
    _mtime_ns: int,
    _size_bytes: int,
    flatten: bool,
    max_edge: int = MAX_INPUT_EDGE,
) -> tuple[bytes, str]:
    with Image.open(path_str) as source:
        image = ImageOps.exif_transpose(source)
        image.load()
        alpha = image.mode in ("RGBA", "LA", "PA") or (image.mode == "P" and "transparency" in image.info)
        if alpha:
            image = image.convert("RGBA")
            if flatten:
                bg = Image.new("RGBA", image.size, (255, 255, 255, 255))
                image = Image.alpha_composite(bg, image).convert("RGB")
                alpha = False
        else:
            image = image.convert("RGB")
        image.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)

        while True:
            buffer = io.BytesIO()
            if alpha:
                image.save(buffer, format="PNG", compress_level=1)
                mime = "image/png"
            else:
                image.save(buffer, format="JPEG", quality=88, optimize=True)
                mime = "image/jpeg"
            data = buffer.getvalue()
            if len(data) <= MAX_IMAGE_BYTES:
                return data, mime
            if max(image.size) <= 512:
                raise ProviderError("An input image is too large to send to the API provider.")
            image.thumbnail((int(image.width * 0.8), int(image.height * 0.8)), Image.Resampling.LANCZOS)


def _normalized_image(path: Path, flatten: bool, max_edge: int = MAX_INPUT_EDGE) -> tuple[bytes, str]:
    st = path.stat()
    return _normalized_image_cached(str(path.resolve()), st.st_mtime_ns, st.st_size, flatten, max_edge)


def _data_url(path: Path, flatten: bool = True, max_edge: int = MAX_VISION_EDGE) -> str:
    data, mime = _normalized_image(path, flatten, max_edge=max_edge)
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


@lru_cache(maxsize=32)
def _compose_reference_sheet_cached(entries: tuple[tuple[str, str, int, int], ...]) -> tuple[bytes, str]:
    """Combine multiple reference images into one labeled PNG grid for single-image edit endpoints."""
    tile = 1024
    bar_h = 40
    cols = 2 if len(entries) <= 4 else 3
    rows = math.ceil(len(entries) / cols)
    canvas = Image.new("RGB", (cols * tile, rows * tile), (255, 255, 255))
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default()
    for index, (label, path_str, _mtime_ns, _size_bytes) in enumerate(entries):
        with Image.open(path_str) as source:
            img = ImageOps.exif_transpose(source).convert("RGBA")
        bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
        flat = Image.alpha_composite(bg, img).convert("RGB")
        flat.thumbnail((tile - 24, tile - bar_h - 24), Image.Resampling.LANCZOS)
        col, row = index % cols, index // cols
        cell_x, cell_y = col * tile, row * tile
        draw.rectangle([cell_x + 8, cell_y + 8, cell_x + tile - 8, cell_y + bar_h + 4], fill=(17, 24, 39))
        draw.text((cell_x + 20, cell_y + 18), label, fill=(255, 255, 255), font=font)
        x = cell_x + (tile - flat.width) // 2
        y = cell_y + bar_h + 8 + (tile - bar_h - 16 - flat.height) // 2
        canvas.paste(flat, (x, y))
    buffer = io.BytesIO()
    canvas.save(buffer, format="PNG", compress_level=1)
    return buffer.getvalue(), "image/png"


def _compose_reference_sheet(labeled_paths: list[tuple[str, Path]]) -> tuple[bytes, str]:
    entries = tuple((label, str(path.resolve()), path.stat().st_mtime_ns, path.stat().st_size) for label, path in labeled_paths)
    return _compose_reference_sheet_cached(entries)


def _anthropic_messages_url(api_base: str) -> str:
    base = api_base.rstrip("/")
    return f"{base}/messages" if base.endswith("/v1") else f"{base}/v1/messages"


def _parse_anthropic_sse(raw_text: str, secret: str = "") -> str:
    """Parse Anthropic Messages SSE stream text, falling back to plain JSON responses."""
    stripped = raw_text.lstrip()
    if stripped.startswith("{"):
        try:
            payload = json.loads(raw_text)
        except json.JSONDecodeError as error:
            raise ProviderError("Provider returned unreadable JSON from /messages.") from error
        if isinstance(payload, dict) and payload.get("type") == "error":
            err = payload.get("error")
            msg = err.get("message") if isinstance(err, dict) else str(err or payload)
            raise ProviderError(f"Provider /messages error: {_sanitize_error_message(str(msg), secret)}")
        blocks = payload.get("content") if isinstance(payload, dict) else None
        text_parts = [
            block.get("text", "")
            for block in (blocks if isinstance(blocks, list) else [])
            if isinstance(block, dict) and block.get("type") == "text"
        ]
        return "".join(text_parts).strip()

    chunks: list[str] = []
    for line in raw_text.splitlines():
        if not line.startswith("data:"):
            continue
        data_str = line[5:].strip()
        if not data_str or data_str == "[DONE]":
            continue
        try:
            event = json.loads(data_str)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        event_type = event.get("type")
        if event_type == "error":
            err = event.get("error")
            msg = err.get("message") if isinstance(err, dict) else str(err or event)
            raise ProviderError(f"Provider /messages stream error: {_sanitize_error_message(str(msg), secret)}")
        if event_type == "content_block_delta":
            delta = event.get("delta")
            if isinstance(delta, dict) and delta.get("type") == "text_delta" and isinstance(delta.get("text"), str):
                chunks.append(delta["text"])
        elif event_type == "message" and not chunks:
            blocks = event.get("content")
            if isinstance(blocks, list):
                for block in blocks:
                    if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str):
                        chunks.append(block["text"])
    return "".join(chunks).strip()


def _looks_like_image_error(text: str) -> bool:
    low = text.lower()
    return any(tok in low for tok in ("image", "vision", "multimodal", "unsupported content"))


def _looks_like_chat_route_blocked(text: str) -> bool:
    low = text.lower()
    return (
        "chat/completions" in low and any(tok in low for tok in ("blocked", "not found", "not allowed", "unsupported", "403", "404", "405"))
    ) or any(tok in low for tok in ("403", "404", "405", "permissiondeniederror", "notfounderror"))


def _named_bytes_io(data: bytes, filename: str) -> io.BytesIO:
    stream = io.BytesIO(data)
    stream.name = filename
    return stream


def _extract_attr_or_key(obj: Any, key: str) -> Any:
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


_VIDEO_MODEL_DURATION_RE = re.compile(r"(?:^|[-_/])(\d{1,2})s$", re.IGNORECASE)
_VIDEO_NEGATIVE_SECTION_RE = re.compile(
    r"\b(?:negative\s+constraints(?:\s*\([^)]*\))?|negative\s+prompt)\s*:",
    re.IGNORECASE,
)
_VIDEO_PROMPT_COMPACT_THRESHOLD = 3800
_VIDEO_PROMPT_COMPACT_TIERS = (3600, 1800)


def _model_fixed_duration(model: str) -> int | None:
    match = _VIDEO_MODEL_DURATION_RE.search(model.strip())
    if not match:
        return None
    val = int(match.group(1))
    return val if 2 <= val <= 30 else None


def _compact_video_prompt(text: str, max_chars: int) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip()
    if len(cleaned) <= max_chars:
        return cleaned
    neg_match = _VIDEO_NEGATIVE_SECTION_RE.search(cleaned)
    if neg_match and neg_match.start() >= 200:
        trimmed = cleaned[: neg_match.start()].rstrip(" .;,:-")
        if len(trimmed) <= max_chars:
            return trimmed
        cleaned = trimmed
    head = cleaned[:max_chars]
    min_cut = int(max_chars * 0.72)
    best_idx = -1
    best_sep = ""
    for sep in (". ", "! ", "? ", "; "):
        pos = head.rfind(sep)
        if pos >= min_cut and pos > best_idx:
            best_idx = pos
            best_sep = sep
    if best_idx >= min_cut:
        if best_sep == "; ":
            return head[:best_idx].rstrip(" .;,:-")
        return head[: best_idx + 1].strip()
    space_idx = head.rfind(" ")
    if space_idx >= min_cut:
        return head[:space_idx].rstrip(" .;,:-")
    return head.rstrip(" .;,:-") or cleaned[:max_chars]


def _origin_of(url: str) -> str:
    parsed = urlsplit(url.strip())
    if parsed.scheme in ("http", "https") and parsed.netloc:
        return f"{parsed.scheme}://{parsed.netloc}"
    return ""


def _video_base_candidates(api_base: str) -> list[str]:
    """Return ordered API base candidates for async Video API v2 (auto-falling back /v1 -> /v2)."""
    cleaned = api_base.strip().rstrip("/")
    parsed = urlsplit(cleaned)
    path = parsed.path.rstrip("/")
    if path.endswith("/video_generation"):
        primary = cleaned.removesuffix("/video_generation")
    elif path.endswith(("/v2", "/v1")):
        primary = cleaned
    else:
        primary = f"{cleaned}/v2"
    bases = [primary]
    if urlsplit(primary).path.rstrip("/").endswith("/v1"):
        v2_fallback = f"{primary[:-3]}/v2"
        if v2_fallback not in bases:
            bases.append(v2_fallback)
    return bases


def _video_endpoint_urls(api_base: str) -> tuple[str, str, str]:
    """Return (submit_url, poll_url_template, cancel_url_template) for an async Video API v2 gateway."""
    base = _video_base_candidates(api_base)[0]
    return (
        f"{base}/video_generation",
        f"{base}/query/video_generation/{{job_id}}",
        f"{base}/video_generation/{{job_id}}",
    )


def _normalize_video_status(raw_status: Any) -> str:
    low = str(raw_status or "").strip().lower()
    if low in ("succeeded", "success", "completed", "complete", "done", "finished"):
        return "succeeded"
    if low in ("cancelled", "canceled"):
        return "canceled"
    if low in ("failed", "failure", "error", "rejected", "expired", "timeout", "timed_out"):
        return "failed"
    if low in ("running", "processing", "in_progress", "in-progress", "generating", "rendering", "preparing"):
        return "running"
    return "queued"


def _valid_http_url(val: Any) -> str | None:
    if not isinstance(val, str):
        return None
    s = val.strip()
    if not s:
        return None
    parsed = urlsplit(s)
    if parsed.scheme in ("http", "https") and parsed.hostname and not parsed.username and not parsed.password:
        return s
    return None


def _resolve_http_url(val: Any, origin: str = "") -> str | None:
    direct = _valid_http_url(val)
    if direct:
        return direct
    if isinstance(val, str):
        s = val.strip()
        if origin and s.startswith("/") and not s.startswith("//"):
            return _valid_http_url(urljoin(origin.rstrip("/") + "/", s.lstrip("/")))
    return None


def _extract_video_result_fields(payload: Any, *, origin: str = "") -> dict[str, Any]:
    """Normalize heterogeneous async video gateway payloads into a stable dict."""

    def _as_dict(val: Any) -> dict[str, Any]:
        return val if isinstance(val, dict) else {}

    root = _as_dict(payload)
    task_obj = _as_dict(root.get("task"))
    data_obj = _as_dict(root.get("data"))
    data_task = _as_dict(data_obj.get("task"))
    output_obj = _as_dict(root.get("output"))
    result_obj = _as_dict(root.get("result"))
    content_obj = _as_dict(root.get("content"))
    root_video = _as_dict(root.get("video"))
    task_content = _as_dict(task_obj.get("content"))
    task_output = _as_dict(task_obj.get("output"))
    task_result = _as_dict(task_obj.get("result"))
    task_video = _as_dict(task_obj.get("video"))
    task_output_video = _as_dict(task_output.get("video"))
    task_result_video = _as_dict(task_result.get("video"))
    data_content = _as_dict(data_obj.get("content"))
    data_output = _as_dict(data_obj.get("output"))
    data_result = _as_dict(data_obj.get("result"))
    data_video = _as_dict(data_obj.get("video"))
    data_output_video = _as_dict(data_output.get("video"))
    data_task_content = _as_dict(data_task.get("content"))
    data_task_output = _as_dict(data_task.get("output"))
    output_video = _as_dict(output_obj.get("video"))
    result_video = _as_dict(result_obj.get("video"))

    def _first_str(*values: Any) -> str | None:
        for v in values:
            if isinstance(v, (str, int)) and not isinstance(v, bool) and str(v).strip():
                return str(v).strip()
        return None

    id_containers = (root, task_obj, data_obj, data_task, result_obj)
    remote_job_id = _first_str(*(c.get(k) for c in id_containers for k in ("task_id", "job_id", "id")))

    raw_status = _first_str(*(c.get(k) for c in id_containers for k in ("status", "state")))
    status = _normalize_video_status(raw_status)

    raw_progress: Any = None
    for candidate in (
        root.get("progress"),
        task_obj.get("progress"),
        data_obj.get("progress"),
        data_task.get("progress"),
        result_obj.get("progress"),
        output_obj.get("progress"),
        task_output.get("progress"),
    ):
        if isinstance(candidate, (int, float)) and not isinstance(candidate, bool):
            raw_progress = float(candidate)
            break
    if raw_progress is not None:
        progress = max(0.0, min(1.0, raw_progress / 100.0 if raw_progress > 1.0 else raw_progress))
    elif status == "succeeded":
        progress = 1.0
    elif status == "running":
        progress = 0.5
    else:
        progress = 0.0

    video_containers = (
        root,
        task_obj,
        content_obj,
        task_content,
        output_obj,
        task_output,
        result_obj,
        task_result,
        root_video,
        task_video,
        output_video,
        task_output_video,
        result_video,
        task_result_video,
        data_obj,
        data_task,
        data_content,
        data_output,
        data_result,
        data_video,
        data_output_video,
        data_task_content,
        data_task_output,
    )
    video_keys = ("video_url", "file_url", "download_url", "content_url", "url")
    video_candidates: list[Any] = [c.get(k) for c in video_containers for k in video_keys]

    list_containers = (root, task_obj, data_obj, data_task, output_obj, task_output, result_obj, task_result)
    for container in list_containers:
        for list_key in ("videos", "files", "outputs"):
            arr = container.get(list_key)
            if isinstance(arr, list):
                for item in arr:
                    if isinstance(item, dict):
                        nested_video_url = item.get("video_url")
                        if isinstance(nested_video_url, dict):
                            video_candidates.append(nested_video_url.get("url"))
                        else:
                            video_candidates.append(nested_video_url)
                        video_candidates.extend(
                            (
                                item.get("file_url"),
                                item.get("download_url"),
                                item.get("content_url"),
                                item.get("url"),
                            )
                        )
                    elif isinstance(item, str):
                        video_candidates.append(item)

    video_content_types = {"video", "video_url", "file", "output_video"}
    for container in (root, task_obj, data_obj, data_task):
        content_arr = container.get("content")
        if isinstance(content_arr, list):
            for item in content_arr:
                if not isinstance(item, dict):
                    continue
                item_type = str(item.get("type") or "").strip().lower()
                has_explicit_video_key = any(k in item for k in ("video_url", "file_url", "download_url"))
                if item_type in video_content_types or has_explicit_video_key:
                    nested_video_url = item.get("video_url")
                    if isinstance(nested_video_url, dict):
                        video_candidates.append(nested_video_url.get("url"))
                    else:
                        video_candidates.append(nested_video_url)
                    video_candidates.extend(
                        (
                            item.get("file_url"),
                            item.get("download_url"),
                            item.get("content_url"),
                            item.get("url") if item_type in video_content_types else None,
                        )
                    )

    video_url: str | None = None
    for cand in video_candidates:
        valid = _resolve_http_url(cand, origin=origin)
        if valid:
            video_url = valid
            break

    thumb_containers = (
        root,
        task_obj,
        content_obj,
        task_content,
        output_obj,
        task_output,
        result_obj,
        task_result,
        data_obj,
        data_task,
        data_content,
        data_output,
    )
    thumb_keys = ("cover_url", "thumbnail_url", "poster_url", "image_url", "last_frame_url")
    thumb_url: str | None = None
    for container in thumb_containers:
        for tkey in thumb_keys:
            valid = _resolve_http_url(container.get(tkey), origin=origin)
            if valid:
                thumb_url = valid
                break
        if thumb_url:
            break

    error_text: str | None = None
    for container in id_containers:
        for err_key in ("error", "fail_reason", "failure_reason"):
            err_cand = container.get(err_key)
            if isinstance(err_cand, dict):
                msg = err_cand.get("message") or err_cand.get("detail") or err_cand.get("code")
                if msg:
                    error_text = str(msg).strip()
                    break
            elif isinstance(err_cand, str) and err_cand.strip():
                error_text = err_cand.strip()
                break
        if error_text:
            break
    if not error_text:
        base_resp = _as_dict(root.get("base_resp"))
        bcode = base_resp.get("status_code")
        if isinstance(bcode, int) and not isinstance(bcode, bool) and bcode != 0:
            bmsg = _first_str(base_resp.get("status_msg"), base_resp.get("message"))
            error_text = bmsg or f"Provider error (status_code={bcode})"
            if not raw_status and not video_url:
                status = "failed"
    if status == "failed" and not error_text:
        msg = _first_str(*(c.get("message") for c in (root, task_obj, data_obj, data_task)))
        if msg:
            error_text = msg

    if video_url and not raw_status:
        status = "succeeded"
        progress = 1.0

    return {
        "remoteJobId": remote_job_id,
        "status": status,
        "remoteStatus": raw_status or status,
        "progress": progress,
        "videoUrl": video_url,
        "thumbUrl": thumb_url,
        "error": error_text,
    }


class ProviderClient:
    def __init__(self) -> None:
        self._session: aiohttp.ClientSession | None = None
        self._image_limit: asyncio.Semaphore | None = None
        self._image_limit_cap = 0
        self._text_limit: asyncio.Semaphore | None = None
        self._text_limit_cap = 0

    def status(self) -> dict[str, Any]:
        return public_status()

    def _get_image_limit(self, cap: int) -> asyncio.Semaphore:
        target = max(1, min(12, int(cap)))
        if self._image_limit is None or self._image_limit_cap != target:
            self._image_limit = asyncio.Semaphore(target)
            self._image_limit_cap = target
        return self._image_limit

    def _get_text_limit(self, cap: int) -> asyncio.Semaphore:
        target = max(4, min(16, int(cap)))
        if self._text_limit is None or self._text_limit_cap != target:
            self._text_limit = asyncio.Semaphore(target)
            self._text_limit_cap = target
        return self._text_limit

    async def start(self) -> None:
        if self._session is None:
            timeout = aiohttp.ClientTimeout(total=REQUEST_TIMEOUT_SECONDS, sock_connect=30)
            connector = aiohttp.TCPConnector(limit=32, limit_per_host=16, ttl_dns_cache=300)
            self._session = aiohttp.ClientSession(timeout=timeout, connector=connector)

    async def stop(self) -> None:
        if self._session is not None:
            await self._session.close()
            self._session = None
            self._image_limit = None
            self._image_limit_cap = 0
            self._text_limit = None
            self._text_limit_cap = 0

    def _require_config(self, kind: Literal["image", "llm", "video"] = "image") -> ProviderConfig:
        cfg = load_provider_config()
        if kind == "video":
            if not cfg.video_api_key or not cfg.video_api_base:
                raise ProviderError(
                    "Video API is not configured. Open API settings → Video tab or set STUDIO_VIDEO_API_BASE and STUDIO_VIDEO_API_KEY/XAH_API_KEY."
                )
            return cfg
        key = cfg.llm_api_key if kind == "llm" else cfg.api_key
        if not key:
            label = "LLM" if kind == "llm" else "Image"
            raise ProviderError(f"No {label} API key is configured. Open API settings or set STUDIO_API_KEY in .env.")
        return cfg

    def _map_exception(self, error: Exception, secret: str) -> ProviderError:
        name = type(error).__name__
        detail = _sanitize_error_message(str(error), secret)
        if _is_content_policy_error(error, secret):
            return ProviderError("Blocked by the provider's content safety policy — revise the prompt and retry.")
        if name == "AuthenticationError":
            return ProviderError(f"API key rejected by provider: {detail}", allow_fallback=False)
        if name == "PermissionDeniedError":
            return ProviderError(f"Access denied for this model or key: {detail}")
        if name == "RateLimitError":
            return ProviderError(f"Provider rate limit or quota exceeded: {detail}")
        if name == "NotFoundError":
            return ProviderError(f"Model or endpoint not found: {detail}")
        if name == "Timeout":
            return ProviderError("The provider request timed out. Please try again.")
        if name == "APIConnectionError":
            return ProviderError(f"Couldn't reach the provider API: {detail}")
        if name == "BadRequestError":
            return ProviderError(f"Provider rejected the request: {detail}")
        return ProviderError(f"Provider error: {detail}")

    async def _download_result(self, url: str) -> bytes:
        await self.start()
        if self._session is None:
            raise ProviderError("HTTP client session not initialized.")
        current_url = url
        try:
            for redirect_count in range(MAX_DOWNLOAD_REDIRECTS + 1):
                parsed = urlsplit(current_url)
                if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
                    raise ProviderError("Provider returned an unsafe image URL.")
                async with self._session.get(current_url, allow_redirects=False) as response:
                    if response.status in (301, 302, 303, 307, 308):
                        location = response.headers.get("Location")
                        if not location or redirect_count >= MAX_DOWNLOAD_REDIRECTS:
                            raise ProviderError(f"Couldn't download generated image (too many redirects, HTTP {response.status}).")
                        current_url = urljoin(current_url, location)
                        continue
                    if not 200 <= response.status < 300:
                        raise ProviderError(f"Couldn't download generated image (HTTP {response.status}).")
                    chunks: list[bytes] = []
                    total = 0
                    async for chunk in response.content.iter_chunked(1024 * 1024):
                        total += len(chunk)
                        if total > MAX_OUTPUT_BYTES:
                            raise ProviderError("Provider returned an image that exceeds the 40 MB limit.")
                        chunks.append(chunk)
                    return b"".join(chunks)
            raise ProviderError("Couldn't download generated image (too many redirects).")
        except ProviderError:
            raise
        except (TimeoutError, aiohttp.ClientError) as error:
            raise ProviderError("Couldn't download the generated image from the provider.") from error

    async def _extract_images(self, response: Any) -> list[bytes]:
        items = _extract_attr_or_key(response, "data")
        if not isinstance(items, list) or not items:
            raise ProviderError("Provider finished without returning any images.")

        async def _resolve(item: Any) -> bytes | None:
            b64_data = _extract_attr_or_key(item, "b64_json")
            if isinstance(b64_data, str) and b64_data:
                try:
                    return base64.b64decode(b64_data, validate=True)
                except (ValueError, TypeError) as error:
                    raise ProviderError("Provider returned invalid base64 image data.") from error
            url = _extract_attr_or_key(item, "url")
            if isinstance(url, str) and url:
                return await self._download_result(url)
            return None

        resolved = await asyncio.gather(*(_resolve(item) for item in items))
        results = [img for img in resolved if img is not None]
        if not results:
            raise ProviderError("Provider finished without returning image bytes or a URL.")
        return results

    @staticmethod
    def _first_size(image_paths: list[Path], aspect: str) -> tuple[int, int] | None:
        if not image_paths or aspect != "auto":
            return None
        with Image.open(image_paths[0]) as image:
            return ImageOps.exif_transpose(image).size

    async def _audit_prompt_for_safety(self, cfg: ProviderConfig, prompt: str, reason: str) -> str | None:
        if not cfg.text_model:
            return None
        original = prompt.strip()
        if not original:
            return None
        audit_input = f"Provider rejection reason: {reason}\n\nOriginal prompt:\n{original}"
        try:
            revised_raw = await self.enhance(audit_input, [], SAFETY_AUDIT_INSTRUCTIONS, max_tokens=2048)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            log.warning("Safety prompt audit failed (%s); keeping original prompt", _sanitize_error_message(str(error), cfg.api_key))
            return None
        revised = _strip_code_fences(revised_raw)
        if not revised or revised == original:
            return None
        return revised

    async def _generate_with_model(
        self,
        cfg: ProviderConfig,
        *,
        primary_model: str,
        edit_model: str,
        text: str,
        image_paths: list[Path],
        aspect: str,
        mapped_size: str,
        mapped_quality: str,
        n: int,
        transparent: bool,
        prompt_grounded: bool,
        labels: list[str],
        legend: str,
        image_limit: asyncio.Semaphore,
        litellm: Any,
        max_upstream_retries: int = MAX_UPSTREAM_RETRIES,
        allow_safety_rewrite: bool = True,
    ) -> list[bytes]:
        fallback_to_generate = False
        current_size = mapped_size
        std_size = _standard_openai_size(aspect)
        current_text = text
        if image_paths:
            model = edit_model
            try:
                kwargs = build_litellm_kwargs(cfg, model)
                if len(image_paths) > 1 and not cfg.multi_image_edit:
                    sheet_bytes, _ = await asyncio.to_thread(_compose_reference_sheet, list(zip(labels, image_paths, strict=True)))
                    sheet_note = (
                        f"The single reference sheet combines {', '.join(labels)} in a labeled grid (left-to-right, top-to-bottom)."
                    )
                    edit_prefix = f"{legend}\n{sheet_note}" if legend else sheet_note
                    edit_streams: list[tuple[bytes, str]] = [(sheet_bytes, "reference-sheet.png")]
                else:
                    edit_prefix = legend
                    normalized = await asyncio.gather(
                        *(asyncio.to_thread(_normalized_image, path, not transparent) for path in image_paths)
                    )
                    edit_streams = [
                        (data, f"reference-{i + 1}.{'png' if mime == 'image/png' else 'jpg'}") for i, (data, mime) in enumerate(normalized)
                    ]

                def _compose_edit_prompt(body: str) -> str:
                    return f"{edit_prefix}\n\n{body}" if edit_prefix else body

                transient_attempt = 0
                upstream_attempt = 0
                safety_rewrites = 0
                minimal_params = False
                drop_background = False
                tried_std_size = current_size == std_size
                while True:
                    streams = [_named_bytes_io(data, name) for data, name in edit_streams]
                    edit_images: Any = streams[0] if len(streams) == 1 else streams
                    edit_call_kwargs: dict[str, Any] = {
                        "image": edit_images,
                        "prompt": _compose_edit_prompt(current_text),
                        "n": n,
                        "size": current_size,
                        **kwargs,
                    }
                    if not minimal_params:
                        edit_call_kwargs["quality"] = mapped_quality
                        edit_call_kwargs["output_format"] = "png"
                        if transparent:
                            edit_call_kwargs["background"] = "transparent"
                    elif transparent and not drop_background:
                        edit_call_kwargs["background"] = "transparent"
                    try:
                        async with image_limit:
                            response = await litellm.aimage_edit(**edit_call_kwargs)
                        return await self._extract_images(response)
                    except asyncio.CancelledError:
                        raise
                    except Exception as edit_error:
                        sanitized_edit = _sanitize_error_message(str(edit_error), cfg.api_key)
                        sanitized_edit_low = sanitized_edit.lower()
                        if "images/edits" in sanitized_edit_low and not _is_transient_exception(edit_error):
                            log.info("Edit route unsupported for %s; falling back to /images/generations", model)
                            fallback_to_generate = True
                            break
                        if (
                            allow_safety_rewrite
                            and safety_rewrites < MAX_SAFETY_REWRITES
                            and cfg.text_model
                            and _is_content_policy_error(edit_error, cfg.api_key)
                        ):
                            revised = await self._audit_prompt_for_safety(cfg, current_text, sanitized_edit)
                            if revised:
                                log.warning(
                                    "Content safety block on %s (%s); audited prompt and retrying",
                                    model,
                                    sanitized_edit,
                                )
                                current_text = revised
                                safety_rewrites += 1
                                continue
                        if not tried_std_size and current_size != std_size and _is_size_rejection(edit_error, cfg.api_key):
                            log.info("Provider rejected size %s for %s; retrying with %s", current_size, model, std_size)
                            current_size = std_size
                            tried_std_size = True
                            continue
                        if transient_attempt < MAX_TRANSIENT_RETRIES and _is_transient_exception(edit_error):
                            delay = TRANSIENT_RETRY_DELAYS[transient_attempt]
                            transient_attempt += 1
                            log.warning(
                                "Transient image edit error on %s (%s); retry %d/%d in %.1fs",
                                model,
                                sanitized_edit,
                                transient_attempt,
                                MAX_TRANSIENT_RETRIES,
                                delay,
                            )
                            await asyncio.sleep(delay)
                            continue
                        if upstream_attempt < max_upstream_retries and _is_upstream_rejected_error(edit_error, cfg.api_key):
                            delay = UPSTREAM_RETRY_DELAYS[upstream_attempt]
                            if upstream_attempt == 0:
                                current_size = std_size
                                tried_std_size = True
                                minimal_params = True
                                if max_upstream_retries == 1:
                                    drop_background = True
                            else:
                                drop_background = True
                                if allow_safety_rewrite and safety_rewrites < MAX_SAFETY_REWRITES and cfg.text_model:
                                    revised = await self._audit_prompt_for_safety(cfg, current_text, sanitized_edit)
                                    if revised:
                                        current_text = revised
                                        safety_rewrites += 1
                            upstream_attempt += 1
                            log.warning(
                                "Upstream rejected image edit on %s (%s); retry %d/%d in %.1fs (minimal=%s, drop_bg=%s, safety_rewrites=%d)",
                                model,
                                sanitized_edit,
                                upstream_attempt,
                                max_upstream_retries,
                                delay,
                                minimal_params,
                                drop_background,
                                safety_rewrites,
                            )
                            await asyncio.sleep(delay)
                            continue
                        raise
            except ProviderError:
                raise
            except Exception as error:
                raise self._map_exception(error, cfg.api_key) from error

        if not image_paths or fallback_to_generate:
            if image_paths and not prompt_grounded and cfg.text_model:
                ground_input = f"{legend}\n\n{current_text}" if legend else current_text
                current_text = await self.enhance(ground_input, image_paths, VISION_GROUNDING_INSTRUCTIONS)
            try:
                kwargs = build_litellm_kwargs(cfg, primary_model)
                transient_attempt = 0
                upstream_attempt = 0
                safety_rewrites = 0
                minimal_params = False
                drop_background = False
                tried_std_size = current_size == std_size
                while True:
                    gen_call_kwargs: dict[str, Any] = {
                        "prompt": current_text,
                        "n": n,
                        "size": current_size,
                        **kwargs,
                    }
                    if not minimal_params:
                        gen_call_kwargs["quality"] = mapped_quality
                        gen_call_kwargs["output_format"] = "png"
                        if transparent:
                            gen_call_kwargs["background"] = "transparent"
                    elif transparent and not drop_background:
                        gen_call_kwargs["background"] = "transparent"
                    try:
                        async with image_limit:
                            response = await litellm.aimage_generation(**gen_call_kwargs)
                        return await self._extract_images(response)
                    except asyncio.CancelledError:
                        raise
                    except Exception as gen_error:
                        sanitized_gen = _sanitize_error_message(str(gen_error), cfg.api_key)
                        if (
                            allow_safety_rewrite
                            and safety_rewrites < MAX_SAFETY_REWRITES
                            and cfg.text_model
                            and _is_content_policy_error(gen_error, cfg.api_key)
                        ):
                            revised = await self._audit_prompt_for_safety(cfg, current_text, sanitized_gen)
                            if revised:
                                log.warning(
                                    "Content safety block on %s (%s); audited prompt and retrying",
                                    primary_model,
                                    sanitized_gen,
                                )
                                current_text = revised
                                safety_rewrites += 1
                                continue
                        if not tried_std_size and current_size != std_size and _is_size_rejection(gen_error, cfg.api_key):
                            log.info("Provider rejected size %s for %s; retrying with %s", current_size, primary_model, std_size)
                            current_size = std_size
                            tried_std_size = True
                            continue
                        if transient_attempt < MAX_TRANSIENT_RETRIES and _is_transient_exception(gen_error):
                            delay = TRANSIENT_RETRY_DELAYS[transient_attempt]
                            transient_attempt += 1
                            log.warning(
                                "Transient image generation error on %s (%s); retry %d/%d in %.1fs",
                                primary_model,
                                sanitized_gen,
                                transient_attempt,
                                MAX_TRANSIENT_RETRIES,
                                delay,
                            )
                            await asyncio.sleep(delay)
                            continue
                        if upstream_attempt < max_upstream_retries and _is_upstream_rejected_error(gen_error, cfg.api_key):
                            delay = UPSTREAM_RETRY_DELAYS[upstream_attempt]
                            if upstream_attempt == 0:
                                current_size = std_size
                                tried_std_size = True
                                minimal_params = True
                                if max_upstream_retries == 1:
                                    drop_background = True
                            else:
                                drop_background = True
                                if allow_safety_rewrite and safety_rewrites < MAX_SAFETY_REWRITES and cfg.text_model:
                                    revised = await self._audit_prompt_for_safety(cfg, current_text, sanitized_gen)
                                    if revised:
                                        current_text = revised
                                        safety_rewrites += 1
                            upstream_attempt += 1
                            log.warning(
                                "Upstream rejected image generation on %s (%s); retry %d/%d in %.1fs (minimal=%s, drop_bg=%s, safety_rewrites=%d)",
                                primary_model,
                                sanitized_gen,
                                upstream_attempt,
                                max_upstream_retries,
                                delay,
                                minimal_params,
                                drop_background,
                                safety_rewrites,
                            )
                            await asyncio.sleep(delay)
                            continue
                        raise
            except ProviderError:
                raise
            except Exception as error:
                raise self._map_exception(error, cfg.api_key) from error

        raise ProviderError("Couldn't generate image.")

    async def generate(
        self,
        *,
        prompt: str,
        image_paths: list[Path],
        aspect: str,
        size: str,
        quality: str,
        count: int,
        transparent: bool,
        avoid: str = "",
        prompt_grounded: bool = False,
        image_labels: list[str] | None = None,
    ) -> list[bytes]:
        cfg = self._require_config()
        if len(image_paths) > IMAGE_LIMIT:
            raise ProviderError(f"Use at most {IMAGE_LIMIT} input images.")
        await self.start()
        image_limit = self._get_image_limit(cfg.max_concurrency)
        litellm = _import_litellm()

        text = format_prompt(prompt, avoid)
        first_size = await asyncio.to_thread(self._first_size, image_paths, aspect) if image_paths else None
        mapped_size = image_size(aspect, size, first_size)
        mapped_quality = quality_level(quality)
        n = max(1, min(4, int(count)))

        labels = (
            [str(lbl).strip() or f"REFERENCE {i + 1}" for i, lbl in enumerate(image_labels)]
            if image_labels and len(image_labels) == len(image_paths)
            else [f"REFERENCE {i + 1}" for i in range(len(image_paths))]
        )
        legend = ""
        if labels:
            current_labels = [lbl for lbl in labels if lbl.upper().startswith("CURRENT IMAGE")]
            if current_labels:
                extra_labels = [lbl for lbl in labels if lbl not in current_labels]
                extra_note = f" Additional references: {', '.join(extra_labels)}." if extra_labels else ""
                legend = (
                    "Editing CURRENT IMAGE. Preserve composition, subjects, style, and untouched details "
                    f"from CURRENT IMAGE faithfully; apply ONLY the user's requested changes.{extra_note}"
                )
            else:
                kol_labels = [lbl for lbl in labels if lbl.upper().startswith("KOL")]
                prod_labels = [lbl for lbl in labels if lbl.upper().startswith("PRODUCT")]
                parts: list[str] = []
                if kol_labels:
                    parts.append(f"{', '.join(kol_labels)} (strict face, hair & identity lock)")
                if prod_labels:
                    parts.append(f"{', '.join(prod_labels)} (strict product packaging, logo & label lock)")
                other_labels = [lbl for lbl in labels if lbl not in kol_labels and lbl not in prod_labels]
                if other_labels:
                    parts.append(f"{', '.join(other_labels)} (visual reference)")
                legend = f"Attached reference images: {'; '.join(parts)}. Preserve KOL identity and exact product details faithfully."

        primary_model = cfg.image_model
        edit_model = cfg.image_edit_model or cfg.image_model
        attempted_model = edit_model if image_paths else primary_model
        fallback_model = cfg.image_fallback_model.strip()
        has_fallback = bool(fallback_model and fallback_model != attempted_model and (image_paths or fallback_model != primary_model))
        try:
            return await self._generate_with_model(
                cfg,
                primary_model=primary_model,
                edit_model=edit_model,
                text=text,
                image_paths=image_paths,
                aspect=aspect,
                mapped_size=mapped_size,
                mapped_quality=mapped_quality,
                n=n,
                transparent=transparent,
                prompt_grounded=prompt_grounded,
                labels=labels,
                legend=legend,
                image_limit=image_limit,
                litellm=litellm,
                max_upstream_retries=1 if has_fallback else MAX_UPSTREAM_RETRIES,
                allow_safety_rewrite=not has_fallback,
            )
        except ProviderError as primary_err:
            if primary_err.allow_fallback and has_fallback:
                log.warning("Primary image model %s failed (%s); falling back to %s", attempted_model, primary_err, fallback_model)
                try:
                    return await self._generate_with_model(
                        cfg,
                        primary_model=fallback_model,
                        edit_model=fallback_model,
                        text=text,
                        image_paths=image_paths,
                        aspect=aspect,
                        mapped_size=mapped_size,
                        mapped_quality=mapped_quality,
                        n=n,
                        transparent=transparent,
                        prompt_grounded=prompt_grounded,
                        labels=labels,
                        legend=legend,
                        image_limit=image_limit,
                        litellm=litellm,
                        max_upstream_retries=MAX_UPSTREAM_RETRIES,
                        allow_safety_rewrite=True,
                    )
                except ProviderError as fallback_err:
                    raise ProviderError(
                        f"{primary_err} (fallback {fallback_model} also failed: {fallback_err})",
                        allow_fallback=False,
                    ) from fallback_err
            raise

    async def _enhance_anthropic_messages(
        self,
        cfg: ProviderConfig,
        prompt: str,
        image_paths: list[Path],
        instructions: str,
        *,
        max_tokens: int = 4096,
    ) -> str:
        await self.start()
        if self._session is None:
            raise ProviderError("HTTP client session not initialized.")
        session = self._session
        limit = self._get_text_limit(cfg.max_concurrency)
        token_budget = max(512, min(12000, int(max_tokens)))
        t0 = time.monotonic()
        llm_base = cfg.llm_api_base or cfg.api_base
        llm_key = cfg.llm_api_key or cfg.api_key
        url = _anthropic_messages_url(llm_base)
        headers = {
            "x-api-key": llm_key,
            "Authorization": f"Bearer {llm_key}",
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        content: list[dict[str, Any]] = []
        if image_paths:
            normalized = await asyncio.gather(
                *(asyncio.to_thread(_normalized_image, path, True, max_edge=MAX_VISION_EDGE) for path in image_paths)
            )
            for raw, mime in normalized:
                content.append(
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": mime,
                            "data": base64.b64encode(raw).decode("ascii"),
                        },
                    }
                )
        content.append({"type": "text", "text": prompt.strip()})

        post_timeout = aiohttp.ClientTimeout(total=REQUEST_TIMEOUT_SECONDS, sock_connect=30, sock_read=90)

        async def _post(user_content: Any) -> tuple[int, str]:
            body: dict[str, Any] = {
                "model": cfg.text_model,
                "max_tokens": token_budget,
                "stream": True,
                "messages": [{"role": "user", "content": user_content}],
            }
            if instructions.strip():
                body["system"] = instructions.strip()
            async with limit:
                async with session.post(url, headers=headers, json=body, timeout=post_timeout) as response:
                    parts: list[bytes] = []
                    async for chunk in response.content.iter_chunked(16384):
                        parts.append(chunk)
                    return response.status, b"".join(parts).decode("utf-8", errors="replace")

        async def _post_with_retry(user_content: Any) -> tuple[int, str]:
            attempt = 0
            while True:
                try:
                    status_code, raw_text = await _post(user_content)
                except asyncio.CancelledError:
                    raise
                except (TimeoutError, aiohttp.ClientError) as error:
                    if attempt < MAX_TRANSIENT_RETRIES:
                        delay = TRANSIENT_RETRY_DELAYS[attempt]
                        attempt += 1
                        log.warning("Transient /v1/messages error (%s); retry %d/%d in %.1fs", error, attempt, MAX_TRANSIENT_RETRIES, delay)
                        await asyncio.sleep(delay)
                        continue
                    raise
                if _is_transient_status(status_code) and attempt < MAX_TRANSIENT_RETRIES:
                    delay = TRANSIENT_RETRY_DELAYS[attempt]
                    attempt += 1
                    log.warning("Transient /v1/messages HTTP %d; retry %d/%d in %.1fs", status_code, attempt, MAX_TRANSIENT_RETRIES, delay)
                    await asyncio.sleep(delay)
                    continue
                return status_code, raw_text

        try:
            status_code, raw_text = await _post_with_retry(content)
            if status_code == 400 and image_paths and _looks_like_image_error(raw_text):
                log.info("Model %s rejected image input on /v1/messages; retrying text-only", cfg.text_model)
                status_code, raw_text = await _post_with_retry(prompt.strip())
        except (TimeoutError, aiohttp.ClientError) as error:
            raise ProviderError(f"Couldn't reach provider /messages endpoint: {_sanitize_error_message(str(error), llm_key)}") from error

        if not 200 <= status_code < 300:
            detail = _sanitize_error_message(raw_text, llm_key)
            raise ProviderError(f"Provider /messages failed (HTTP {status_code}): {detail}")

        answer = _parse_anthropic_sse(raw_text, llm_key)
        if not answer:
            raise ProviderError("Provider finished without returning an improved prompt.")
        log.info(
            "/v1/messages model=%s completed in %.1fs (%d chars, max_tokens=%d)",
            cfg.text_model,
            time.monotonic() - t0,
            len(answer),
            token_budget,
        )
        return answer

    async def enhance(self, prompt: str, image_paths: list[Path], instructions: str, *, max_tokens: int = 4096) -> str:
        cfg = self._require_config("llm")
        llm_base = cfg.llm_api_base or cfg.api_base
        llm_key = cfg.llm_api_key or cfg.api_key
        if len(image_paths) > IMAGE_LIMIT:
            raise ProviderError(f"Use at most {IMAGE_LIMIT} input images.")
        await self.start()
        text_limit = self._get_text_limit(cfg.max_concurrency)
        token_budget = max(512, min(12000, int(max_tokens)))

        if llm_base and cfg.text_model.lower().startswith("claude"):
            try:
                return await self._enhance_anthropic_messages(cfg, prompt, image_paths, instructions, max_tokens=token_budget)
            except ProviderError as error:
                if "HTTP 404" not in str(error) and "HTTP 405" not in str(error):
                    raise
                log.info("Anthropic /messages route unavailable on %s; trying /chat/completions", llm_base)

        litellm = _import_litellm()
        image_urls = await asyncio.gather(*(asyncio.to_thread(_data_url, path, True) for path in image_paths))
        content: list[dict[str, Any]] = [{"type": "text", "text": prompt.strip()}]
        content.extend({"type": "image_url", "image_url": {"url": url}} for url in image_urls)
        kwargs = build_litellm_kwargs(cfg, cfg.text_model, kind="llm")

        async def _acompletion_with_retry(messages: list[dict[str, Any]]) -> Any:
            attempt = 0
            while True:
                try:
                    async with text_limit:
                        return await litellm.acompletion(
                            messages=messages,
                            max_tokens=token_budget,
                            stream=False,
                            **kwargs,
                        )
                except asyncio.CancelledError:
                    raise
                except Exception as err:
                    if attempt < MAX_TRANSIENT_RETRIES and _is_transient_exception(err):
                        delay = TRANSIENT_RETRY_DELAYS[attempt]
                        attempt += 1
                        log.warning(
                            "Transient /chat/completions error (%s); retry %d/%d in %.1fs",
                            _sanitize_error_message(str(err), llm_key),
                            attempt,
                            MAX_TRANSIENT_RETRIES,
                            delay,
                        )
                        await asyncio.sleep(delay)
                        continue
                    raise

        try:
            response = await _acompletion_with_retry(
                [
                    {"role": "system", "content": instructions},
                    {"role": "user", "content": content},
                ]
            )
        except ProviderError:
            raise
        except Exception as error:
            sanitized = _sanitize_error_message(str(error), llm_key)
            if llm_base and _looks_like_chat_route_blocked(sanitized):
                log.info("Chat completions unavailable/blocked for %s; falling back to /v1/messages", cfg.text_model)
                return await self._enhance_anthropic_messages(cfg, prompt, image_paths, instructions)
            if image_paths and _looks_like_image_error(sanitized):
                log.info("Model %s rejected image input on /chat/completions; retrying text-only", cfg.text_model)
                try:
                    response = await _acompletion_with_retry(
                        [
                            {"role": "system", "content": instructions},
                            {"role": "user", "content": prompt.strip()},
                        ]
                    )
                except Exception as retry_error:
                    raise self._map_exception(retry_error, llm_key) from retry_error
            else:
                raise self._map_exception(error, llm_key) from error

        choices = _extract_attr_or_key(response, "choices")
        message = _extract_attr_or_key(choices[0], "message") if isinstance(choices, list) and choices else None
        answer = _extract_attr_or_key(message, "content") if message is not None else None
        if isinstance(answer, list):
            answer = "".join(part.get("text", "") for part in answer if isinstance(part, dict) and isinstance(part.get("text"), str))
        if not isinstance(answer, str) or not answer.strip():
            raise ProviderError("Provider finished without returning an improved prompt.")
        return answer.strip()

    async def list_models(self, override: dict[str, Any] | None = None) -> dict[str, Any]:
        base_cfg = load_provider_config()
        override = override or {}
        kind = str(override.get("kind") or "image").strip().lower()
        if kind == "llm":
            default_mode: ProviderMode = base_cfg.llm_mode
            default_base = base_cfg.llm_api_base
            default_key = base_cfg.llm_api_key
        elif kind == "video":
            default_mode = base_cfg.video_mode
            default_base = base_cfg.video_api_base
            default_key = base_cfg.video_api_key
        else:
            default_mode = base_cfg.provider_mode
            default_base = base_cfg.api_base
            default_key = base_cfg.api_key

        raw_mode = override.get("providerMode")
        mode: ProviderMode = default_mode
        if raw_mode is not None:
            candidate_mode = str(raw_mode).strip().lower()
            if candidate_mode not in VALID_MODES:
                raise ProviderError(f"Unsupported provider mode: {candidate_mode}")
            mode = candidate_mode  # type: ignore[assignment]

        if "apiBase" in override and override["apiBase"] is not None:
            api_base = _validate_api_base(str(override["apiBase"]))
        else:
            api_base = default_base

        override_key = str(override.get("apiKey") or "").strip() if override.get("apiKey") is not None else ""
        copy_from = str(override.get("copyKeyFrom") or "").strip().lower()
        copied_key = _resolve_copy_key(copy_from, {}, base_cfg) if copy_from in ("llm", "image", "video") else ""
        api_key = override_key or copied_key or default_key
        if not api_key:
            raise ProviderError("No API key is configured. Enter an API key or set STUDIO_API_KEY in .env.")

        is_gemini_native = False
        candidates: list[tuple[str, dict[str, str]]] = []
        if api_base:
            if mode == "azure":
                candidates.append((f"{api_base}/openai/models?api-version=2024-06-01", {"api-key": api_key}))
                candidates.append((f"{api_base}/models", {"Authorization": f"Bearer {api_key}", "api-key": api_key}))
            elif mode == "gemini":
                candidates.append((f"{api_base}/models", {"x-goog-api-key": api_key}))
                candidates.append((f"{api_base}/models", {"Authorization": f"Bearer {api_key}"}))
            else:
                parsed_base = urlsplit(api_base)
                base_path = parsed_base.path.rstrip("/")
                candidates.append((f"{api_base}/models", {"Authorization": f"Bearer {api_key}"}))
                if base_path.endswith("/v2"):
                    origin = f"{parsed_base.scheme}://{parsed_base.netloc}"
                    candidates.append((f"{origin}/v1/models", {"Authorization": f"Bearer {api_key}"}))
                elif not base_path.endswith("/v1"):
                    candidates.append((f"{api_base}/v1/models", {"Authorization": f"Bearer {api_key}"}))
        elif mode == "openrouter":
            candidates.append(("https://openrouter.ai/api/v1/models", {"Authorization": f"Bearer {api_key}"}))
        elif mode == "gemini":
            candidates.append(("https://generativelanguage.googleapis.com/v1beta/models", {"x-goog-api-key": api_key}))
            is_gemini_native = True
        elif mode == "azure":
            raise ProviderError("Azure OpenAI requires an API Base URL.")
        else:
            candidates.append(("https://api.openai.com/v1/models", {"Authorization": f"Bearer {api_key}"}))

        await self.start()
        if self._session is None:
            raise ProviderError("HTTP client session not initialized.")

        payload: Any = None
        used_endpoint = ""
        last_error: ProviderError | None = None
        for idx, (url, headers) in enumerate(candidates):
            try:
                async with self._session.get(
                    url, headers=headers, allow_redirects=False, timeout=aiohttp.ClientTimeout(total=30, sock_connect=15)
                ) as response:
                    chunks: list[bytes] = []
                    total = 0
                    async for chunk in response.content.iter_chunked(256 * 1024):
                        total += len(chunk)
                        if total > MAX_MODELS_BYTES:
                            raise ProviderError("The provider's /models response is too large.")
                        chunks.append(chunk)
                    raw = b"".join(chunks).decode("utf-8", errors="replace")
                    status_code = response.status
            except ProviderError:
                raise
            except (TimeoutError, aiohttp.ClientError) as error:
                last_error = ProviderError(f"Couldn't fetch models from provider: {_sanitize_error_message(str(error), api_key)}")
                if idx + 1 < len(candidates):
                    continue
                raise last_error from error

            if status_code in (401, 403, 404, 405) and idx + 1 < len(candidates):
                last_error = ProviderError(f"Provider /models failed (HTTP {status_code}).")
                continue

            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError as error:
                if not 200 <= status_code < 300:
                    last_error = ProviderError(f"Provider /models failed (HTTP {status_code}).")
                    if idx + 1 < len(candidates):
                        continue
                    raise last_error from error
                raise ProviderError("Provider returned unreadable JSON from /models.") from error

            if not 200 <= status_code < 300:
                detail = _sanitize_error_message(
                    str(
                        (parsed.get("error") or {}).get("message")
                        if isinstance(parsed, dict) and isinstance(parsed.get("error"), dict)
                        else parsed
                    ),
                    api_key,
                )
                raise ProviderError(f"Provider /models failed (HTTP {status_code}): {detail}")

            payload = parsed
            split_url = urlsplit(url)
            used_endpoint = f"{split_url.scheme}://{split_url.netloc}{split_url.path}"
            break

        if payload is None:
            raise last_error or ProviderError("Couldn't fetch models from provider.")

        ids: list[str] = []
        if isinstance(payload, dict):
            data = payload.get("data")
            models_list = payload.get("models")
            if isinstance(data, list):
                for item in data:
                    if isinstance(item, dict) and isinstance(item.get("id"), str):
                        ids.append(item["id"])
                    elif isinstance(item, str):
                        ids.append(item)
            elif isinstance(models_list, list):
                for item in models_list:
                    if isinstance(item, dict):
                        if isinstance(item.get("id"), str):
                            ids.append(item["id"])
                        elif isinstance(item.get("name"), str):
                            name = item["name"].removeprefix("models/")
                            ids.append(f"gemini/{name}" if is_gemini_native else name)
                    elif isinstance(item, str):
                        ids.append(item)
        elif isinstance(payload, list):
            for item in payload:
                if isinstance(item, dict):
                    if isinstance(item.get("id"), str):
                        ids.append(item["id"])
                    elif isinstance(item.get("name"), str):
                        ids.append(item["name"])
                elif isinstance(item, str):
                    ids.append(item)

        result = classify_models(ids)
        result["endpoint"] = used_endpoint
        return result

    async def submit_video_generation(
        self,
        *,
        prompt: str,
        duration: int = 8,
        ratio: str = "16:9",
        model: str | None = None,
        image_paths: list[Path] | None = None,
    ) -> dict[str, Any]:
        cfg = self._require_config("video")
        used_model = (model or cfg.video_model).strip()
        if not used_model:
            raise ProviderError("No video model is configured.")
        candidate_bases = _video_base_candidates(cfg.video_api_base)
        base_prompt = prompt.strip()
        image_items: list[dict[str, Any]] = [
            {"type": "image_url", "image_url": {"url": _data_url(img_path, flatten=True, max_edge=1280)}}
            for img_path in (image_paths or [])[:3]
        ]

        def _build_payload(text_val: str, dur_val: int) -> dict[str, Any]:
            content: list[dict[str, Any]] = [{"type": "text", "text": text_val}, *image_items]
            return {
                "model": used_model,
                "content": content,
                "duration": int(dur_val),
                "ratio": ratio,
            }

        headers = {
            "Authorization": f"Bearer {cfg.video_api_key}",
            "Content-Type": "application/json",
        }
        await self.start()
        if self._session is None:
            raise ProviderError("HTTP client session not initialized.")

        fixed_dur = _model_fixed_duration(used_model)
        last_err: ProviderError | None = None
        for idx, base in enumerate(candidate_bases):
            submit_url = f"{base}/video_generation"
            origin = _origin_of(base)
            cur_prompt = base_prompt
            cur_duration = int(duration)
            tried_compact_tiers: set[int] = set()
            tried_fixed_dur = False
            fallback_next_base = False

            for _recovery in range(4):
                payload = _build_payload(cur_prompt, cur_duration)
                for attempt in range(2):
                    try:
                        async with self._session.post(
                            submit_url,
                            headers=headers,
                            json=payload,
                            allow_redirects=False,
                            timeout=aiohttp.ClientTimeout(total=120, sock_connect=20),
                        ) as response:
                            raw = (await response.read()).decode("utf-8", errors="replace")
                            status_code = response.status
                    except asyncio.CancelledError:
                        raise
                    except (TimeoutError, aiohttp.ClientError) as error:
                        last_err = ProviderError(f"Couldn't submit video job: {_sanitize_error_message(str(error), cfg.video_api_key)}")
                        if attempt == 0:
                            await asyncio.sleep(2.0)
                            continue
                        raise last_err from error

                    if _is_transient_status(status_code) and attempt == 0:
                        await asyncio.sleep(2.0)
                        continue

                    if status_code in (404, 405) and idx + 1 < len(candidate_bases):
                        log.info(
                            "Video submit route %s returned HTTP %d; retrying on %s",
                            submit_url,
                            status_code,
                            f"{candidate_bases[idx + 1]}/video_generation",
                        )
                        fallback_next_base = True
                        break

                    try:
                        parsed = json.loads(raw)
                    except json.JSONDecodeError as error:
                        if not 200 <= status_code < 300:
                            raise ProviderError(
                                f"Video API failed (HTTP {status_code}): {_sanitize_error_message(raw, cfg.video_api_key)}"
                            ) from error
                        raise ProviderError("Video API returned unreadable JSON.") from error

                    fields = _extract_video_result_fields(parsed, origin=origin)
                    if status_code == 400:
                        detail = fields.get("error") or str(parsed)
                        sanitized_detail = _sanitize_error_message(detail, cfg.video_api_key)
                        log.warning(
                            "Video API HTTP 400 on %s (model=%s, ratio=%s, duration=%ds, prompt_len=%d, images=%d): %s",
                            submit_url,
                            used_model,
                            ratio,
                            cur_duration,
                            len(cur_prompt),
                            len(image_items),
                            sanitized_detail,
                        )
                        next_duration = cur_duration
                        next_prompt = cur_prompt
                        if fixed_dur is not None and not tried_fixed_dur and cur_duration != fixed_dur:
                            next_duration = fixed_dur
                            tried_fixed_dur = True
                        if len(cur_prompt) > _VIDEO_PROMPT_COMPACT_THRESHOLD and _VIDEO_PROMPT_COMPACT_TIERS[0] not in tried_compact_tiers:
                            tried_compact_tiers.add(_VIDEO_PROMPT_COMPACT_TIERS[0])
                            next_prompt = _compact_video_prompt(cur_prompt, _VIDEO_PROMPT_COMPACT_TIERS[0])
                        elif (
                            next_duration == cur_duration
                            and len(cur_prompt) > _VIDEO_PROMPT_COMPACT_TIERS[1] + 100
                            and _VIDEO_PROMPT_COMPACT_TIERS[1] not in tried_compact_tiers
                        ):
                            tried_compact_tiers.add(_VIDEO_PROMPT_COMPACT_TIERS[1])
                            next_prompt = _compact_video_prompt(cur_prompt, _VIDEO_PROMPT_COMPACT_TIERS[1])

                        if next_duration != cur_duration or next_prompt != cur_prompt:
                            log.info(
                                "Retrying Video API after HTTP 400 with duration=%ds, prompt_len=%d (was %ds, %d)",
                                next_duration,
                                len(next_prompt),
                                cur_duration,
                                len(cur_prompt),
                            )
                            cur_duration = next_duration
                            cur_prompt = next_prompt
                            break
                        raise ProviderError(
                            f"Video API failed (HTTP 400): {sanitized_detail} "
                            f"(model={used_model}, ratio={ratio}, duration={cur_duration}s, prompt={len(cur_prompt)} chars)"
                        )

                    if not 200 <= status_code < 300:
                        detail = fields.get("error") or str(parsed)
                        raise ProviderError(f"Video API failed (HTTP {status_code}): {_sanitize_error_message(detail, cfg.video_api_key)}")

                    if fields["error"] and not fields["remoteJobId"] and not fields["videoUrl"]:
                        raise ProviderError(f"Video API failed: {_sanitize_error_message(fields['error'], cfg.video_api_key)}")
                    if not fields["remoteJobId"] and not fields["videoUrl"]:
                        raise ProviderError("Video API response did not include a job ID or video URL.")
                    return {
                        **fields,
                        "model": used_model,
                        "providerBase": base,
                    }

                if fallback_next_base:
                    break

        raise last_err or ProviderError("Video API submission failed.")

    async def query_video_generation(
        self,
        remote_job_id: str,
        *,
        api_base_override: str | None = None,
    ) -> dict[str, Any]:
        cfg = self._require_config("video")
        base = (api_base_override or cfg.video_api_base).strip().rstrip("/")
        candidate_bases = _video_base_candidates(base)
        quoted_id = quote(remote_job_id.strip(), safe="")
        headers = {"Authorization": f"Bearer {cfg.video_api_key}"}

        await self.start()
        if self._session is None:
            raise ProviderError("HTTP client session not initialized.")

        for idx, cand_base in enumerate(candidate_bases):
            poll_url = f"{cand_base}/query/video_generation/{quoted_id}"
            try:
                async with self._session.get(
                    poll_url,
                    headers=headers,
                    allow_redirects=False,
                    timeout=aiohttp.ClientTimeout(total=45, sock_connect=15),
                ) as response:
                    raw = (await response.read()).decode("utf-8", errors="replace")
                    status_code = response.status
            except asyncio.CancelledError:
                raise
            except (TimeoutError, aiohttp.ClientError) as error:
                raise ProviderError(f"Couldn't query video job: {_sanitize_error_message(str(error), cfg.video_api_key)}") from error

            if status_code in (404, 405) and idx + 1 < len(candidate_bases):
                continue

            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError as error:
                if not 200 <= status_code < 300:
                    raise ProviderError(
                        f"Video status query failed (HTTP {status_code}): {_sanitize_error_message(raw, cfg.video_api_key)}"
                    ) from error
                raise ProviderError("Video API returned unreadable status JSON.") from error

            fields = _extract_video_result_fields(parsed, origin=_origin_of(cand_base))
            if not 200 <= status_code < 300:
                detail = fields.get("error") or str(parsed)
                raise ProviderError(f"Video status query failed (HTTP {status_code}): {_sanitize_error_message(detail, cfg.video_api_key)}")

            if not fields["remoteJobId"]:
                fields["remoteJobId"] = remote_job_id
            if fields["status"] == "succeeded" and not fields["videoUrl"] and fields["remoteJobId"]:
                fields["videoUrl"] = f"{cand_base}/video_generation/{quote(str(fields['remoteJobId']).strip(), safe='')}/content"
            return fields

        raise ProviderError("Video status query failed: endpoint not available.")

    async def cancel_video_generation(
        self,
        remote_job_id: str,
        *,
        api_base_override: str | None = None,
    ) -> bool:
        try:
            cfg = self._require_config("video")
        except ProviderError:
            return False
        base = (api_base_override or cfg.video_api_base).strip().rstrip("/")
        candidate_bases = _video_base_candidates(base)
        quoted_id = quote(remote_job_id.strip(), safe="")
        headers = {"Authorization": f"Bearer {cfg.video_api_key}"}

        try:
            await self.start()
            if self._session is None:
                return False
            for idx, cand_base in enumerate(candidate_bases):
                cancel_url = f"{cand_base}/video_generation/{quoted_id}"
                async with self._session.delete(
                    cancel_url,
                    headers=headers,
                    allow_redirects=False,
                    timeout=aiohttp.ClientTimeout(total=20, sock_connect=10),
                ) as response:
                    if 200 <= response.status < 300:
                        return True
                    if response.status in (404, 405) and idx + 1 < len(candidate_bases):
                        continue
                    return False
            return False
        except (TimeoutError, aiohttp.ClientError):
            return False

    async def download_video_to_path(
        self,
        url: str,
        dest: Path,
        *,
        api_base_override: str | None = None,
    ) -> Path:
        cfg = load_provider_config()
        allowed_host = (urlsplit(api_base_override or cfg.video_api_base).hostname or "").lower()
        await self.start()
        if self._session is None:
            raise ProviderError("HTTP client session not initialized.")

        current_url = url.strip()
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = dest.with_suffix(f"{dest.suffix}.part")
        try:
            for redirect_count in range(MAX_DOWNLOAD_REDIRECTS + 1):
                parsed = urlsplit(current_url)
                host = (parsed.hostname or "").lower()
                if not host or parsed.username or parsed.password:
                    raise ProviderError("Video provider returned an unsafe video URL.")
                if parsed.scheme == "http" and host != allowed_host:
                    raise ProviderError("Video provider returned an insecure non-HTTPS video URL.")
                if parsed.scheme not in ("http", "https"):
                    raise ProviderError("Video provider returned an unsupported video URL scheme.")

                headers: dict[str, str] = {}
                if cfg.video_api_key and allowed_host and host == allowed_host:
                    headers["Authorization"] = f"Bearer {cfg.video_api_key}"

                async with self._session.get(
                    current_url,
                    headers=headers,
                    allow_redirects=False,
                    timeout=aiohttp.ClientTimeout(total=300, sock_connect=20),
                ) as response:
                    if response.status in (301, 302, 303, 307, 308):
                        location = response.headers.get("Location")
                        if not location or redirect_count >= MAX_DOWNLOAD_REDIRECTS:
                            raise ProviderError(f"Couldn't download generated video (too many redirects, HTTP {response.status}).")
                        current_url = urljoin(current_url, location)
                        continue
                    if not 200 <= response.status < 300:
                        raise ProviderError(f"Couldn't download generated video (HTTP {response.status}).")

                    total = 0
                    with tmp_path.open("wb") as fh:
                        async for chunk in response.content.iter_chunked(512 * 1024):
                            total += len(chunk)
                            if total > MAX_VIDEO_BYTES:
                                raise ProviderError("Generated video exceeds the 250 MB download limit.")
                            fh.write(chunk)
                    if total == 0:
                        raise ProviderError("Video provider returned an empty video file.")
                    tmp_path.replace(dest)
                    return dest
            raise ProviderError("Couldn't download generated video (too many redirects).")
        except ProviderError:
            tmp_path.unlink(missing_ok=True)
            raise
        except (TimeoutError, aiohttp.ClientError) as error:
            tmp_path.unlink(missing_ok=True)
            raise ProviderError(f"Couldn't download generated video: {_sanitize_error_message(str(error), cfg.video_api_key)}") from error

    async def test_connection(self, kind: Literal["text", "image", "video"] = "text") -> dict[str, Any]:
        if kind == "video":
            cfg = self._require_config("video")
            try:
                res = await self.list_models({"kind": "video"})
                return {"ok": True, "kind": "video", "model": cfg.video_model, "modelsCount": res["total"]}
            except ProviderError as err:
                msg = str(err)
                if "HTTP 404" in msg or "HTTP 405" in msg:
                    return {
                        "ok": True,
                        "kind": "video",
                        "model": cfg.video_model,
                        "note": "Gateway reachable (/models not exposed)",
                    }
                raise

        if kind == "image":
            cfg = self._require_config("image")
            images = await self.generate(
                prompt="A simple red circle on a white background",
                image_paths=[],
                aspect="1:1",
                size="1k",
                quality="fast",
                count=1,
                transparent=False,
            )
            return {"ok": True, "kind": "image", "model": cfg.image_model, "bytes": len(images[0])}

        cfg = self._require_config("llm")
        await self.enhance("Reply with OK", [], "Reply briefly with OK.")
        return {"ok": True, "kind": "text", "model": cfg.text_model}


provider_client = ProviderClient()
