"""Prompt Hub: SQLite-cached raw prompt templates, external API/GitHub/Civitai/HF sync, and Streamable HTTP MCP client."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from typing import Any
from urllib.parse import quote, urlsplit

import aiohttp

from . import db
from .events import broker

log = logging.getLogger("studio.prompt_hub")

MAX_FETCH_BYTES = 12 * 1024 * 1024
FETCH_TIMEOUT_SECONDS = 25
DEFAULT_SYNC_INTERVAL_HOURS = 24
VALID_SOURCE_KINDS = {"builtin", "github_json", "huggingface", "custom_json", "civitai", "prompthub_public", "mcp"}
VALID_CATEGORIES = (
    "affiliate",
    "sales",
    "content",
    "review",
    "product",
    "poster",
    "editorial",
    "vlog",
    "social",
    "typography",
    "3d",
    "custom",
    "general",
)
VALID_ASPECTS = {"auto", "1:1", "4:3", "3:4", "4:5", "3:2", "2:3", "16:9", "9:16"}

COLLECTION_SPECS: tuple[dict[str, Any], ...] = (
    {
        "key": "affiliate",
        "label": "Affiliate & KOC",
        "categories": frozenset({"affiliate", "review", "vlog"}),
        "topics": frozenset({"selfie-vlog-video", "boyfriend-pov-video", "transitions-outfit-change", "fashion-closeup-video"}),
        "keywords": (
            "affiliate",
            "koc",
            "kol",
            "ugc",
            "unbox",
            "grwm",
            "try-on",
            "try on",
            "tiktok shop",
            "shopee",
            "holding",
            "pov",
            "selfie",
            "review",
            "mở hộp",
            "giỏ hàng",
            "phối đồ",
        ),
    },
    {
        "key": "sales",
        "label": "Bán hàng & Ads",
        "categories": frozenset({"sales", "product", "poster"}),
        "topics": frozenset(),
        "keywords": (
            "banner",
            "poster",
            "flash sale",
            "sale",
            "promo",
            "billboard",
            "campaign",
            "ads",
            "commercial",
            "e-commerce",
            "ecommerce",
            "shopee",
            "lazada",
            "tiktok shop",
            "product",
            "packaging",
            "combo",
            "bundle",
            "podium",
            "flagship",
            "bán hàng",
            "ưu đãi",
            "chốt đơn",
        ),
    },
    {
        "key": "content",
        "label": "Làm Content",
        "categories": frozenset({"content", "social", "editorial", "typography"}),
        "topics": frozenset({"transitions-outfit-change", "cinematic-story-drama", "80s-90s-retro-video", "dance-choreography"}),
        "keywords": (
            "hook",
            "viral",
            "carousel",
            "before",
            "after",
            "storytelling",
            "thumbnail",
            "threads",
            "transition",
            "day in the life",
            "magazine",
            "infographic",
            "content",
            "biến hình",
            "mẹo",
            "bí quyết",
        ),
    },
    {
        "key": "review",
        "label": "Review & Unboxing",
        "categories": frozenset({"review"}),
        "topics": frozenset(),
        "keywords": (
            "review",
            "unbox",
            "mở hộp",
            "đập hộp",
            "swatch",
            "test chất",
            "feedback",
            "so sánh",
            "comparison",
            "before",
            "after",
            "close-up",
            "closeup",
            "pov",
            "cận cảnh",
        ),
    },
    {
        "key": "beauty",
        "label": "Mỹ phẩm & Làm đẹp",
        "categories": frozenset(),
        "topics": frozenset(),
        "keywords": (
            "skincare",
            "serum",
            "cosmetic",
            "makeup",
            "beauty",
            "cream",
            "lip",
            "perfume",
            "fragrance",
            "lotion",
            "sunscreen",
            "mỹ phẩm",
            "kem",
            "son",
            "nước hoa",
            "da mặt",
            "grwm",
        ),
    },
    {
        "key": "fashion",
        "label": "Thời trang & Phối đồ",
        "categories": frozenset(),
        "topics": frozenset({"fashion-closeup-video", "transitions-outfit-change"}),
        "keywords": (
            "fashion",
            "outfit",
            "ootd",
            "try-on",
            "try on",
            "lookbook",
            "streetwear",
            "dress",
            "shirt",
            "jacket",
            "sneaker",
            "shoe",
            "bag",
            "jewelry",
            "watch",
            "thời trang",
            "quần áo",
            "phối đồ",
            "váy",
            "giày",
            "túi",
        ),
    },
    {
        "key": "lifestyle",
        "label": "Gia dụng & F&B",
        "categories": frozenset(),
        "topics": frozenset(),
        "keywords": (
            "food",
            "coffee",
            "latte",
            "drink",
            "beverage",
            "tea",
            "cafe",
            "kitchen",
            "home",
            "desk",
            "gadget",
            "tech",
            "appliance",
            "decor",
            "interior",
            "gia dụng",
            "cà phê",
            "đồ uống",
            "đồ ăn",
            "bàn làm việc",
            "phụ kiện",
        ),
    },
)
COLLECTION_KEYS = {spec["key"] for spec in COLLECTION_SPECS}

MUSE_TOPIC_CATEGORIES: dict[str, str] = {
    "selfie-vlog-video": "vlog",
    "boyfriend-pov-video": "vlog",
    "dance-choreography": "vlog",
    "transitions-outfit-change": "vlog",
    "fashion-closeup-video": "editorial",
    "80s-90s-retro-video": "editorial",
    "cinematic-story-drama": "editorial",
    "ancient-chinese-aesthetics": "editorial",
    "documentary-landscapes": "editorial",
}

OLD_CIVITAI_URL = "https://civitai.com/api/v1/images?limit=40&sort=Most%20Reactions&nsfw=None"
NEW_CIVITAI_URL = "https://civitai.com/api/v1/images?limit=60&sort=Most%20Reactions&nsfw=None&withMeta=true"

_sync_lock = asyncio.Lock()
_scheduler_task: asyncio.Task[None] | None = None
_KEYCAP_PREFIX_RE = re.compile(r"^(?:[\d#*]?[\ufe0f\ufe0e]?\u20e3|\s)+")

PROMPT_REMIX_SYSTEM_PROMPT = """You are a senior commercial art director and AI image prompt engineer.
You are given a high-performing RAW PROMPT TEMPLATE from a prompt hub, plus a short user customization request (and optionally attached reference product/KOL images).
Rewrite the template into ONE cohesive, ready-to-render prompt that:
1. Preserves the template's winning photographic structure, lighting design, composition balance, camera feel, typography layout, and visual craft.
2. Replaces the subject, product, brand name, text strings, and color palette cleanly according to the user's customization request and attached reference images (if any).
3. Keeps every exact quoted text string in the language requested by the user (Vietnamese if Vietnamese).
4. Outputs ONLY the final prompt text — no markdown code fences, no preamble, and no commentary."""

DEFAULT_SOURCES: tuple[dict[str, str], ...] = (
    {
        "id": "builtin",
        "name": "Mẫu Studio sẵn có",
        "kind": "builtin",
        "url": "",
    },
    {
        "id": "museaigen-gallery",
        "name": "MuseAIGen Gallery · Selfie Vlog, Video & Ảnh",
        "kind": "github_json",
        "url": "https://raw.githubusercontent.com/museaigen/awesome-muse-prompts/main/data/prompts.json",
    },
    {
        "id": "github-aigc-prompts",
        "name": "GitHub · AI Image Prompts (GPT-Image / Nano-Banana)",
        "kind": "github_json",
        "url": "https://raw.githubusercontent.com/AIGC-Hackers/awesome-ai-image-prompts-claude/main/data/prompts.json",
    },
    {
        "id": "github-gpt-image-2",
        "name": "GitHub · Awesome GPT-Image-2 (JSONL)",
        "kind": "github_json",
        "url": "https://raw.githubusercontent.com/jqy-yo/awesome-gpt-image-2-prompts/main/data/prompts.jsonl",
    },
    {
        "id": "civitai-public",
        "name": "Civitai Public Gallery (SFW)",
        "kind": "civitai",
        "url": NEW_CIVITAI_URL,
    },
    {
        "id": "prompthub-xin-gallery",
        "name": "PromptHub.xin · Public Image Gallery",
        "kind": "prompthub_public",
        "url": "https://prompthub.xin/api/prompts/public",
    },
    {
        "id": "civitai-mcp",
        "name": "Civitai Site MCP",
        "kind": "mcp",
        "url": "https://mcp.civitai.com/mcp",
    },
)

BUILTIN_TEMPLATES: tuple[dict[str, Any], ...] = (
    {
        "id": "tpl-prod-travertine",
        "title": "Mỹ phẩm đá travertine nắng xiên",
        "category": "product",
        "aspect": "4:5",
        "model_hint": "gpt-image-2",
        "tags": ["skincare", "minimal", "sunlight"],
        "prompt": (
            "Editorial commercial product photography of the skincare bottle resting on a sculpted warm travertine stone plinth, "
            "soft diagonal afternoon sunlight casting delicate botanical window-blind shadows across the cream plaster wall, "
            "crisp glass reflections, subtle water droplets on stone, shallow depth of field, medium format 85mm lens, "
            "luxury clean beauty campaign, ultra-sharp label and packaging texture, zero clutter."
        ),
    },
    {
        "id": "tpl-prod-water-splash",
        "title": "Chai nước giải khát bắn tia nước",
        "category": "product",
        "aspect": "4:5",
        "model_hint": "gpt-image-2",
        "tags": ["beverage", "splash", "freeze-motion"],
        "prompt": (
            "High-speed commercial beverage hero shot of the chilled bottle suspended slightly above a wet slate surface, "
            "crystal-clear dynamic water splash arcing around the bottle frozen at 1/4000s shutter speed, fine condensation droplets, "
            "backlit golden rim light highlighting liquid translucency, fresh citrus mist, clean gradient studio background, "
            "photorealistic advertising quality, sharp logo legibility."
        ),
    },
    {
        "id": "tpl-prod-flatlay-tech",
        "title": "Flatlay công nghệ tối giản trên bàn xám",
        "category": "product",
        "aspect": "1:1",
        "model_hint": "gpt-image-2",
        "tags": ["tech", "flatlay", "minimal"],
        "prompt": (
            "Overhead top-down studio flatlay photography of the minimalist tech gadget arranged with strict geometric grid balance "
            "on a matte warm-grey microcement desk, paired with subtle aluminum tray and coiled braided cable, "
            "soft diffused overhead softbox light with crisp soft contact shadows, Apple-inspired monochrome industrial aesthetic, "
            "clean margins suitable for social feed crops."
        ),
    },
    {
        "id": "tpl-prod-macro-food",
        "title": "Cận cảnh F&B hơi nóng quán cà phê",
        "category": "product",
        "aspect": "4:5",
        "model_hint": "gpt-image-2",
        "tags": ["food", "coffee", "warm"],
        "prompt": (
            "Appetizing macro editorial photograph of an artisan iced latte in a ribbed crystal glass on a dark walnut cafe table, "
            "swirling silky milk ribbons mixing with rich espresso crema, tiny condensation beads catching warm morning window light, "
            "bokeh wooden interior behind, natural authentic cafe film color grading, 50mm f/1.8 lens."
        ),
    },
    {
        "id": "tpl-poster-oversized-hero",
        "title": "Poster sản phẩm khổng lồ billboard",
        "category": "poster",
        "aspect": "4:5",
        "model_hint": "gpt-image-2.6",
        "tags": ["campaign", "oversized", "sportswear"],
        "prompt": (
            "Ultra-realistic global luxury advertising poster featuring an oversized hero product dominating the lower 45% foreground "
            "from a dramatic low-angle three-quarter perspective, a stylish model posed confidently alongside it in coordinated monochromatic tones, "
            "atmospheric alpine ridge sky backdrop with volumetric clouds, bold modern sans-serif vertical wordmark along the left edge, "
            "clean headline and 3 minimal benefit icons aligned cleanly across the bottom, magazine-cover color grading."
        ),
    },
    {
        "id": "tpl-poster-flash-launch",
        "title": "Poster ra mắt sản phẩm flash studio",
        "category": "poster",
        "aspect": "3:4",
        "model_hint": "gpt-image-2",
        "tags": ["launch", "flash", "bold"],
        "prompt": (
            "Contemporary streetwear launch poster shot with crisp direct studio flash against a matte charcoal seamless backdrop, "
            "sharp directional edge highlights, subtle motion blur energy around the silhouette, minimalist Swiss grid typography layout "
            "with large clean uppercase title at top and subtle release date line at bottom, high contrast editorial print feel."
        ),
    },
    {
        "id": "tpl-poster-sale-clean",
        "title": "Banner ưu đãi tối giản cao cấp",
        "category": "poster",
        "aspect": "16:9",
        "model_hint": "gpt-image-2",
        "tags": ["banner", "promo", "clean"],
        "prompt": (
            "Clean luxury e-commerce hero banner with generous negative space on the left for Vietnamese headline and offer badge, "
            "the hero product artfully staged on stepped matte ivory pedestals on the right third, soft rim lighting, delicate botanical shadow, "
            "refined neutral palette (ivory, stone, espresso ink), ultra-sharp commercial studio clarity."
        ),
    },
    {
        "id": "tpl-edit-cafe-lifestyle",
        "title": "Lifestyle cầm sản phẩm ánh nắng ban công",
        "category": "editorial",
        "aspect": "3:4",
        "model_hint": "gpt-image-2",
        "tags": ["lifestyle", "kol", "portrait"],
        "prompt": (
            "Authentic candid lifestyle editorial portrait of a young Vietnamese creator holding the product naturally near eye level "
            "on a sunlit Saigon balcony cafe, soft linen outfit in neutral beige tones, natural skin texture, golden hour backlight kissing hair edges, "
            "green monstera bokeh in background, shot on 35mm film aesthetic with subtle grain, genuine relaxed smile."
        ),
    },
    {
        "id": "tpl-edit-studio-lookbook",
        "title": "Lookbook thời trang nền cyclorama trắng",
        "category": "editorial",
        "aspect": "3:4",
        "model_hint": "gpt-image-2",
        "tags": ["fashion", "lookbook", "studio"],
        "prompt": (
            "High-fashion minimalist lookbook photograph shot inside a clean white cyclorama studio, subject in tailored relaxed silhouette "
            "standing with effortless posture, crisp medium-soft key light from upper left and gentle bounce fill, subtle floor shadow, "
            "true-to-life fabric drape and weave texture, clean neutral editorial grading."
        ),
    },
    {
        "id": "tpl-edit-night-neon",
        "title": "Chân dung phố đêm cinematic mưa nhẹ",
        "category": "editorial",
        "aspect": "9:16",
        "model_hint": "gpt-image-2.6",
        "tags": ["cinematic", "night", "street"],
        "prompt": (
            "Cinematic vertical street portrait on a glistening rain-washed urban sidewalk at blue hour, soft warm tungsten storefront light "
            "balancing cool cyan reflections across damp asphalt, subject standing in crisp focus under a clear umbrella, "
            "rich filmic shadow roll-off, anamorphic bokeh lights behind, natural unretouched editorial realism."
        ),
    },
    {
        "id": "tpl-social-before-after",
        "title": "Khung review so sánh sạch mắt",
        "category": "social",
        "aspect": "4:5",
        "model_hint": "gpt-image-2",
        "tags": ["review", "split", "carousel"],
        "prompt": (
            "Crisp vertical social carousel cover showing a balanced diagonal split composition contrasting cluttered ordinary setup vs "
            "calm organized minimalist setup featuring the hero product, bright consistent studio lighting on both halves, "
            "clear visual storytelling without clutter, sharp smartphone-readable details."
        ),
    },
    {
        "id": "tpl-social-unboxing-pov",
        "title": "Góc POV mở hộp trên bàn gỗ sáng",
        "category": "social",
        "aspect": "4:5",
        "model_hint": "gpt-image-2",
        "tags": ["unboxing", "pov", "ugc"],
        "prompt": (
            "Natural first-person overhead POV unboxing photo of two neatly manicured hands lifting the product from a matte minimalist rigid box "
            "with crisp tissue paper on a pale oak table, bright diffused daylight from the side window, clean coffee cup at corner, "
            "authentic approachable UGC aesthetic that performs strongly on Facebook and Instagram."
        ),
    },
    {
        "id": "tpl-typo-cafe-sign",
        "title": "Biển gỗ chữ sắc nét quán cà phê",
        "category": "typography",
        "aspect": "4:5",
        "model_hint": "gpt-image-2",
        "tags": ["signage", "text", "wood"],
        "prompt": (
            "Architectural street photo of a handcrafted brushed-oak cafe hanging sign with crisp raised white lettering reading "
            '"FRESH COFFEE · OPEN LATE", soft morning sunlight grazing the wood grain, blurred tiled facade and potted olive tree behind, '
            "sharp natural typography alignment, realistic metal bracket hardware."
        ),
    },
    {
        "id": "tpl-typo-magazine-cover",
        "title": "Bìa tạp chí typography thanh lịch",
        "category": "typography",
        "aspect": "3:4",
        "model_hint": "gpt-image-2",
        "tags": ["magazine", "editorial", "serif"],
        "prompt": (
            "Minimalist contemporary design magazine cover featuring an architectural sunlit interior photograph in the center frame, "
            "refined high-contrast serif masthead at the top edge, crisp small sans-serif issue metadata aligned symmetrically on left and right margins, "
            "warm paper texture aesthetic, impeccable typographic hierarchy and breathing room."
        ),
    },
    {
        "id": "tpl-3d-isometric-saas",
        "title": "Minh họa 3D isometric công nghệ",
        "category": "3d",
        "aspect": "1:1",
        "model_hint": "gpt-image-2",
        "tags": ["3d", "isometric", "tech"],
        "prompt": (
            "Polished 3D isometric diorama illustration of a sleek modular AI workspace floating on a clean pearl-white background, "
            "frosted glass panels, soft matte clay hardware blocks, delicate blue-violet rim illumination, smooth ambient occlusion contact shadows, "
            "crisp tactile product render aesthetic similar to modern SaaS hero graphics, zero messy text."
        ),
    },
    {
        "id": "tpl-3d-clay-icon",
        "title": "Biểu tượng 3D đất sét tối giản",
        "category": "3d",
        "aspect": "1:1",
        "model_hint": "gpt-image-2",
        "tags": ["3d", "icon", "clay"],
        "prompt": (
            "Centered 3D studio icon render of the hero object crafted in smooth matte ceramic and soft anodized metal materials, "
            "rounded bevel edges catching gentle overhead softbox reflections, subtle pastel-neutral gradient backdrop, "
            "delicate floating ground shadow, ultra-clean minimalist industrial design render."
        ),
    },
    # ---------- Affiliate & KOC (6 image + 6 video) ----------
    {
        "id": "tpl-aff-koc-mirror-hold",
        "title": "KOC chụp gương cầm sản phẩm tự nhiên",
        "category": "affiliate",
        "aspect": "9:16",
        "model_hint": "gpt-image-2",
        "tags": ["affiliate", "koc", "ugc", "tiktok-shop", "mirror"],
        "prompt": (
            "Authentic smartphone mirror selfie of a young Vietnamese creator in a tidy sunlit bedroom, casually holding the hero product "
            "near chest height with the label facing clearly toward the mirror, relaxed natural smile, soft linen loungewear, "
            "warm daylight through sheer curtains, subtle phone camera grain, believable UGC affiliate style that builds instant buyer trust."
        ),
    },
    {
        "id": "tpl-aff-pov-hand-desk",
        "title": "Góc POV tay cầm sản phẩm trên bàn sáng",
        "category": "affiliate",
        "aspect": "4:5",
        "model_hint": "gpt-image-2",
        "tags": ["affiliate", "pov", "ugc", "hand-holding", "review"],
        "prompt": (
            "Natural first-person POV photograph of a clean hand holding the hero product upright against a soft-focus minimalist wooden desk "
            "with a notebook, ceramic mug, and dappled morning window light behind, razor-sharp packaging text, "
            "true-to-life color, approachable authentic KOC review aesthetic optimized for Facebook and Shopee Feed."
        ),
    },
    {
        "id": "tpl-aff-tryon-outfit-ootd",
        "title": "Thử đồ OOTD trước gương toàn thân",
        "category": "affiliate",
        "aspect": "9:16",
        "model_hint": "gpt-image-2",
        "tags": ["affiliate", "try-on", "ootd", "fashion", "phối-đồ"],
        "prompt": (
            "Full-body vertical try-on OOTD photo of a stylish Vietnamese model standing in front of a warm oak arched floor mirror, "
            "soft natural window light highlighting true fabric drape, stitching, and silhouette fit, minimalist cream apartment corner "
            "with indoor plant and neat shoe rack, crisp vertical framing leaving clean headroom for TikTok Shop cart overlay."
        ),
    },
    {
        "id": "tpl-aff-cart-hero-thumb",
        "title": "Ảnh bìa gắn giỏ hàng TikTok Shop nổi bật",
        "category": "affiliate",
        "aspect": "9:16",
        "model_hint": "gpt-image-2",
        "tags": ["affiliate", "tiktok-shop", "giỏ-hàng", "thumbnail"],
        "prompt": (
            "Eye-catching vertical affiliate video cover shot featuring an expressive creator holding the product slightly forward in the foreground "
            "with genuine excited smile, bright clean daylight room background softly blurred, crisp high-clarity product label, "
            "generous clean upper zone for bold Vietnamese hook headline and clear lower margin above the TikTok Shop cart tag."
        ),
    },
    {
        "id": "tpl-aff-unbox-parcel-bed",
        "title": "Đập hộp đơn hàng giao về nhà chân thực",
        "category": "affiliate",
        "aspect": "4:5",
        "model_hint": "gpt-image-2",
        "tags": ["affiliate", "unboxing", "mở-hộp", "ugc", "shopee"],
        "prompt": (
            "Overhead candid UGC photo of freshly opened delivery box on a cozy beige linen bedsheet, tissue paper parted neatly to reveal "
            "the hero product inside alongside two small bonus accessories, natural diffused bedroom window light, "
            "authentic everyday buyer feeling without overly glossy studio polish, sharp packaging readability."
        ),
    },
    {
        "id": "tpl-aff-desk-setup-haul",
        "title": "Góc bàn làm việc khoe đồ haul công nghệ",
        "category": "affiliate",
        "aspect": "4:5",
        "model_hint": "gpt-image-2",
        "tags": ["affiliate", "desk", "gadget", "tech", "haul"],
        "prompt": (
            "Warm aesthetic home-office desk haul photograph featuring the hero gadget positioned prominently at front-center on a walnut desk mat, "
            "soft monitor light bar glow, compact mechanical keyboard and iced coffee softly blurred behind, "
            "natural candid creator lifestyle photography, crisp matte textures and realistic soft shadows."
        ),
    },
    {
        "id": "tpl-aff-vid-hook-3s",
        "title": "Video Hook 3 giây cầm sản phẩm cận mặt",
        "category": "affiliate",
        "media_type": "video",
        "aspect": "9:16",
        "model_hint": "veo-3.1",
        "tags": ["affiliate", "video", "hook", "tiktok-shop", "koc"],
        "prompt": (
            "Vertical 9:16 authentic handheld creator video. A cheerful young Vietnamese KOC quickly leans into frame holding the hero product "
            "right beside her face, taps the cap gently to draw immediate attention, smiles with genuine surprise, and slowly brings the label "
            "closer for crisp focus. Bright window light in a tidy bedroom, subtle natural camera micro-shake, true-to-life skin texture, 30fps UGC realism."
        ),
    },
    {
        "id": "tpl-aff-vid-unbox-pov",
        "title": "Video mở hộp POV tay bóc seal mượt mà",
        "category": "affiliate",
        "media_type": "video",
        "aspect": "9:16",
        "model_hint": "veo-3.1",
        "tags": ["affiliate", "video", "unboxing", "pov", "mở-hộp"],
        "prompt": (
            "Vertical 9:16 first-person POV unboxing video on a bright oak desk. Two neat hands peel the outer sleeve, lift the magnetic lid smoothly, "
            "and pull the hero product upright into warm morning window light, tilting it slowly left and right to catch subtle material reflections "
            "and keep the label razor-sharp. Smooth natural pacing, crisp tactile detail, authentic review feel."
        ),
    },
    {
        "id": "tpl-aff-vid-grwm-skincare",
        "title": "Video GRWM thoa mỹ phẩm ban sáng",
        "category": "affiliate",
        "media_type": "video",
        "aspect": "9:16",
        "model_hint": "veo-3.1",
        "tags": ["affiliate", "video", "grwm", "skincare", "beauty"],
        "prompt": (
            "Vertical 9:16 GRWM beauty creator clip in a bright bathroom mirror area. A young Vietnamese woman holds up the skincare bottle, "
            "dispenses one silky drop onto her fingertips, lightly dabs it across her cheek with gentle upward motion, and turns slightly toward "
            "the window light showing a natural healthy dewy finish. Soft airy daylight, authentic smartphone selfie aesthetic."
        ),
    },
    {
        "id": "tpl-aff-vid-tryon-spin",
        "title": "Video thử đồ xoay nhẹ khoe form dáng",
        "category": "affiliate",
        "media_type": "video",
        "aspect": "9:16",
        "model_hint": "veo-3.1",
        "tags": ["affiliate", "video", "try-on", "fashion", "phối-đồ"],
        "prompt": (
            "Vertical 9:16 fashion affiliate try-on clip inside a sunlit minimalist apartment corner. The model steps forward confidently "
            "in the featured outfit, smooths the sleeve once, pivots into a relaxed 360-degree slow turn to show front, side drape, and back fit, "
            "ending with a bright natural smile toward the mirror. Soft even daylight, realistic flowing fabric motion."
        ),
    },
    {
        "id": "tpl-aff-vid-demo-gadget",
        "title": "Video test thực tế phụ kiện gia dụng / tech",
        "category": "affiliate",
        "media_type": "video",
        "aspect": "9:16",
        "model_hint": "veo-3.1",
        "tags": ["affiliate", "video", "gadget", "demo", "gia-dụng"],
        "prompt": (
            "Vertical 9:16 hands-on product demonstration video on a clean modern countertop. Camera pushes in gently as hands press the tactile button, "
            "click an attachment into place smoothly, and show the gadget working effortlessly in real time under bright natural kitchen light. "
            "Crisp focus shifts, believable real-world speed, no artificial CGI glow."
        ),
    },
    {
        "id": "tpl-aff-vid-coffee-lifestyle",
        "title": "Video lifestyle quán cà phê chốt đơn nhẹ nhàng",
        "category": "affiliate",
        "media_type": "video",
        "aspect": "9:16",
        "model_hint": "veo-3.1",
        "tags": ["affiliate", "video", "lifestyle", "coffee", "f&b"],
        "prompt": (
            "Vertical 9:16 relaxed lifestyle affiliate reel at a sunlit Saigon cafe table. Slow gentle pan past an iced latte to the creator's hand "
            "picking up the hero product, holding it briefly against golden bokeh foliage, then setting it neatly beside the glass. "
            "Warm natural film tones, subtle breeze motion in background leaves, effortless soft-sell vibe."
        ),
    },
    # ---------- Bán hàng & Ads (6 image + 4 video) ----------
    {
        "id": "tpl-sales-shopee-thumb",
        "title": "Ảnh bìa sản phẩm Shopee sạch, bắt mắt",
        "category": "sales",
        "aspect": "1:1",
        "model_hint": "gpt-image-2",
        "tags": ["sales", "shopee", "ecommerce", "product", "bán-hàng"],
        "prompt": (
            "High-converting 1:1 e-commerce marketplace hero image of the product centered slightly right on a clean bright pastel-stone pedestal, "
            "subtle floating natural shadow, one minimal matching ingredient prop beside base, generous uncluttered corners ready for "
            "Shopee discount frames and Vietnamese promotional badges, ultra-sharp commercial clarity and exact color fidelity."
        ),
    },
    {
        "id": "tpl-sales-flashsale-banner",
        "title": "Banner Flash Sale ngang chừa khoảng đặt chữ",
        "category": "sales",
        "aspect": "16:9",
        "model_hint": "gpt-image-2",
        "tags": ["sales", "banner", "flash-sale", "promo", "ưu-đãi"],
        "prompt": (
            "Bold commercial 16:9 Flash Sale campaign banner background with clean warm coral-to-espresso studio gradient leaving the entire left half "
            "completely unobstructed for bold Vietnamese discount copy and CTA button, hero product dramatically lit on the right third "
            "on glossy geometric risers with crisp rim highlights and subtle celebratory sparkle depth."
        ),
    },
    {
        "id": "tpl-sales-bundle-combo",
        "title": "Ảnh chụp Combo / Bộ quà tặng chốt đơn",
        "category": "sales",
        "aspect": "4:5",
        "model_hint": "gpt-image-2",
        "tags": ["sales", "combo", "bundle", "ecommerce", "chốt-đơn"],
        "prompt": (
            "Structured commercial studio photography arranging a complete 3-piece product bundle on tiered matte cream acrylic blocks, "
            "tallest hero item centered slightly behind two companion items for instant value perception, bright softbox key light, "
            "crisp clean packaging labels readable at small phone thumbnail size, warm inviting retail color palette."
        ),
    },
    {
        "id": "tpl-sales-luxury-podium",
        "title": "Bục đá cao cấp bán mỹ phẩm / nước hoa",
        "category": "sales",
        "aspect": "4:5",
        "model_hint": "gpt-image-2",
        "tags": ["sales", "luxury", "podium", "perfume", "skincare"],
        "prompt": (
            "Prestige flagship ad photography of the hero bottle perched atop carved dark travertine and brushed champagne brass plinths, "
            "sculptural warm side light casting dramatic soft arch shadows across muted taupe plaster wall, gentle caustics through glass, "
            "spacious upper zone for brand headline, refined high-ticket conversion aesthetic."
        ),
    },
    {
        "id": "tpl-sales-benefit-callout",
        "title": "Ảnh Ads chừa 3 góc gắn tính năng nổi bật",
        "category": "sales",
        "aspect": "4:5",
        "model_hint": "gpt-image-2",
        "tags": ["sales", "ads", "infographic", "product", "bán-hàng"],
        "prompt": (
            "Clean direct-response paid-social product photograph with the hero item isolated crisp and tall in the exact center third "
            "against a smooth neutral ivory-to-sand studio gradient, generous balanced negative space on top, left, and right margins "
            "specifically engineered for clean Vietnamese benefit callout badges and arrows, zero background distractions."
        ),
    },
    {
        "id": "tpl-sales-fb-ads-scrollstop",
        "title": "Ảnh quảng cáo Facebook giữ chân ngay 1 giây",
        "category": "sales",
        "aspect": "1:1",
        "model_hint": "gpt-image-2",
        "tags": ["sales", "ads", "facebook", "scroll-stop", "promo"],
        "prompt": (
            "Scroll-stopping square commercial ad visual shot from a bold low-angle macro perspective, the hero product framed dynamically "
            "with crisp directional studio flash, dramatic color-contrasting backdrop matching the brand accent hue, vivid tactile texture detail, "
            "tiny floating natural ingredient accents frozen mid-air, unmistakable silhouette readability on mobile feed."
        ),
    },
    {
        "id": "tpl-sales-vid-orbit-hero",
        "title": "Video xoay 360° giới thiệu sản phẩm cao cấp",
        "category": "sales",
        "media_type": "video",
        "aspect": "9:16",
        "model_hint": "veo-3.1",
        "tags": ["sales", "video", "orbit", "ads", "commercial"],
        "prompt": (
            "Vertical 9:16 high-end commercial product video. Smooth motorized camera performs a sleek slow 180-degree arc orbit around "
            "the hero product standing on a matte stone plinth. Moving warm studio key light glides across embossed lettering and metallic edges, "
            "soft atmospheric backdrop with subtle depth haze, razor-sharp flagship ad finish."
        ),
    },
    {
        "id": "tpl-sales-vid-splash-reveal",
        "title": "Video bung tia nước / ánh sáng lộ diện sản phẩm",
        "category": "sales",
        "media_type": "video",
        "aspect": "9:16",
        "model_hint": "veo-3.1",
        "tags": ["sales", "video", "splash", "beverage", "skincare"],
        "prompt": (
            "Vertical 9:16 slow-motion commercial reveal shot. Crystal-clear water droplets burst gracefully outward from behind the hero bottle "
            "at 120fps slow motion while backlit golden rim illumination catches glistening condensation beads. Camera glides gently closer "
            "ending on a crisp balanced hero frame with clean space above for sale offer text."
        ),
    },
    {
        "id": "tpl-sales-vid-lifestyle-to-hero",
        "title": "Video từ cảnh dùng thực tế về khung chốt đơn",
        "category": "sales",
        "media_type": "video",
        "aspect": "9:16",
        "model_hint": "veo-3.1",
        "tags": ["sales", "video", "commercial", "e-commerce", "chốt-đơn"],
        "prompt": (
            "Vertical 9:16 conversion-focused ad video. Opens tight on a hand placing the hero product decisively onto a sunlit minimalist table "
            "next to styled lifestyle props, then executes a crisp smooth dolly-back reveal into a clean symmetrical hero shot with spacious "
            "upper copy room ideal for Vietnamese discount overlay and CTA button."
        ),
    },
    {
        "id": "tpl-sales-vid-unbox-luxury",
        "title": "Video mở hộp sang trọng quảng cáo ngang 16:9",
        "category": "sales",
        "media_type": "video",
        "aspect": "16:9",
        "model_hint": "veo-3.1",
        "tags": ["sales", "video", "luxury", "unboxing", "banner"],
        "prompt": (
            "Horizontal 16:9 luxury e-commerce showcase clip. Soft overhead daylight illuminates a sleek matte gift box sliding open slowly "
            "to reveal the hero product nestled in custom sculpted insert. Camera tracks gracefully along the embossed edge with creamy bokeh "
            "depth of field and calm premium commercial rhythm."
        ),
    },
    # ---------- Làm Content & Viral (6 image + 4 video) ----------
    {
        "id": "tpl-content-carousel-cover",
        "title": "Ảnh bìa Carousel chia sẻ mẹo / bí quyết",
        "category": "content",
        "aspect": "4:5",
        "model_hint": "gpt-image-2",
        "tags": ["content", "carousel", "mẹo", "viral", "instagram"],
        "prompt": (
            "Clean editorial 4:5 Instagram and Facebook carousel cover photo featuring a neatly styled minimalist overhead desk scene "
            "pushed subtly into the lower two-thirds, leaving a calm bright solid-cream top third designed for a bold Vietnamese hook headline "
            "and slide swipe arrow, soft natural window light, modern creator education brand aesthetic."
        ),
    },
    {
        "id": "tpl-content-before-after-skin",
        "title": "Bố cục Trước / Sau rõ nét làm content review",
        "category": "content",
        "aspect": "4:5",
        "model_hint": "gpt-image-2",
        "tags": ["content", "before", "after", "skincare", "so-sánh"],
        "prompt": (
            "Clean vertical split-frame before-and-after editorial content photograph separated by a thin crisp white center line, "
            "identical camera distance and soft neutral studio lighting on both halves contrasting dull tired clutter on the left "
            "with refreshed organized glowing presentation on the right, authentic trustworthy non-overprocessed visual storytelling."
        ),
    },
    {
        "id": "tpl-content-checklist-flatlay",
        "title": "Flatlay 5 món đồ thiết yếu (Top List Content)",
        "category": "content",
        "aspect": "4:5",
        "model_hint": "gpt-image-2",
        "tags": ["content", "flatlay", "checklist", "bí-quyết", "lifestyle"],
        "prompt": (
            "Crisp top-down knolling flatlay photography organizing 5 cohesive daily-essential items including the hero product in clean rhythmic rows "
            "on matte warm linen paper, gentle even daylight without harsh shadows, spacious top margin for Vietnamese listicle title, "
            "effortless Pinterest-worthy aesthetic made to earn saves and shares."
        ),
    },
    {
        "id": "tpl-content-problem-solution",
        "title": "Khung kể chuyện Vấn đề → Giải pháp (Reels)",
        "category": "content",
        "aspect": "9:16",
        "model_hint": "gpt-image-2",
        "tags": ["content", "storytelling", "problem-solution", "reels", "viral"],
        "prompt": (
            "Authentic vertical candid storytelling shot in warm morning apartment light: a relatable young creator smiling gently in relief "
            "while holding up the hero solution product beside a calm tidy surface, subtle natural depth of field, "
            "clean upper headroom reserved for bold Vietnamese problem-solution caption bars."
        ),
    },
    {
        "id": "tpl-content-yt-thumbnail",
        "title": "Ảnh Thumbnail YouTube / video review nổi bật",
        "category": "content",
        "aspect": "16:9",
        "model_hint": "gpt-image-2",
        "tags": ["content", "thumbnail", "youtube", "review", "hook"],
        "prompt": (
            "High-impact 16:9 review thumbnail composition: expressive Vietnamese creator on the right third leaning in holding the hero product "
            "close to camera with crisp rim separation light, dark soft-blurred warm studio background across the left two-thirds "
            "reserved for huge bold Vietnamese title text, vibrant natural skin tone, ultra-sharp focal eye clarity."
        ),
    },
    {
        "id": "tpl-content-threads-aesthetic",
        "title": "Ảnh aesthetic đăng Threads / FB dễ viral",
        "category": "content",
        "aspect": "4:5",
        "model_hint": "gpt-image-2",
        "tags": ["content", "threads", "aesthetic", "viral", "cafe"],
        "prompt": (
            "Unstaged authentic 35mm candid snapshot of the hero item resting effortlessly beside an iced oat latte and open paperback book "
            "on a sunlit wooden terrace table, gentle leaf shadow pattern across ceramic cup, warm nostalgic Kodak Portra color tones, "
            "zero advertising stiffness, naturally shareable everyday lifestyle vibe."
        ),
    },
    {
        "id": "tpl-content-vid-transition-snap",
        "title": "Video biến hình chuyển cảnh nhanh hút view",
        "category": "content",
        "media_type": "video",
        "aspect": "9:16",
        "model_hint": "veo-3.1",
        "tags": ["content", "video", "transition", "biến-hình", "viral"],
        "prompt": (
            "Vertical 9:16 energetic creator transition clip. A stylish Vietnamese creator raises the hero product briefly close to cover the lens, "
            "pulls it back swiftly to reveal a polished refreshed look in golden sunlit room lighting, gives a confident nod and playful smile. "
            "Smooth snappy whip-reveal pacing, sharp natural focus, viral short-form rhythm."
        ),
    },
    {
        "id": "tpl-content-vid-day-in-life",
        "title": "Video Một ngày cùng tôi (Day in the Life)",
        "category": "content",
        "media_type": "video",
        "aspect": "9:16",
        "model_hint": "veo-3.1",
        "tags": ["content", "video", "day-in-the-life", "storytelling", "vlog"],
        "prompt": (
            "Vertical 9:16 cozy morning vlog B-roll sequence in one fluid shot. Warm sunrise light spills over sheer curtains as the creator "
            "makes coffee, glides hand past the hero product on the oak counter, and picks it up naturally while stepping into bright balcony light. "
            "Calm authentic handheld breathing motion, soft airy film grading."
        ),
    },
    {
        "id": "tpl-content-vid-pov-walk-cafe",
        "title": "Video POV bước đi phố sáng cinematic",
        "category": "content",
        "media_type": "video",
        "aspect": "9:16",
        "model_hint": "veo-3.1",
        "tags": ["content", "video", "pov", "cafe", "aesthetic"],
        "prompt": (
            "Vertical 9:16 smooth walking POV video entering a leafy sunlit cafe courtyard holding the hero product loosely at waist level, "
            "turning gently toward a sunlit corner table and setting it down beside dappled morning shadows. "
            "Warm natural ambient aesthetic, crisp focus rack, gentle inviting mood ideal for voiceover storytelling."
        ),
    },
    {
        "id": "tpl-content-vid-macro-asmr",
        "title": "Video cận cảnh ASMR chất liệu & kết cấu",
        "category": "content",
        "media_type": "video",
        "aspect": "9:16",
        "model_hint": "veo-3.1",
        "tags": ["content", "video", "asmr", "macro", "texture", "closeup"],
        "prompt": (
            "Vertical 9:16 ultra-close macro ASMR texture clip. Slow delicate press releases a rich silky swirl of product texture across "
            "a cool frosted glass plate, warm raking studio light revealing glistening micro-detail and velvety thickness with shallow dreamy bokeh. "
            "Hypnotic slow pacing that boosts watch time and retention."
        ),
    },
    # ---------- Review & Unboxing (4 image) ----------
    {
        "id": "tpl-rev-texture-swatch",
        "title": "Ảnh swatch test chất kem / son trên mu bàn tay",
        "category": "review",
        "aspect": "4:5",
        "model_hint": "gpt-image-2",
        "tags": ["review", "swatch", "test-chất", "beauty", "skincare", "makeup"],
        "prompt": (
            "Crisp macro beauty review photograph of a clean hand showing a realistic smooth swatch smear of the product's silky texture "
            "alongside the open hero bottle or tube in soft neutral daylight, accurate true-to-life pigment and glossy finish, "
            "visible natural skin pores without airbrushing, authentic trustworthy cosmetic swatch review aesthetic."
        ),
    },
    {
        "id": "tpl-rev-real-buyer-table",
        "title": "Ảnh feedback khách hàng thật trên bàn ăn / bàn học",
        "category": "review",
        "aspect": "1:1",
        "model_hint": "gpt-image-2",
        "tags": ["review", "feedback", "ugc", "shopee", "bán-hàng"],
        "prompt": (
            "Authentic everyday smartphone feedback photo taken casually at a slightly elevated angle on a clean wooden home table, "
            "showing the hero product sitting next to its opened protective carton and everyday household object for honest size reference, "
            "soft natural indoor daylight, believable genuine customer review appearance."
        ),
    },
    {
        "id": "tpl-rev-detail-closeup",
        "title": "Cận cảnh đường may, chất liệu & tem nhãn thật",
        "category": "review",
        "aspect": "4:5",
        "model_hint": "gpt-image-2",
        "tags": ["review", "close-up", "cận-cảnh", "detail", "fashion", "product"],
        "prompt": (
            "Ultra-sharp macro detail inspection photograph focusing tightly on craftsmanship, stitching weave, embossed metal hardware, "
            "and authentic brand label texture under soft directional window daylight, natural shallow depth of field, "
            "honest high-resolution quality proof shot ideal for fashion and luxury accessory reviews."
        ),
    },
    {
        "id": "tpl-rev-compare-two",
        "title": "So sánh 2 sản phẩm cạnh nhau dễ chọn mua",
        "category": "review",
        "aspect": "4:5",
        "model_hint": "gpt-image-2",
        "tags": ["review", "so-sánh", "comparison", "affiliate", "ugc"],
        "prompt": (
            "Balanced side-by-side comparison review photograph placing two items evenly spaced on a calm matte light-grey stone counter, "
            "consistent front-facing daylight showing accurate relative scale, packaging differences, and shape silhouette, "
            "clean headroom above each item ready for Vietnamese label tags ('A' vs 'B') and quick verdict badge."
        ),
    },
)


def _validate_source_url(raw: str, *, kind: str) -> str:
    cleaned = raw.strip()
    if kind == "builtin":
        return ""
    if not cleaned:
        raise ValueError("Source URL is required.")
    parsed = urlsplit(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Source URL must be a valid http(s) URL without embedded credentials.")
    if kind == "prompthub_public":
        if (
            parsed.scheme != "https"
            or parsed.hostname.lower() != "prompthub.xin"
            or parsed.port is not None
            or parsed.path != "/api/prompts/public"
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("PromptHub public sources must use https://prompthub.xin/api/prompts/public.")
        return "https://prompthub.xin/api/prompts/public"
    return cleaned


def _resolve_repo_asset_url(rel_path: str, source_url: str) -> str:
    cleaned = rel_path.strip().lstrip("./")
    if not cleaned or ".." in cleaned.split("/") or cleaned.startswith(("/", "\\")):
        return ""
    parsed = urlsplit(source_url.strip())
    if parsed.scheme != "https" or parsed.hostname != "raw.githubusercontent.com":
        return ""
    parts = [p for p in parsed.path.split("/") if p]
    if len(parts) < 4:
        return ""
    owner, repo, branch = parts[0], parts[1], parts[2]
    return f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{cleaned}"


def _clean_title(raw: str) -> str:
    text = _KEYCAP_PREFIX_RE.sub("", str(raw or "")).strip()
    text = " ".join(text.split())
    return text[:96] or "Mẫu prompt"


def _infer_category(text: str, explicit: str = "", topic: str = "") -> str:
    topic_key = (topic or "").strip().lower()
    if topic_key in MUSE_TOPIC_CATEGORIES:
        return MUSE_TOPIC_CATEGORIES[topic_key]
    raw = (explicit or "").strip().lower()
    if raw in VALID_CATEGORIES:
        return raw
    if "portrait" in raw:
        return "editorial"
    if "infographic" in raw:
        return "poster"
    if "vlog" in raw or "selfie" in raw or "pov" in raw or "dance" in raw:
        return "vlog"
    low = f"{raw} {topic_key} {text}".lower()
    if any(k in low for k in ("selfie", "vlog", "pov", "dance", "outfit change", "transition")):
        return "vlog"
    if any(k in low for k in ("poster", "billboard", "banner", "campaign", "flyer", "infographic", "ad ")):
        return "poster"
    if any(k in low for k in ("3d", "isometric", "clay", "render", "octane", "blender", "diorama")):
        return "3d"
    if any(k in low for k in ("typography", "sign", "magazine", "cover", "logo", "text", "lettering")):
        return "typography"
    if any(k in low for k in ("carousel", "ugc", "unboxing", "review", "tiktok", "instagram", "facebook", "social")):
        return "social"
    if any(k in low for k in ("portrait", "fashion", "lookbook", "editorial", "lifestyle", "street", "model")):
        return "editorial"
    if any(k in low for k in ("product", "bottle", "shoe", "sneaker", "cosmetic", "skincare", "food", "coffee", "flatlay")):
        return "product"
    return "general"


def _aspect_from_dims(width: Any, height: Any) -> str:
    try:
        w, h = float(width), float(height)
    except (TypeError, ValueError):
        return "auto"
    if w <= 0 or h <= 0:
        return "auto"
    ratio = w / h
    candidates = [
        ("1:1", 1.0),
        ("4:5", 0.8),
        ("3:4", 0.75),
        ("2:3", 2 / 3),
        ("9:16", 9 / 16),
        ("4:3", 4 / 3),
        ("3:2", 1.5),
        ("16:9", 16 / 9),
    ]
    best = min(candidates, key=lambda item: abs(item[1] - ratio))
    return best[0]


def _normalize_aspect(raw: Any, width: Any = None, height: Any = None) -> str:
    text = str(raw or "").strip().lower()
    if text in VALID_ASPECTS:
        return text
    return _aspect_from_dims(width, height)


def _normalize_tags(*sources: Any) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in sources:
        candidates: list[str] = []
        if isinstance(raw, list):
            candidates = [str(t).strip()[:32] for t in raw if str(t).strip()]
        elif isinstance(raw, str) and raw.strip():
            candidates = [part.strip()[:32] for part in raw.split(",") if part.strip()]
        for tag in candidates:
            low = tag.lower()
            if low in seen:
                continue
            seen.add(low)
            out.append(tag)
            if len(out) >= 8:
                return out
    return out


def _pick_url(value: Any, source_url: str = "") -> str:
    if isinstance(value, list):
        for entry in value:
            picked = _pick_url(entry, source_url)
            if picked:
                return picked
        return ""
    if isinstance(value, dict):
        return _pick_url(value.get("url") or value.get("src"), source_url)
    text = str(value or "").strip()
    if not text:
        return ""
    if text.startswith(("http://", "https://")):
        return text[:1024]
    if source_url:
        return _resolve_repo_asset_url(text, source_url)[:1024]
    return ""


def _ascii_rich_score(text: str) -> int:
    if len(text) < 40:
        return 0
    ascii_letters = sum(1 for ch in text[:400] if ("a" <= ch <= "z") or ("A" <= ch <= "Z"))
    return 1 if ascii_letters >= 20 else 0


def _extract_prompt_item(obj: Any, *, source_url: str = "") -> dict[str, Any] | None:
    if not isinstance(obj, dict):
        return None
    raw_prompt = (
        obj.get("promptEn")
        or obj.get("prompt_text")
        or obj.get("prompt")
        or obj.get("promptZh")
        or obj.get("text")
        or obj.get("content")
        or obj.get("positive")
        or obj.get("positive_prompt")
        or obj.get("description")
    )
    if isinstance(raw_prompt, dict):
        raw_prompt = json.dumps(raw_prompt, ensure_ascii=False)
    prompt = str(raw_prompt or "").strip()
    if len(prompt) < 8:
        return None

    title_raw = (
        obj.get("titleEn")
        or obj.get("title")
        or obj.get("name")
        or obj.get("titleZh")
        or obj.get("slug")
        or obj.get("id")
        or prompt.splitlines()[0]
    )
    title = _clean_title(str(title_raw))
    negative = str(obj.get("negative") or obj.get("negativePrompt") or obj.get("negative_prompt") or "").strip()[:2000]

    preview_url = ""
    for key in (
        "preview_url",
        "previewUrl",
        "coverUrl",
        "coverImage",
        "cover_image_url",
        "image_url",
        "imageUrl",
        "image",
        "thumbnail",
        "thumb",
        "cover",
        "example_image_urls",
        "images",
        "localThumb",
        "localCover",
    ):
        candidate = _pick_url(obj.get(key), source_url)
        if candidate:
            preview_url = candidate
            break

    raw_kind = str(obj.get("kind") or obj.get("mediaType") or obj.get("media_type") or "").strip().lower()
    media_url = ""
    for key in ("resultUrl", "videoUrl", "video_url", "media_url", "mediaUrl"):
        val = str(obj.get(key) or "").strip()
        if val.startswith(("http://", "https://")):
            media_url = val[:1024]
            break
    media_type = "video" if (raw_kind == "video" or media_url.lower().endswith((".mp4", ".webm"))) else "image"

    topic = str(obj.get("topicSlug") or obj.get("topic") or "").strip().lower()[:64]
    external_url = ""
    for key in ("urlEn", "canonical_url", "source_url", "sourceUrl", "url"):
        val = str(obj.get(key) or "").strip()
        if val.startswith(("http://", "https://")):
            external_url = val[:1024]
            break

    raw_model = obj.get("modelName") or obj.get("model_hint") or obj.get("modelHint") or obj.get("model") or obj.get("baseModel")
    if not raw_model and isinstance(obj.get("models"), list) and obj["models"]:
        raw_model = obj["models"][0]
    model_hint = str(raw_model or "").strip()[:64]

    raw_cat = obj.get("category") or obj.get("type") or ""
    if not raw_cat and isinstance(obj.get("categories"), list) and obj["categories"]:
        raw_cat = " ".join(str(c) for c in obj["categories"][:3])
    category = _infer_category(f"{title} {prompt[:160]}", str(raw_cat), topic)
    tags = _normalize_tags(obj.get("tagsEn"), obj.get("tags"), obj.get("keywords"))
    aspect = _normalize_aspect(obj.get("aspect") or obj.get("aspectRatio") or obj.get("ratio"), obj.get("width"), obj.get("height"))
    return {
        "title": title,
        "prompt": prompt[:8000],
        "negative": negative,
        "category": category,
        "tags": tags,
        "aspect": aspect,
        "preview_url": preview_url,
        "model_hint": model_hint,
        "media_type": media_type,
        "media_url": media_url,
        "topic": topic,
        "external_url": external_url,
    }


def parse_json_or_jsonl_prompts(raw_text: str, *, limit: int = 180, source_url: str = "") -> list[dict[str, Any]]:
    """Parse JSON arrays, wrapper objects, Hugging Face rows, or JSONL feeds into normalized visual prompt entries."""
    stripped = raw_text.strip()
    if not stripped:
        return []
    records: list[Any] = []
    try:
        parsed = json.loads(stripped)
        if isinstance(parsed, list):
            records = parsed
        elif isinstance(parsed, dict):
            if isinstance(parsed.get("rows"), list):
                records = [entry.get("row") if isinstance(entry, dict) and "row" in entry else entry for entry in parsed["rows"]]
            else:
                for key in ("prompts", "items", "data", "results", "templates"):
                    if isinstance(parsed.get(key), list):
                        records = parsed[key]
                        break
                if not records:
                    records = [parsed]
    except json.JSONDecodeError:
        for line in stripped.splitlines():
            line = line.strip()
            if not line or not line.startswith("{"):
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue

    candidates: list[tuple[int, int, int, dict[str, Any]]] = []
    seen: set[str] = set()
    for idx, rec in enumerate(records[:2500]):
        item = _extract_prompt_item(rec, source_url=source_url)
        if not item:
            continue
        fp = item["prompt"][:240].lower()
        if fp in seen:
            continue
        seen.add(fp)
        has_preview = 1 if item["preview_url"] else 0
        ascii_rich = _ascii_rich_score(item["prompt"])
        candidates.append((has_preview, ascii_rich, -idx, item))

    candidates.sort(key=lambda row: (row[0], row[1], row[2]), reverse=True)
    return [row[3] for row in candidates[:limit]]


def parse_civitai_images(payload: Any, *, limit: int = 60) -> list[dict[str, Any]]:
    """Extract SFW prompts and resized preview URLs from Civitai public /api/v1/images responses."""
    items = payload.get("items") if isinstance(payload, dict) else payload if isinstance(payload, list) else []
    if not isinstance(items, list):
        return []
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry in items:
        if not isinstance(entry, dict):
            continue
        nsfw = entry.get("nsfw")
        nsfw_level = entry.get("nsfwLevel")
        if nsfw is True or (isinstance(nsfw_level, int) and nsfw_level > 1):
            continue
        meta = entry.get("meta")
        if not isinstance(meta, dict):
            continue
        prompt = str(meta.get("prompt") or "").strip()
        if len(prompt) < 12:
            continue
        fp = prompt[:240].lower()
        if fp in seen:
            continue
        seen.add(fp)
        preview = str(entry.get("url") or "").strip()
        if preview and not preview.startswith(("http://", "https://")):
            preview = ""
        elif "/original=true/" in preview:
            preview = preview.replace("/original=true/", "/width=520/")
        model_label = str(meta.get("Model") or entry.get("baseModel") or "Civitai").strip()[:64]
        title_line = " ".join(prompt.replace("<", " ").replace(">", " ").split())
        title = (title_line[:72] + "…") if len(title_line) > 72 else title_line
        img_id = entry.get("id")
        ext_url = f"https://civitai.com/images/{img_id}" if img_id else ""
        out.append(
            {
                "title": title,
                "prompt": prompt[:8000],
                "negative": str(meta.get("negativePrompt") or "").strip()[:2000],
                "category": _infer_category(prompt[:200]),
                "tags": _normalize_tags(["civitai", model_label]),
                "aspect": _aspect_from_dims(entry.get("width"), entry.get("height")),
                "preview_url": preview[:1024],
                "model_hint": model_label,
                "media_type": "image",
                "media_url": "",
                "topic": "",
                "external_url": ext_url,
            }
        )
        if len(out) >= limit:
            break
    return out


def _prompthub_thumbnail(raw: Any) -> str:
    candidate = str(raw or "").strip()
    try:
        parsed = urlsplit(candidate)
    except ValueError:
        return ""
    if parsed.scheme == "https" and parsed.hostname == "static.prompthub.xin" and parsed.path.startswith("/uploads/prompts/"):
        return candidate[:1024]
    return ""


def parse_prompthub_public(payload: Any, *, limit: int = 60) -> list[dict[str, Any]]:
    """Normalize public, published PromptHub.xin image posts with attribution and upstream thumbnails."""
    if not isinstance(payload, dict) or payload.get("success") is not True:
        return []
    raw_items = payload.get("data")
    if not isinstance(raw_items, list):
        return []

    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry in raw_items:
        if not isinstance(entry, dict):
            continue
        if str(entry.get("type") or "").lower() != "image":
            continue
        if entry.get("isPrivate") in (True, 1) or str(entry.get("status") or "published").lower() != "published":
            continue
        if entry.get("nsfw") is True or entry.get("isNsfw") is True:
            continue
        nsfw_level = entry.get("nsfwLevel")
        if isinstance(nsfw_level, int) and nsfw_level > 1:
            continue

        prompt = str(entry.get("content") or entry.get("prompt") or "").strip()
        prompt_key = prompt[:240].lower()
        if len(prompt) < 8 or prompt_key in seen:
            continue

        preview = ""
        images = entry.get("images")
        if isinstance(images, list):
            for image in images:
                if not isinstance(image, dict):
                    continue
                for key in ("thumb", "url"):
                    preview = _prompthub_thumbnail(image.get(key))
                    if preview:
                        break
                if preview:
                    break
        if not preview:
            preview = _prompthub_thumbnail(entry.get("featured_image"))
        if not preview:
            continue

        prompt_id = str(entry.get("id") or "").strip()
        if not prompt_id:
            continue
        title = _clean_title(str(entry.get("title") or prompt.splitlines()[0]))
        source_category = str(entry.get("category") or entry.get("categoryDisplayName") or "")
        tags = _normalize_tags(entry.get("tags"), ["prompthub.xin"])
        author = str(entry.get("authorUsername") or entry.get("authorName") or "").strip()
        if author:
            tags = _normalize_tags(tags, [f"by {author}"])
        first_image = images[0] if isinstance(images, list) and images and isinstance(images[0], dict) else {}
        out.append(
            {
                "title": title,
                "prompt": prompt[:8000],
                "negative": "",
                "category": _infer_category(f"{title} {prompt[:160]}", source_category),
                "tags": tags,
                "aspect": _normalize_aspect(None, first_image.get("width"), first_image.get("height")),
                "preview_url": preview,
                "model_hint": "PromptHub.xin",
                "media_type": "image",
                "media_url": "",
                "topic": "",
                "external_url": f"https://prompthub.xin/en/prompts/{quote(prompt_id, safe='')}",
            }
        )
        seen.add(prompt_key)
        if len(out) >= max(1, min(limit, 60)):
            break
    return out


def parse_mcp_tool_output(result: Any, *, limit: int = 60) -> list[dict[str, Any]]:
    """Extract normalized prompts from MCP tools/call result content blocks."""
    if not isinstance(result, dict):
        return []
    blocks = result.get("content")
    if not isinstance(blocks, list):
        return []
    out: list[dict[str, Any]] = []
    for block in blocks:
        if not isinstance(block, dict):
            continue
        text = str(block.get("text") or "").strip()
        if not text:
            continue
        parsed = parse_json_or_jsonl_prompts(text, limit=limit)
        if parsed:
            out.extend(parsed)
        elif len(text) >= 24:
            for chunk in re.split(r"\n{2,}", text):
                cleaned = chunk.strip()
                if len(cleaned) >= 24:
                    out.append(
                        {
                            "title": " ".join(cleaned.split())[:72],
                            "prompt": cleaned[:8000],
                            "negative": "",
                            "category": _infer_category(cleaned[:180]),
                            "tags": ["mcp"],
                            "aspect": "auto",
                            "preview_url": "",
                            "model_hint": "mcp",
                            "media_type": "image",
                            "media_url": "",
                            "topic": "",
                            "external_url": "",
                        }
                    )
        if len(out) >= limit:
            break
    return out[:limit]


def _source_json(row: dict[str, Any]) -> dict[str, Any]:
    raw_cfg = json.loads(row.get("config_json") or "{}") if isinstance(row.get("config_json"), str) else {}
    cfg = raw_cfg if isinstance(raw_cfg, dict) else {}
    has_token = bool(str(cfg.get("token") or cfg.get("apiKey") or "").strip())
    return {
        "id": row["id"],
        "name": row["name"],
        "kind": row["kind"],
        "url": row["url"],
        "enabled": bool(row["enabled"]),
        "hasToken": has_token,
        "defaultTool": str(cfg.get("tool") or ""),
        "defaultQuery": str(cfg.get("query") or ""),
        "lastSyncedAt": row.get("last_synced_at"),
        "lastError": row.get("last_error"),
        "itemCount": int(row.get("item_count") or 0),
        "createdAt": row["created_at"],
    }


def _row_collections(row: dict[str, Any]) -> list[str]:
    category = str(row.get("category") or "").strip().lower()
    topic = str(row.get("topic") or "").strip().lower()
    tags_raw = str(row.get("tags_json") or "")
    haystack = f"{row.get('title') or ''} {category} {topic} {tags_raw} {row.get('prompt') or ''}".lower()
    matched: list[str] = []
    for spec in COLLECTION_SPECS:
        if category in spec["categories"] or (topic and topic in spec["topics"]) or any(kw in haystack for kw in spec["keywords"]):
            matched.append(spec["key"])
    return matched


def _matches_collection(row: dict[str, Any], collection: str) -> bool:
    key = collection.strip().lower()
    if key not in COLLECTION_KEYS:
        return True
    return key in _row_collections(row)


def _template_json(row: dict[str, Any], source_names: dict[str, str]) -> dict[str, Any]:
    raw_tags = json.loads(row.get("tags_json") or "[]") if isinstance(row.get("tags_json"), str) else []
    tags = [str(t) for t in raw_tags] if isinstance(raw_tags, list) else []
    media_type = "video" if str(row.get("media_type") or "") == "video" else "image"
    return {
        "id": row["id"],
        "sourceId": row["source_id"],
        "sourceName": source_names.get(row["source_id"], row["source_id"]),
        "title": row["title"],
        "prompt": row["prompt"],
        "negative": row["negative"],
        "category": row["category"],
        "tags": tags,
        "aspect": row["aspect"],
        "previewUrl": row["preview_url"],
        "modelHint": row["model_hint"],
        "mediaType": media_type,
        "mediaUrl": str(row.get("media_url") or ""),
        "topic": str(row.get("topic") or ""),
        "externalUrl": str(row.get("external_url") or ""),
        "collections": _row_collections(row),
        "favorite": bool(row["favorite"]),
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


def get_sync_settings() -> dict[str, Any]:
    raw = db.get_setting("promptHubSync")
    data = raw if isinstance(raw, dict) else {}
    raw_interval = data.get("intervalHours", DEFAULT_SYNC_INTERVAL_HOURS)
    try:
        interval = max(1, min(168, int(raw_interval)))
    except (TypeError, ValueError):
        interval = DEFAULT_SYNC_INTERVAL_HOURS
    last_sync = data.get("lastAutoSyncAt")
    return {
        "autoSync": bool(data.get("autoSync", True)),
        "intervalHours": interval,
        "lastAutoSyncAt": float(last_sync) if isinstance(last_sync, (int, float)) else None,
        "lastSummary": data.get("lastSummary") if isinstance(data.get("lastSummary"), dict) else None,
    }


def update_sync_settings(*, auto_sync: bool | None = None, interval_hours: int | None = None) -> dict[str, Any]:
    current = get_sync_settings()
    if auto_sync is not None:
        current["autoSync"] = bool(auto_sync)
    if interval_hours is not None:
        current["intervalHours"] = max(1, min(168, int(interval_hours)))
    db.set_setting("promptHubSync", current)
    return current


def ensure_defaults() -> None:
    """Idempotently seed default Prompt Hub sources, migrate Civitai withMeta URL, and seed built-in starter templates."""
    now = time.time()
    for src in DEFAULT_SOURCES:
        db.execute(
            "INSERT OR IGNORE INTO prompt_sources(id, name, kind, url, config_json, enabled, created_at) VALUES(?, ?, ?, ?, '{}', 1, ?)",
            (src["id"], src["name"], src["kind"], src["url"], now),
        )
    db.execute(
        "UPDATE prompt_sources SET url = ? WHERE id = 'civitai-public' AND url = ?",
        (NEW_CIVITAI_URL, OLD_CIVITAI_URL),
    )
    for tpl in BUILTIN_TEMPLATES:
        db.execute(
            "INSERT OR IGNORE INTO prompt_templates("
            "id, source_id, title, prompt, negative, category, tags_json, aspect, preview_url, model_hint, "
            "media_type, media_url, topic, external_url, favorite, created_at, updated_at"
            ") VALUES(?, 'builtin', ?, ?, '', ?, ?, ?, ?, ?, ?, '', ?, '', 0, ?, ?)",
            (
                tpl["id"],
                tpl["title"],
                tpl["prompt"],
                tpl["category"],
                json.dumps(tpl["tags"], ensure_ascii=False),
                tpl["aspect"],
                tpl.get("preview_url", ""),
                tpl["model_hint"],
                tpl.get("media_type", "image"),
                tpl.get("topic", ""),
                now,
                now,
            ),
        )
    builtin_count = db.one("SELECT COUNT(*) AS n FROM prompt_templates WHERE source_id = 'builtin'")
    db.execute("UPDATE prompt_sources SET item_count = ? WHERE id = 'builtin'", (int((builtin_count or {}).get("n") or 0),))
    if db.get_setting("promptHubSync") is None:
        db.set_setting(
            "promptHubSync",
            {
                "autoSync": True,
                "intervalHours": DEFAULT_SYNC_INTERVAL_HOURS,
                "lastAutoSyncAt": None,
                "lastSummary": None,
            },
        )


def list_sources() -> list[dict[str, Any]]:
    ensure_defaults()
    rows = db.all_rows("SELECT * FROM prompt_sources ORDER BY CASE WHEN id = 'builtin' THEN 0 ELSE 1 END, created_at ASC")
    return [_source_json(r) for r in rows]


def add_source(*, name: str, kind: str, url: str, config: dict[str, Any] | None = None) -> dict[str, Any]:
    ensure_defaults()
    clean_kind = kind.strip().lower()
    if clean_kind not in VALID_SOURCE_KINDS or clean_kind == "builtin":
        raise ValueError("Unsupported source kind.")
    clean_name = name.strip()[:120]
    if not clean_name:
        raise ValueError("Source name is required.")
    clean_url = _validate_source_url(url, kind=clean_kind)
    safe_cfg: dict[str, Any] = {}
    if isinstance(config, dict):
        for k in ("token", "tool", "query"):
            val = str(config.get(k) or "").strip()
            if val:
                safe_cfg[k] = val[:1024]
    src_id = f"src-{db.new_id()}"
    now = time.time()
    db.execute(
        "INSERT INTO prompt_sources(id, name, kind, url, config_json, enabled, item_count, created_at) VALUES(?, ?, ?, ?, ?, 1, 0, ?)",
        (src_id, clean_name, clean_kind, clean_url, json.dumps(safe_cfg), now),
    )
    row = db.one("SELECT * FROM prompt_sources WHERE id = ?", (src_id,))
    if row is None:
        raise RuntimeError("Failed to read saved prompt source.")
    return _source_json(row)


def delete_source(source_id: str) -> None:
    if source_id == "builtin":
        raise ValueError("Built-in source cannot be deleted.")
    existing = db.one("SELECT id FROM prompt_sources WHERE id = ?", (source_id,))
    if not existing:
        raise KeyError("Source not found")
    db.execute("DELETE FROM prompt_templates WHERE source_id = ? AND favorite = 0", (source_id,))
    db.execute("DELETE FROM prompt_sources WHERE id = ?", (source_id,))


def list_prompts(
    *,
    q: str = "",
    category: str = "",
    topic: str = "",
    collection: str = "",
    media_type: str = "",
    source_id: str = "",
    favorite_only: bool = False,
    has_image: bool = False,
    limit: int = 180,
) -> dict[str, Any]:
    ensure_defaults()
    clauses: list[str] = []
    params: list[Any] = []
    if favorite_only:
        clauses.append("favorite = 1")
    if category and category != "all":
        clauses.append("category = ?")
        params.append(category)
    if topic and topic != "all":
        clauses.append("topic = ?")
        params.append(topic.strip().lower())
    if media_type in ("image", "video"):
        clauses.append("media_type = ?")
        params.append(media_type)
    if has_image:
        clauses.append("preview_url != ''")
    if source_id:
        clauses.append("source_id = ?")
        params.append(source_id)
    if q.strip():
        like = f"%{q.strip()}%"
        clauses.append("(title LIKE ? OR prompt LIKE ? OR tags_json LIKE ? OR topic LIKE ?)")
        params.extend([like, like, like, like])
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    bounded = max(1, min(limit, 400))

    col_key = collection.strip().lower()
    if col_key in COLLECTION_KEYS:
        base_rows = db.all_rows(f"SELECT * FROM prompt_templates {where}", tuple(params))
        matched = [r for r in base_rows if _matches_collection(r, col_key)]
        matched.sort(
            key=lambda r: (
                0 if r.get("favorite") else 1,
                0 if r.get("category") == col_key else (1 if (r.get("source_id") in ("builtin", "user") and not has_image) else 2),
                0 if r.get("preview_url") else 1,
                -float(r.get("updated_at") or 0),
            )
        )
        total_count = len(matched)
        rows = matched[:bounded]
    else:
        rows = db.all_rows(
            f"SELECT * FROM prompt_templates {where} "
            "ORDER BY favorite DESC, CASE WHEN preview_url != '' THEN 0 ELSE 1 END ASC, updated_at DESC LIMIT ?",
            (*params, bounded),
        )
        total_row = db.one(f"SELECT COUNT(*) AS n FROM prompt_templates {where}", tuple(params))
        total_count = int((total_row or {}).get("n") or 0)

    count_where = "WHERE media_type = ?" if media_type in ("image", "video") else ""
    count_params = (media_type,) if media_type in ("image", "video") else ()
    scope_rows = db.all_rows(
        f"SELECT category, topic, title, tags_json, prompt FROM prompt_templates {count_where}",
        count_params,
    )
    col_counts: dict[str, int] = {spec["key"]: 0 for spec in COLLECTION_SPECS}
    for srow in scope_rows:
        for matched_key in _row_collections(srow):
            col_counts[matched_key] += 1
    collections = [{"key": spec["key"], "label": spec["label"], "count": col_counts[spec["key"]]} for spec in COLLECTION_SPECS]

    visual_row = db.one("SELECT COUNT(*) AS n FROM prompt_templates WHERE preview_url != ''")
    sources = db.all_rows("SELECT id, name FROM prompt_sources")
    source_names = {r["id"]: r["name"] for r in sources}
    source_names.setdefault("user", "Của tôi")
    cat_rows = db.all_rows("SELECT DISTINCT category FROM prompt_templates ORDER BY category ASC")
    topic_rows = db.all_rows(
        "SELECT topic, COUNT(*) AS n FROM prompt_templates WHERE topic != '' GROUP BY topic ORDER BY n DESC, topic ASC"
    )
    return {
        "items": [_template_json(r, source_names) for r in rows],
        "categories": [r["category"] for r in cat_rows if r.get("category")],
        "topics": [{"slug": str(r["topic"]), "count": int(r["n"])} for r in topic_rows],
        "collections": collections,
        "total": total_count,
        "visualTotal": int((visual_row or {}).get("n") or 0),
        "sync": get_sync_settings(),
    }


def create_prompt(
    *,
    title: str,
    prompt: str,
    negative: str = "",
    category: str = "custom",
    tags: list[str] | None = None,
    aspect: str = "auto",
    preview_url: str = "",
    model_hint: str = "",
    media_type: str = "image",
    media_url: str = "",
    topic: str = "",
    external_url: str = "",
    source_id: str = "user",
    favorite: bool = True,
) -> dict[str, Any]:
    ensure_defaults()
    clean_prompt = prompt.strip()
    if not clean_prompt:
        raise ValueError("Prompt text is required.")
    clean_title = _clean_title(title) if title.strip() else _clean_title(clean_prompt.splitlines()[0][:64])
    clean_topic = topic.strip().lower()[:64]
    clean_cat = _infer_category(f"{clean_title} {clean_prompt[:120]}", category, clean_topic)
    clean_aspect = _normalize_aspect(aspect)
    clean_preview = preview_url.strip()
    if clean_preview and not clean_preview.startswith(("http://", "https://")):
        clean_preview = ""
    clean_media_url = media_url.strip()
    if clean_media_url and not clean_media_url.startswith(("http://", "https://")):
        clean_media_url = ""
    clean_media_type = "video" if media_type == "video" else "image"
    clean_external_url = external_url.strip()
    if clean_external_url and not clean_external_url.startswith(("http://", "https://")):
        clean_external_url = ""
    tpl_id = f"tpl-{db.new_id()}"
    now = time.time()
    db.execute(
        "INSERT INTO prompt_templates("
        "id, source_id, title, prompt, negative, category, tags_json, aspect, preview_url, model_hint, "
        "media_type, media_url, topic, external_url, favorite, created_at, updated_at"
        ") VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            tpl_id,
            source_id,
            clean_title,
            clean_prompt[:8000],
            negative.strip()[:2000],
            clean_cat,
            json.dumps(_normalize_tags(tags or []), ensure_ascii=False),
            clean_aspect,
            clean_preview[:1024],
            model_hint.strip()[:64],
            clean_media_type,
            clean_media_url[:1024],
            clean_topic,
            clean_external_url[:1024],
            int(bool(favorite)),
            now,
            now,
        ),
    )
    row = db.one("SELECT * FROM prompt_templates WHERE id = ?", (tpl_id,))
    if row is None:
        raise RuntimeError("Failed to read saved prompt template.")
    sources = {r["id"]: r["name"] for r in db.all_rows("SELECT id, name FROM prompt_sources")}
    sources.setdefault("user", "Của tôi")
    return _template_json(row, sources)


def update_prompt(prompt_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    row = db.one("SELECT * FROM prompt_templates WHERE id = ?", (prompt_id,))
    if not row:
        raise KeyError("Prompt template not found")
    updates: dict[str, Any] = {"updated_at": time.time()}
    if "title" in patch and patch["title"] is not None:
        updates["title"] = " ".join(str(patch["title"]).split())[:100] or row["title"]
    if "prompt" in patch and patch["prompt"] is not None:
        text = str(patch["prompt"]).strip()
        if text:
            updates["prompt"] = text[:8000]
    if "negative" in patch and patch["negative"] is not None:
        updates["negative"] = str(patch["negative"]).strip()[:2000]
    if "category" in patch and patch["category"] is not None:
        updates["category"] = _infer_category("", str(patch["category"]))
    if "tags" in patch and patch["tags"] is not None:
        updates["tags_json"] = json.dumps(_normalize_tags(patch["tags"]), ensure_ascii=False)
    if "aspect" in patch and patch["aspect"] is not None:
        updates["aspect"] = _normalize_aspect(patch["aspect"])
    if "favorite" in patch and patch["favorite"] is not None:
        updates["favorite"] = int(bool(patch["favorite"]))
    cols = ", ".join(f"{k} = ?" for k in updates)
    db.execute(f"UPDATE prompt_templates SET {cols} WHERE id = ?", (*updates.values(), prompt_id))
    updated = db.one("SELECT * FROM prompt_templates WHERE id = ?", (prompt_id,))
    if updated is None:
        raise RuntimeError("Failed to read updated prompt template.")
    sources = {r["id"]: r["name"] for r in db.all_rows("SELECT id, name FROM prompt_sources")}
    sources.setdefault("user", "Của tôi")
    return _template_json(updated, sources)


def delete_prompt(prompt_id: str) -> None:
    row = db.one("SELECT id FROM prompt_templates WHERE id = ?", (prompt_id,))
    if not row:
        raise KeyError("Prompt template not found")
    db.execute("DELETE FROM prompt_templates WHERE id = ?", (prompt_id,))


def build_remix_input(template_prompt: str, instruction: str, aspect: str = "auto") -> str:
    parts = [f"RAW PROMPT TEMPLATE:\n{template_prompt.strip()}"]
    if instruction.strip():
        parts.append(f"USER CUSTOMIZATION REQUEST:\n{instruction.strip()}")
    if aspect and aspect != "auto":
        parts.append(f"TARGET ASPECT RATIO: {aspect}")
    return "\n\n".join(parts)


async def _read_bounded_text(url: str, *, headers: dict[str, str] | None = None) -> str:
    timeout = aiohttp.ClientTimeout(total=FETCH_TIMEOUT_SECONDS, sock_connect=12)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.get(url, headers=headers, allow_redirects=True) as resp:
            if not 200 <= resp.status < 300:
                raise RuntimeError(f"HTTP {resp.status} when fetching {url}")
            chunks: list[bytes] = []
            total = 0
            async for chunk in resp.content.iter_chunked(128 * 1024):
                total += len(chunk)
                if total > MAX_FETCH_BYTES:
                    break
                chunks.append(chunk)
            return b"".join(chunks).decode("utf-8", errors="replace")


def _parse_rpc_body(raw_text: str, content_type: str) -> dict[str, Any]:
    if "text/event-stream" in content_type.lower() or raw_text.lstrip().startswith("event:") or raw_text.lstrip().startswith("data:"):
        last_obj: dict[str, Any] = {}
        for line in raw_text.splitlines():
            if line.startswith("data:"):
                payload = line[5:].strip()
                if payload and payload != "[DONE]":
                    try:
                        parsed = json.loads(payload)
                        if isinstance(parsed, dict):
                            last_obj = parsed
                    except json.JSONDecodeError:
                        continue
        return last_obj
    parsed = json.loads(raw_text)
    return parsed if isinstance(parsed, dict) else {}


async def _mcp_rpc(url: str, method: str, params: dict[str, Any] | None = None, *, token: str = "") -> dict[str, Any]:
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    if token.strip():
        headers["Authorization"] = f"Bearer {token.strip()}"
    payload: dict[str, Any] = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
    timeout = aiohttp.ClientTimeout(total=FETCH_TIMEOUT_SECONDS, sock_connect=12)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.post(url, headers=headers, json=payload) as resp:
            raw = await resp.text()
            if not 200 <= resp.status < 300:
                raise RuntimeError(f"MCP HTTP {resp.status}: {raw[:200]}")
            data = _parse_rpc_body(raw, resp.headers.get("Content-Type", ""))
            if data.get("error"):
                err = data["error"]
                msg = err.get("message") if isinstance(err, dict) else str(err)
                raise RuntimeError(f"MCP error: {msg}")
            result = data.get("result")
            return result if isinstance(result, dict) else {}


async def mcp_list_tools(url: str, *, token: str = "") -> list[dict[str, Any]]:
    clean_url = _validate_source_url(url, kind="mcp")
    try:
        await _mcp_rpc(
            clean_url,
            "initialize",
            {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "wiseai-studio", "version": "1.0.0"},
            },
            token=token,
        )
    except Exception as init_err:
        log.debug("MCP initialize skipped/failed for %s: %s", clean_url, init_err)
    result = await _mcp_rpc(clean_url, "tools/list", {}, token=token)
    raw_tools = result.get("tools")
    if not isinstance(raw_tools, list):
        return []
    out: list[dict[str, Any]] = []
    for t in raw_tools:
        if isinstance(t, dict) and t.get("name"):
            out.append(
                {
                    "name": str(t["name"]),
                    "description": str(t.get("description") or "")[:240],
                    "inputSchema": t.get("inputSchema") if isinstance(t.get("inputSchema"), dict) else {},
                }
            )
    return out


async def sync_source(
    source_id: str,
    *,
    query: str = "",
    tool_name: str = "",
    arguments: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ensure_defaults()
    row = db.one("SELECT * FROM prompt_sources WHERE id = ?", (source_id,))
    if not row:
        raise KeyError("Source not found")
    kind = str(row["kind"])
    if kind == "builtin":
        ensure_defaults()
        return {"source": _source_json(row), "imported": 0, "total": int(row.get("item_count") or 0)}

    cfg = json.loads(row.get("config_json") or "{}") if isinstance(row.get("config_json"), str) else {}
    token = str(cfg.get("token") or cfg.get("apiKey") or "").strip()
    url = str(row["url"])
    now = time.time()

    try:
        items: list[dict[str, Any]] = []
        if kind in ("github_json", "custom_json", "huggingface"):
            headers = {"Authorization": f"Bearer {token}"} if token else None
            raw_text = await _read_bounded_text(url, headers=headers)
            items = parse_json_or_jsonl_prompts(raw_text, limit=180, source_url=url)
        elif kind == "prompthub_public":
            target_url = _validate_source_url(url, kind=kind)
            headers = {"Accept": "application/json", "User-Agent": "WiseAI-Studio-PromptHub/1.0"}
            gallery_items: list[dict[str, Any]] = []
            seen_prompts: set[str] = set()
            for page in range(1, 4):
                if page > 1:
                    await asyncio.sleep(1.05)
                request_url = f"{target_url}?page={page}&limit=20&sortBy=downloads&type=image"
                raw_text = await _read_bounded_text(request_url, headers=headers)
                payload = json.loads(raw_text)
                if not isinstance(payload, dict) or payload.get("success") is not True:
                    message = payload.get("message") if isinstance(payload, dict) else "Invalid JSON response"
                    raise RuntimeError(f"PromptHub public API error: {str(message or 'request failed')[:180]}")
                page_items = parse_prompthub_public(payload, limit=20)
                for item in page_items:
                    fingerprint = item["prompt"][:240].lower()
                    if fingerprint not in seen_prompts:
                        seen_prompts.add(fingerprint)
                        gallery_items.append(item)
                pagination = payload.get("pagination")
                has_next = isinstance(pagination, dict) and bool(pagination.get("hasNext"))
                if not has_next:
                    break
            items = gallery_items
        elif kind == "civitai":
            target_url = url
            if "withmeta=" not in target_url.lower():
                sep = "&" if "?" in target_url else "?"
                target_url = f"{target_url}{sep}withMeta=true"
            if query.strip() and "query=" not in target_url.lower():
                sep = "&" if "?" in target_url else "?"
                target_url = f"{target_url}{sep}query={quote(query.strip())}"
            headers = {"Authorization": f"Bearer {token}"} if token else None
            collected: list[dict[str, Any]] = []
            seen_fp: set[str] = set()
            next_url: str | None = target_url
            for _ in range(3):
                if not next_url or len(collected) >= 30:
                    break
                raw_text = await _read_bounded_text(next_url, headers=headers)
                payload = json.loads(raw_text)
                for parsed_item in parse_civitai_images(payload, limit=60):
                    fp = parsed_item["prompt"][:240].lower()
                    if fp in seen_fp:
                        continue
                    seen_fp.add(fp)
                    collected.append(parsed_item)
                    if len(collected) >= 60:
                        break
                meta = payload.get("metadata") if isinstance(payload, dict) else None
                candidate_next = str(meta.get("nextPage") or "").strip() if isinstance(meta, dict) else ""
                next_url = candidate_next if candidate_next.startswith(("http://", "https://")) else None
            items = collected
        elif kind == "mcp":
            chosen_tool = (tool_name or str(cfg.get("tool") or "")).strip()
            if not chosen_tool:
                tools = await mcp_list_tools(url, token=token)
                preferred = next(
                    (t["name"] for t in tools if any(k in t["name"].lower() for k in ("prompt", "search", "image", "list"))),
                    tools[0]["name"] if tools else "",
                )
                chosen_tool = preferred
            if not chosen_tool:
                raise RuntimeError("No MCP tool available on this server.")
            args = dict(arguments or {})
            if query.strip() and "query" not in args:
                args["query"] = query.strip()
            rpc_res = await _mcp_rpc(url, "tools/call", {"name": chosen_tool, "arguments": args}, token=token)
            items = parse_mcp_tool_output(rpc_res, limit=60)
        else:
            raise RuntimeError(f"Unsupported source kind: {kind}")

        if not items:
            raise RuntimeError("Fetched source succeeded but returned 0 valid prompt entries.")

        # Replace non-favorite cached items for this source while keeping user favorites intact.
        db.execute("DELETE FROM prompt_templates WHERE source_id = ? AND favorite = 0", (source_id,))
        existing_fav_prompts = {
            str(r["prompt"])[:240].lower()
            for r in db.all_rows("SELECT prompt FROM prompt_templates WHERE source_id = ? AND favorite = 1", (source_id,))
        }
        inserted = 0
        for item in items:
            if item["prompt"][:240].lower() in existing_fav_prompts:
                continue
            db.execute(
                "INSERT INTO prompt_templates("
                "id, source_id, title, prompt, negative, category, tags_json, aspect, preview_url, model_hint, "
                "media_type, media_url, topic, external_url, favorite, created_at, updated_at"
                ") VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)",
                (
                    f"tpl-{db.new_id()}",
                    source_id,
                    item["title"],
                    item["prompt"],
                    item["negative"],
                    item["category"],
                    json.dumps(item["tags"], ensure_ascii=False),
                    item["aspect"],
                    item["preview_url"],
                    item["model_hint"],
                    item.get("media_type", "image"),
                    item.get("media_url", ""),
                    item.get("topic", ""),
                    item.get("external_url", ""),
                    now,
                    now,
                ),
            )
            inserted += 1

        total_row = db.one("SELECT COUNT(*) AS n FROM prompt_templates WHERE source_id = ?", (source_id,))
        total = int((total_row or {}).get("n") or 0)
        db.execute(
            "UPDATE prompt_sources SET last_synced_at = ?, last_error = NULL, item_count = ? WHERE id = ?",
            (now, total, source_id),
        )
        updated_src = db.one("SELECT * FROM prompt_sources WHERE id = ?", (source_id,))
        if updated_src is None:
            raise RuntimeError("Prompt source missing after sync.")
        return {"source": _source_json(updated_src), "imported": inserted, "total": total}
    except Exception as error:
        err_msg = str(error)[:260]
        if token:
            err_msg = err_msg.replace(token, "***")
        db.execute("UPDATE prompt_sources SET last_error = ? WHERE id = ?", (err_msg, source_id))
        raise RuntimeError(err_msg) from error


def should_auto_sync() -> bool:
    ensure_defaults()
    settings = get_sync_settings()
    if not settings["autoSync"]:
        return False
    visual_row = db.one("SELECT COUNT(*) AS n FROM prompt_templates WHERE preview_url != ''")
    if int((visual_row or {}).get("n") or 0) == 0:
        return True
    last_sync = settings["lastAutoSyncAt"]
    if last_sync is None:
        return True
    return (time.time() - float(last_sync)) >= float(settings["intervalHours"]) * 3600.0


async def sync_all_sources(*, reason: str = "manual") -> dict[str, Any]:
    ensure_defaults()
    async with _sync_lock:
        sources = list_sources()
        targets = [
            src
            for src in sources
            if src["enabled"]
            and (
                src["kind"] in ("github_json", "custom_json", "huggingface", "civitai", "prompthub_public")
                or (src["kind"] == "mcp" and bool(src.get("defaultTool")))
            )
        ]

        async def _run_one(src: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any] | Exception]:
            try:
                res = await sync_source(src["id"], query=str(src.get("defaultQuery") or ""))
                return src, res
            except Exception as err:
                return src, err

        results = await asyncio.gather(*(_run_one(src) for src in targets))
        ok_count = 0
        total_imported = 0
        errors: list[dict[str, str]] = []
        for src, outcome in results:
            if isinstance(outcome, Exception):
                errors.append({"sourceId": src["id"], "name": src["name"], "error": str(outcome)[:240]})
            else:
                ok_count += 1
                total_imported += int(outcome.get("imported") or 0)

        now = time.time()
        total_row = db.one("SELECT COUNT(*) AS n FROM prompt_templates")
        visual_row = db.one("SELECT COUNT(*) AS n FROM prompt_templates WHERE preview_url != ''")
        total_all = int((total_row or {}).get("n") or 0)
        visual_total = int((visual_row or {}).get("n") or 0)

        settings = get_sync_settings()
        settings["lastAutoSyncAt"] = now
        settings["lastSummary"] = {
            "reason": reason,
            "synced": ok_count,
            "imported": total_imported,
            "failed": len(errors),
        }
        db.set_setting("promptHubSync", settings)
        broker.publish(
            "prompts",
            {
                "type": "synced",
                "reason": reason,
                "imported": total_imported,
                "totalVisual": visual_total,
                "lastAutoSyncAt": now,
            },
        )
        return {
            "synced": ok_count,
            "imported": total_imported,
            "total": total_all,
            "visualTotal": visual_total,
            "errors": errors,
            "lastAutoSyncAt": now,
            "sources": list_sources(),
        }


async def _scheduler_loop() -> None:
    try:
        await asyncio.sleep(4)
        while True:
            try:
                if should_auto_sync():
                    log.info("Running Prompt Hub auto-sync...")
                    res = await sync_all_sources(reason="auto")
                    log.info(
                        "Prompt Hub auto-sync finished: synced=%s imported=%s visualTotal=%s errors=%s",
                        res["synced"],
                        res["imported"],
                        res["visualTotal"],
                        len(res["errors"]),
                    )
            except asyncio.CancelledError:
                raise
            except Exception as err:
                log.warning("Prompt Hub auto-sync failed: %s", err)
            await asyncio.sleep(900)
    except asyncio.CancelledError:
        return


def start_scheduler() -> None:
    global _scheduler_task
    if os.environ.get("PYTEST_CURRENT_TEST") or os.environ.get("STUDIO_DISABLE_AUTO_SYNC") == "1":
        return
    if _scheduler_task is not None and not _scheduler_task.done():
        return
    _scheduler_task = asyncio.create_task(_scheduler_loop())


async def stop_scheduler() -> None:
    global _scheduler_task
    if _scheduler_task is None:
        return
    _scheduler_task.cancel()
    try:
        await _scheduler_task
    except asyncio.CancelledError:
        pass
    _scheduler_task = None
