"""Starter workflows offered by New workflow."""

from collections.abc import Callable
from typing import Any

STEP = 340

DEFAULT_SOCIAL_FORMAT = (
    "Keep the user's original prompt structure, section layout, lighting, styling, and visual rules intact — "
    "give every slot a visibly distinct pose, camera angle, framing distance, and hand/product interaction:\n"
    "- Slot 1 (Hero Banner 16:9): wide horizontal composition with subject off-center and clean negative space for campaign copy.\n"
    "- Slot 2 (Hero Square 1:1): straight-on 3/4 portrait, confident direct gaze, holding product upright near chest.\n"
    "- Slot 3 (Beauty Close-Up 1:1): tight close-up focusing on KOL face and product held near cheek/jawline to showcase texture and label detail.\n"
    "- Slot 4 (Lifestyle In-Use 1:1): candid 45-degree angle mid-application or holding dropper/product casually at shoulder height.\n"
    "- Slot 5+ (Editorial Alternate 1:1): fresh camera angle (slightly high or low), opposite hand grip and alternate head turn keeping the exact same visual system."
)


def generate_data(prompt: str, inputs: list[str], *, aspect: str = "auto") -> dict[str, Any]:
    return {
        "prompt": prompt,
        "inputs": inputs,
        "aspect": aspect,
        "size": "1k",
        "quality": "standard",
        "count": 1,
        "transparent": False,
        "avoid": "",
        "autoImprove": False,
        "folder": None,
    }


def _image(node_id: str, x: int, y: int) -> dict[str, Any]:
    return {"id": node_id, "type": "image", "position": {"x": x, "y": y}, "data": {"asset": None}}


def _edge(source: str, target: str, source_handle: str | None = None, target_handle: str | None = None) -> dict[str, Any]:
    edge: dict[str, Any] = {
        "id": f"e-{source}-{source_handle or 'out'}-{target}-{target_handle or 'in'}",
        "source": source,
        "target": target,
    }
    if source_handle:
        edge["sourceHandle"] = source_handle
    if target_handle:
        edge["targetHandle"] = target_handle
    return edge


def _social_set_graph() -> dict[str, Any]:
    gen_specs = [
        ("g1", -512, "16:9", "p1"),
        ("g2", -256, "1:1", "p2"),
        ("g3", 0, "1:1", "p3"),
        ("g4", 256, "1:1", "p4"),
        ("g5", 512, "1:1", "p5"),
    ]
    nodes: list[dict[str, Any]] = [
        {"id": "k1", "type": "kol", "position": {"x": 0, "y": -150}, "data": {"assets": [], "notes": ""}},
        {"id": "prod1", "type": "product", "position": {"x": 0, "y": 150}, "data": {"assets": [], "notes": ""}},
        {
            "id": "p1",
            "type": "promptPlan",
            "position": {"x": 360, "y": -40},
            "data": {
                "prompt": "",
                "styleFormat": DEFAULT_SOCIAL_FORMAT,
                "count": 5,
                "inputs": ["k1", "prod1"],
            },
        },
    ]
    edges: list[dict[str, Any]] = [_edge("k1", "p1"), _edge("prod1", "p1")]
    for gid, y, aspect, handle in gen_specs:
        nodes.append(
            {
                "id": gid,
                "type": "generate",
                "position": {"x": 780, "y": y},
                "data": generate_data("", [], aspect=aspect),
            }
        )
        edges.append(_edge("p1", gid, source_handle=handle))
    return {"nodes": nodes, "edges": edges}


def _video_reel_graph() -> dict[str, Any]:
    return {
        "nodes": [
            {"id": "k1", "type": "kol", "position": {"x": 0, "y": -140}, "data": {"assets": [], "notes": ""}},
            {"id": "prod1", "type": "product", "position": {"x": 0, "y": 140}, "data": {"assets": [], "notes": ""}},
            {
                "id": "p1",
                "type": "promptPlan",
                "position": {"x": 340, "y": -40},
                "data": {
                    "prompt": "",
                    "styleFormat": DEFAULT_SOCIAL_FORMAT,
                    "count": 1,
                    "inputs": ["k1", "prod1"],
                },
            },
            {
                "id": "g1",
                "type": "generate",
                "position": {"x": 700, "y": -40},
                "data": generate_data("", [], aspect="9:16"),
            },
            {
                "id": "v1",
                "type": "video",
                "position": {"x": 1060, "y": -40},
                "data": {
                    "prompt": "Smooth cinematic handheld motion bringing the hero shot to life, natural light, subtle ambient audio.",
                    "mode": "frames",
                    "aspect": "9:16",
                    "duration": 8,
                    "model": "",
                    "inputs": ["g1"],
                    "folder": None,
                },
            },
        ],
        "edges": [
            _edge("k1", "p1"),
            _edge("prod1", "p1"),
            _edge("p1", "g1", source_handle="p1"),
            _edge("g1", "v1"),
        ],
    }


def _ecommerce_kit_graph() -> dict[str, Any]:
    return {
        "nodes": [
            {"id": "prod1", "type": "product", "position": {"x": 0, "y": 0}, "data": {"assets": [], "notes": ""}},
            {
                "id": "g1",
                "type": "generate",
                "position": {"x": 340, "y": 0},
                "data": generate_data(
                    "Commercial studio hero photo of the attached product on a warm minimalist travertine podium, crisp soft daylight, clean copy space, ultra sharp packaging label.",
                    ["prod1"],
                    aspect="1:1",
                ),
            },
            {
                "id": "b1",
                "type": "bannerOverlay",
                "position": {"x": 700, "y": -110},
                "data": {
                    "headline": "Ưu đãi ra mắt hôm nay",
                    "subtext": "Chính hãng · Giao nhanh toàn quốc",
                    "badge": "GIẢM 25%",
                    "cta": "MUA NGAY",
                    "brand": "",
                    "position": "bottom",
                    "theme": "promo",
                    "inputs": ["g1"],
                    "folder": None,
                },
            },
            {
                "id": "r1",
                "type": "resizeCrop",
                "position": {"x": 1060, "y": -110},
                "data": {
                    "ratios": ["1:1", "4:5", "16:9", "9:16"],
                    "fit": "cover",
                    "inputs": ["b1"],
                    "folder": None,
                },
            },
            {
                "id": "sc1",
                "type": "socialCopy",
                "position": {"x": 700, "y": 170},
                "data": {
                    "platform": "shopee",
                    "tone": "sales",
                    "brief": "Viết mô tả ngắn và bài đăng bán hàng hấp dẫn cho sản phẩm trong ảnh.",
                    "inputs": ["prod1", "g1"],
                },
            },
        ],
        "edges": [
            _edge("prod1", "g1"),
            _edge("g1", "b1"),
            _edge("b1", "r1"),
            _edge("prod1", "sc1"),
            _edge("g1", "sc1"),
        ],
    }


def _video_story_graph() -> dict[str, Any]:
    return {
        "nodes": [
            {"id": "k1", "type": "kol", "position": {"x": 0, "y": -140}, "data": {"assets": [], "notes": ""}},
            {"id": "prod1", "type": "product", "position": {"x": 0, "y": 140}, "data": {"assets": [], "notes": ""}},
            {
                "id": "p1",
                "type": "promptPlan",
                "position": {"x": 340, "y": -40},
                "data": {
                    "prompt": "",
                    "styleFormat": DEFAULT_SOCIAL_FORMAT,
                    "count": 2,
                    "inputs": ["k1", "prod1"],
                },
            },
            {
                "id": "g1",
                "type": "generate",
                "position": {"x": 700, "y": -140},
                "data": generate_data("", [], aspect="9:16"),
            },
            {
                "id": "v1",
                "type": "video",
                "position": {"x": 1060, "y": -140},
                "data": {
                    "prompt": "Opening hook shot with smooth handheld push-in, natural light, authentic movement.",
                    "mode": "frames",
                    "aspect": "9:16",
                    "duration": 8,
                    "model": "",
                    "inputs": ["g1"],
                    "folder": None,
                },
            },
            {
                "id": "ef1",
                "type": "extractFrame",
                "position": {"x": 1420, "y": 100},
                "data": {"position": "last", "inputs": ["v1"], "folder": None},
            },
            {
                "id": "v2",
                "type": "video",
                "position": {"x": 1780, "y": 100},
                "data": {
                    "prompt": "Seamless continuation from the last frame: showcase the product close-up with natural smile.",
                    "mode": "frames",
                    "aspect": "9:16",
                    "duration": 8,
                    "model": "",
                    "inputs": ["ef1"],
                    "folder": None,
                },
            },
            {
                "id": "sv1",
                "type": "stitchVideo",
                "position": {"x": 2140, "y": -40},
                "data": {"ratio": "9:16", "fps": 30, "inputs": ["v1", "v2"], "folder": None},
            },
            {
                "id": "sc1",
                "type": "socialCopy",
                "position": {"x": 2140, "y": 240},
                "data": {
                    "platform": "tiktok",
                    "tone": "sales",
                    "brief": "Viết hook 3 giây đầu và caption TikTok ngắn gọn cho video quảng cáo 2 cảnh.",
                    "inputs": ["prod1", "g1"],
                },
            },
        ],
        "edges": [
            _edge("k1", "p1"),
            _edge("prod1", "p1"),
            _edge("p1", "g1", source_handle="p1"),
            _edge("g1", "v1"),
            _edge("p1", "v1", source_handle="p1"),
            _edge("v1", "ef1"),
            _edge("ef1", "v2"),
            _edge("p1", "v2", source_handle="p2"),
            _edge("v1", "sv1"),
            _edge("v2", "sv1"),
            _edge("prod1", "sc1"),
            _edge("g1", "sc1"),
        ],
    }


STARTERS: dict[str, tuple[str, Callable[[], dict[str, Any]]]] = {
    "blank": ("Quy trình trống", lambda: {"nodes": [], "edges": []}),
    "social_set": ("Chiến dịch Social · KOL + Sản phẩm", _social_set_graph),
    "ecommerce_kit": ("Bộ ảnh E-commerce · Banner + Đa kích cỡ", _ecommerce_kit_graph),
    "video_story": ("Video Quảng cáo 16s · 2 Cảnh nối tiếp", _video_story_graph),
    "video_reel": ("Video Reel Nhanh · 8 giây", _video_reel_graph),
    "combine": (
        "Combine two images",
        lambda: {
            "nodes": [
                _image("i1", 0, -170),
                _image("i2", 0, 170),
                {
                    "id": "g1",
                    "type": "generate",
                    "position": {"x": STEP, "y": 0},
                    "data": generate_data("Put image 2 into image 1, matching the lighting", ["i1", "i2"]),
                },
            ],
            "edges": [_edge("i1", "g1"), _edge("i2", "g1")],
        },
    ),
    "cutout": (
        "Cut out and place",
        lambda: {
            "nodes": [
                _image("i1", 0, 0),
                {"id": "r1", "type": "removeBackground", "position": {"x": STEP, "y": 0}, "data": {"folder": None, "quality": "standard"}},
                {
                    "id": "g1",
                    "type": "generate",
                    "position": {"x": STEP * 2, "y": 0},
                    "data": generate_data("Place the subject from image 1 on a clean studio backdrop with soft shadows", ["r1"]),
                },
            ],
            "edges": [_edge("i1", "r1"), _edge("r1", "g1")],
        },
    ),
}


def build(starter: str) -> tuple[str, dict[str, Any]]:
    name, make = STARTERS.get(starter, STARTERS["blank"])
    return name, make()
