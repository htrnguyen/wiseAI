"""Commercial Pillow rendering helpers for workflow Banner & Chữ and Đa kích cỡ nodes."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Literal

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

RESIZE_TARGET_DIMENSIONS: dict[str, tuple[int, int]] = {
    "16:9": (1920, 1080),
    "9:16": (1080, 1920),
    "1:1": (1080, 1080),
    "4:5": (1080, 1350),
    "3:4": (1080, 1440),
    "4:3": (1440, 1080),
}

_BOLD_FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
)
_REGULAR_FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    "/System/Library/Fonts/Supplemental/Arial.ttf",
)

_THEME_PALETTES: dict[str, dict[str, tuple[int, ...]]] = {
    "dark": {
        "scrim": (9, 9, 11),
        "text": (250, 250, 250, 255),
        "subtext": (228, 228, 231, 238),
        "badge_bg": (250, 250, 250, 240),
        "badge_fg": (9, 9, 11, 255),
        "cta_bg": (250, 250, 250, 255),
        "cta_fg": (9, 9, 11, 255),
        "brand_fg": (250, 250, 250, 220),
        "brand_bg": (9, 9, 11, 128),
    },
    "light": {
        "scrim": (250, 250, 249),
        "text": (15, 17, 21, 255),
        "subtext": (55, 65, 81, 242),
        "badge_bg": (15, 17, 21, 240),
        "badge_fg": (255, 255, 255, 255),
        "cta_bg": (15, 17, 21, 255),
        "cta_fg": (255, 255, 255, 255),
        "brand_fg": (15, 17, 21, 225),
        "brand_bg": (255, 255, 255, 175),
    },
    "promo": {
        "scrim": (24, 12, 10),
        "text": (255, 251, 235, 255),
        "subtext": (254, 243, 199, 240),
        "badge_bg": (239, 68, 68, 250),
        "badge_fg": (255, 255, 255, 255),
        "cta_bg": (245, 158, 11, 255),
        "cta_fg": (17, 24, 39, 255),
        "brand_fg": (255, 251, 235, 235),
        "brand_bg": (24, 12, 10, 145),
    },
    "luxury": {
        "scrim": (16, 14, 12),
        "text": (250, 245, 235, 255),
        "subtext": (231, 200, 136, 238),
        "badge_bg": (231, 200, 136, 240),
        "badge_fg": (20, 17, 13, 255),
        "cta_bg": (231, 200, 136, 255),
        "cta_fg": (20, 17, 13, 255),
        "brand_fg": (231, 200, 136, 235),
        "brand_bg": (16, 14, 12, 145),
    },
}

FontLike = ImageFont.FreeTypeFont | ImageFont.ImageFont


def _load_font(size: int, *, bold: bool = False) -> FontLike:
    px = max(12, int(size))
    candidates = _BOLD_FONT_CANDIDATES if bold else _REGULAR_FONT_CANDIDATES
    for candidate in candidates:
        path = Path(candidate)
        if path.is_file():
            try:
                return ImageFont.truetype(str(path), size=px)
            except OSError:
                continue
    try:
        return ImageFont.load_default(size=px)
    except TypeError:
        return ImageFont.load_default()


def _text_width(draw: ImageDraw.ImageDraw, text: str, font: FontLike) -> float:
    return float(draw.textlength(text, font=font))


def _ellipsize(draw: ImageDraw.ImageDraw, text: str, font: FontLike, max_width: float) -> str:
    trimmed = text.strip()
    if _text_width(draw, trimmed, font) <= max_width:
        return trimmed
    while trimmed and _text_width(draw, f"{trimmed}…", font) > max_width:
        trimmed = trimmed[:-1].rstrip()
    return f"{trimmed}…" if trimmed else "…"


def _wrap_lines(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: FontLike,
    max_width: float,
    max_lines: int,
) -> list[str]:
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    cur = words[0]
    idx = 1
    while idx < len(words):
        word = words[idx]
        trial = f"{cur} {word}"
        if _text_width(draw, trial, font) <= max_width:
            cur = trial
            idx += 1
            continue
        lines.append(cur)
        if len(lines) >= max_lines - 1:
            remaining = " ".join(words[idx:])
            lines.append(_ellipsize(draw, remaining, font, max_width))
            return lines
        cur = word
        idx += 1
    lines.append(_ellipsize(draw, cur, font, max_width))
    return lines[:max_lines]


def _make_scrim_layer(
    width: int,
    height: int,
    rgb: tuple[int, ...],
    position: Literal["bottom", "top", "center"],
) -> Image.Image:
    base = Image.new("RGBA", (width, height), (rgb[0], rgb[1], rgb[2], 0))
    alpha = Image.new("L", (1, height), 0)
    max_alpha = 212 if position != "center" else 178
    for y in range(height):
        t = y / max(1, height - 1)
        if position == "bottom":
            a = int(max_alpha * max(0.0, (t - 0.36) / 0.64) ** 1.35)
        elif position == "top":
            a = int(max_alpha * max(0.0, (0.64 - t) / 0.64) ** 1.35)
        else:
            dist = abs(t - 0.5) / 0.5
            a = int(max_alpha * max(0.0, 1.0 - dist**1.8))
        alpha.putpixel((0, y), max(0, min(255, a)))
    alpha_full = alpha.resize((width, height))
    solid = Image.new("RGBA", (width, height), (rgb[0], rgb[1], rgb[2], 255))
    return Image.composite(solid, base, alpha_full)


def _draw_pill(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    text: str,
    font: FontLike,
    *,
    bg: tuple[int, ...],
    fg: tuple[int, ...],
    pad_x: int,
    pad_y: int,
) -> tuple[int, int]:
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = int(bbox[2] - bbox[0])
    th = int(bbox[3] - bbox[1])
    pw = tw + pad_x * 2
    ph = th + pad_y * 2
    radius = ph // 2
    draw.rounded_rectangle([x, y, x + pw, y + ph], radius=radius, fill=bg)
    draw.text((x + pad_x - bbox[0], y + pad_y - bbox[1]), text, font=font, fill=fg)
    return pw, ph


def render_banner_overlay(
    image_path: Path,
    *,
    headline: str = "",
    subtext: str = "",
    badge: str = "",
    cta: str = "",
    brand: str = "",
    position: Literal["bottom", "top", "center"] = "bottom",
    theme: Literal["dark", "light", "promo", "luxury"] = "dark",
    logo_path: Path | None = None,
) -> bytes:
    """Composite commercial headline, badge, subtext, CTA pill, brand tag, and optional logo over an image."""
    with Image.open(image_path) as src:
        canvas = ImageOps.exif_transpose(src).convert("RGBA")

    w, h = canvas.size
    palette = _THEME_PALETTES.get(theme, _THEME_PALETTES["dark"])
    pos: Literal["bottom", "top", "center"] = position if position in ("bottom", "top", "center") else "bottom"

    has_copy = any(s.strip() for s in (headline, subtext, badge, cta))
    if has_copy:
        scrim = _make_scrim_layer(w, h, palette["scrim"], pos)
        canvas = Image.alpha_composite(canvas, scrim)

    draw = ImageDraw.Draw(canvas, "RGBA")
    pad = max(24, int(min(w, h) * 0.055))
    content_max_w = max(120, w - pad * 2)

    badge_font = _load_font(int(min(w, h) * 0.030), bold=True)
    headline_font = _load_font(int(min(w, h) * 0.068), bold=True)
    sub_font = _load_font(int(min(w, h) * 0.034), bold=False)
    cta_font = _load_font(int(min(w, h) * 0.031), bold=True)
    brand_font = _load_font(int(min(w, h) * 0.026), bold=True)

    badge_clean = badge.strip()
    headline_lines = _wrap_lines(draw, headline.strip(), headline_font, content_max_w, max_lines=3) if headline.strip() else []
    sub_lines = _wrap_lines(draw, subtext.strip(), sub_font, content_max_w, max_lines=2) if subtext.strip() else []
    cta_clean = cta.strip()
    brand_clean = brand.strip()

    gap = max(10, int(min(w, h) * 0.018))
    h_line_step = int(min(w, h) * 0.082)
    s_line_step = int(min(w, h) * 0.046)

    block_h = 0
    badge_h = 0
    if badge_clean:
        bb = draw.textbbox((0, 0), badge_clean, font=badge_font)
        badge_h = int(bb[3] - bb[1]) + max(10, int(pad * 0.30)) * 2
        block_h += badge_h + gap
    if headline_lines:
        block_h += len(headline_lines) * h_line_step + gap
    if sub_lines:
        block_h += len(sub_lines) * s_line_step + gap
    cta_h = 0
    if cta_clean:
        cb = draw.textbbox((0, 0), cta_clean, font=cta_font)
        cta_h = int(cb[3] - cb[1]) + max(12, int(pad * 0.36)) * 2
        block_h += cta_h

    if pos == "top":
        cur_y = pad
    elif pos == "center":
        cur_y = max(pad, (h - block_h) // 2)
    else:
        cur_y = max(pad, h - pad - block_h)

    if badge_clean:
        _draw_pill(
            draw,
            pad,
            cur_y,
            _ellipsize(draw, badge_clean, badge_font, content_max_w - 32),
            badge_font,
            bg=palette["badge_bg"],
            fg=palette["badge_fg"],
            pad_x=max(14, int(pad * 0.42)),
            pad_y=max(8, int(pad * 0.24)),
        )
        cur_y += badge_h + gap

    for line in headline_lines:
        draw.text((pad, cur_y), line, font=headline_font, fill=palette["text"])
        cur_y += h_line_step
    if headline_lines:
        cur_y += int(gap * 0.4)

    for line in sub_lines:
        draw.text((pad, cur_y), line, font=sub_font, fill=palette["subtext"])
        cur_y += s_line_step
    if sub_lines:
        cur_y += int(gap * 0.8)

    if cta_clean:
        _draw_pill(
            draw,
            pad,
            cur_y,
            _ellipsize(draw, cta_clean, cta_font, content_max_w - 40),
            cta_font,
            bg=palette["cta_bg"],
            fg=palette["cta_fg"],
            pad_x=max(20, int(pad * 0.60)),
            pad_y=max(10, int(pad * 0.30)),
        )

    # Opposite corner for Brand tag & optional Logo
    corner_y = h - pad if pos == "top" else pad
    if logo_path and logo_path.is_file():
        try:
            with Image.open(logo_path) as raw_logo:
                logo = ImageOps.exif_transpose(raw_logo).convert("RGBA")
            max_logo_w = max(56, int(w * 0.14))
            max_logo_h = max(44, int(h * 0.10))
            logo.thumbnail((max_logo_w, max_logo_h), Image.Resampling.LANCZOS)
            lx = pad
            ly = corner_y - logo.height if pos == "top" else corner_y
            canvas.alpha_composite(logo, (lx, max(pad // 2, ly)))
        except OSError:
            pass

    if brand_clean:
        btext = _ellipsize(draw, brand_clean, brand_font, w * 0.45)
        bb = draw.textbbox((0, 0), btext, font=brand_font)
        b_pad_x = max(12, int(pad * 0.35))
        b_pad_y = max(6, int(pad * 0.18))
        bw = int(bb[2] - bb[0]) + b_pad_x * 2
        bh = int(bb[3] - bb[1]) + b_pad_y * 2
        bx = w - pad - bw
        by = h - pad - bh if pos == "top" else pad
        _draw_pill(
            draw,
            bx,
            by,
            btext,
            brand_font,
            bg=palette["brand_bg"],
            fg=palette["brand_fg"],
            pad_x=b_pad_x,
            pad_y=b_pad_y,
        )

    out = io.BytesIO()
    canvas.convert("RGB").save(out, format="PNG", compress_level=2)
    return out.getvalue()


def render_resize_variant(
    image_path: Path,
    *,
    ratio: str,
    fit: Literal["cover", "contain"] = "cover",
) -> tuple[bytes, int, int]:
    """Export a high-quality resized/cropped PNG matching a social or e-commerce ratio."""
    tw, th = RESIZE_TARGET_DIMENSIONS.get(ratio, RESIZE_TARGET_DIMENSIONS["1:1"])
    with Image.open(image_path) as src:
        img = ImageOps.exif_transpose(src).convert("RGB")

    if fit == "contain":
        bg = ImageOps.fit(img, (tw, th), method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))
        bg = bg.filter(ImageFilter.GaussianBlur(radius=32))
        bg = ImageEnhance.Brightness(bg).enhance(0.68)
        fg = img.copy()
        fg.thumbnail((tw, th), Image.Resampling.LANCZOS)
        ox = (tw - fg.width) // 2
        oy = (th - fg.height) // 2
        bg.paste(fg, (ox, oy))
        result = bg
    else:
        result = ImageOps.fit(img, (tw, th), method=Image.Resampling.LANCZOS, centering=(0.5, 0.25))

    out = io.BytesIO()
    result.save(out, format="PNG", compress_level=2)
    return out.getvalue(), tw, th
