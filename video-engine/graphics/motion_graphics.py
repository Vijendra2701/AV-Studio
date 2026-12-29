"""Professional motion graphics, animated typography, engagement badges, charts, QR codes, and thumbnails (Sections 5, 14, 17, 23)."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageEnhance, ImageFont

from av_backend.schemas.editing_plan import MotionGraphicOperation


def _find_font(bold: bool = True) -> str | None:
    candidates = [
        r"C:\Windows\Fonts\NirmalaB.ttf" if bold else r"C:\Windows\Fonts\Nirmala.ttf",
        r"C:\Windows\Fonts\segoeuib.ttf" if bold else r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]
    for path in candidates:
        if Path(path).is_file():
            return path
    return None


def _hex_rgba(hex_color: str | None, alpha: int = 235) -> tuple[int, int, int, int]:
    clean = (hex_color or "#7C3AED").strip().lstrip("#")
    if len(clean) == 8:
        return (int(clean[0:2], 16), int(clean[2:4], 16), int(clean[4:6], 16), int(clean[6:8], 16))
    if len(clean) == 6:
        return (int(clean[0:2], 16), int(clean[2:4], 16), int(clean[4:6], 16), alpha)
    return (124, 58, 237, alpha)


def _load_font(size: int, bold: bool = True):
    path = _find_font(bold=bold)
    return ImageFont.truetype(path, size) if path else ImageFont.load_default()


def engagement_frames(op, width, height, folder, index, duration):
    """Render a small transparent 24 fps sequence for just the active interval."""
    sub = "subscribe" in op.items or not op.items
    bell = op.graphic_kind == "bell_cta"
    w = (360 if sub else 8) + (100 if bell else 0)
    scale = min(1.8, width / (840 if width < height else 1250), height / 500)
    size = (max(2, round(w*scale/2)*2), max(2, round(132*scale/2)*2))
    count = max(2, math.ceil(duration*24))
    font = _load_font(33)
    def ease(x):
        u = min(1, max(0,x))
        return u*u*(3-2*u)
    for k in range(count):
        t = k/(count-1)
        layer = Image.new("RGBA", (w,132))
        d = ImageDraw.Draw(layer)
        hit = t >= .4
        if sub:
            d.rounded_rectangle((9,27,349,117),44,fill="#100D2466")
            d.rounded_rectangle((9,20,349,110),44,fill="#18162D" if hit else "#E4254C",
                                outline="#B6FFE8" if hit else "#FF8897",width=3)
            if hit:
                d.line([(35,65),(46,76),(67,54)],"#63FFD3",7)
            else:
                d.polygon([(42,48),(42,82),(69,65)],"white")
            d.text((205,64),"SUBSCRIBED" if hit else "SUBSCRIBE",font=font,anchor="mm",fill="white")
        if bell:
            ring = max(0,t-.46)
            icon = Image.new("RGBA",(106,106))
            pen = ImageDraw.Draw(icon)
            gold = "#FFCA51" if ring else "white"
            pen.ellipse((9,9,97,97),"#19172E",outline="#9188C2",width=2)
            pen.ellipse((47,24,59,37),gold)
            pen.rounded_rectangle((34,31,72,68),18,gold)
            pen.polygon([(35,47),(71,47),(78,69),(28,69)],gold)
            pen.ellipse((46,72,60,81),gold)
            if ring:
                for a in (-36,144):
                    pen.arc((19,17,87,85),a,a+72,gold,4)
            layer.alpha_composite(icon.rotate(32*math.sin(48*ring)*math.exp(-5*ring),
                                   resample=Image.Resampling.BICUBIC),(w-107,12))
        x = int((290 if sub else 50)+36*(1-ease((t-.14)/.26)))
        y = int(79+68*(1-ease((t-.14)/.26)+ease((t-.45)/.18)))
        if .4 <= t < .61:
            r = int(9+49*ease((t-.4)/.21))
            d.ellipse((x-r,y-r,x+r,y+r),outline=(255,242,173,int(255*(.61-t)/.21)),width=4)
        d.polygon([(x,y),(x+4,y+40),(x+13,y+30),(x+23,y+46),(x+32,y+40),(x+22,y+25),(x+37,y+24)],
                  fill="white",outline="#161327",width=3)
        vis = ease(t/.17)*ease((1-t)/.15)
        zoom = .81+.19*vis+.055*math.exp(-((t-.18)/.05)**2)-.075*math.exp(-((t-.4)/.035)**2)
        frame = Image.new("RGBA",layer.size)
        part = layer.resize((round(w*zoom),round(132*zoom)),Image.Resampling.LANCZOS)
        frame.alpha_composite(part,((w-part.width)//2,round((132-part.height)/2+28*(1-vis))))
        frame.putalpha(frame.getchannel("A").point(lambda a: a*vis))
        frame.resize(size,Image.Resampling.LANCZOS).save(folder/f"cta{index}_{k:03}.png",compress_level=1)


def render_motion_graphic_png(
    op: MotionGraphicOperation,
    frame_w: int,
    frame_h: int,
    out_path: Path,
) -> tuple[Path, str, str]:
    """
    Render an anti-aliased RGBA graphic overlay for animated titles, lower-thirds,
    YouTube Subscribe/Bell/Like/End-screen cards, infographics, arrows, callouts, and QR badges.
    Returns (png_path, default_x_expr, default_y_expr).
    """
    base_dim = min(frame_w, frame_h)
    title_sz = max(24, int(base_dim * 0.040))
    sub_sz = max(18, int(base_dim * 0.028))
    f_title = _load_font(title_sz, bold=True)
    f_sub = _load_font(sub_sz, bold=False)
    accent = _hex_rgba(op.accent_color, 255)
    dark_bg = (12, 12, 18, 232)

    kind = op.graphic_kind
    margin = max(20, int(base_dim * 0.04))

    if kind == "end_screen":
        w, h = int(frame_w * 0.88), int(frame_h * 0.44)
        img = Image.new("RGBA", (w, h), (10, 10, 16, 225))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([(4, 4), (w - 4, h - 4)], radius=24, outline=accent, width=4)
        d.text((32, 24), op.title or "Thanks for Watching!", font=f_title, fill=(255, 255, 255, 255))
        # Placeholder recommendation cards & channel circle for YouTube Studio end-screen elements
        box_w = int(w * 0.40)
        box_h = int(h * 0.50)
        d.rounded_rectangle([(32, int(h * 0.32)), (32 + box_w, int(h * 0.32) + box_h)], radius=16, fill=(28, 28, 42, 220), outline=(167, 139, 250, 255), width=3)
        d.text((48, int(h * 0.52)), "Recommended Video", font=f_sub, fill=(228, 228, 231, 255))
        sub_r = min(box_h // 2, int(w * 0.14))
        cx, cy = int(w * 0.75), int(h * 0.58)
        d.ellipse([(cx - sub_r, cy - sub_r), (cx + sub_r, cy + sub_r)], fill=accent, outline=(255, 255, 255, 255), width=4)
        d.text((cx - sub_r + 16, cy - sub_sz // 2), op.subtitle[:16] or "SUBSCRIBE", font=f_sub, fill=(255, 255, 255, 255))
        out_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(out_path, format="PNG")
        return out_path, "(W-w)/2", "(H-h)/2"

    if kind in {"subscribe_cta", "bell_cta", "like_comment_share"}:
        w, h = min(frame_w - 40, max(360, int(frame_w * 0.56))), max(92, int(title_sz * 2.5))
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([(0, 0), (w - 1, h - 1)], radius=h // 2, fill=dark_bg, outline=accent, width=3)
        btn_color = (220, 38, 38, 255) if kind != "like_comment_share" else accent
        d.rounded_rectangle([(14, 14), (int(w * 0.44), h - 14)], radius=(h - 28) // 2, fill=btn_color)
        btn_lbl = "LIKE • SHARE" if kind == "like_comment_share" else ("SUBSCRIBE 🔔" if kind == "bell_cta" else "SUBSCRIBE")
        d.text((28, h // 2 - sub_sz // 2), btn_lbl, font=f_sub, fill=(255, 255, 255, 255))
        d.text((int(w * 0.48), h // 2 - sub_sz // 2), (op.title or "Join the Channel")[:22], font=f_sub, fill=(228, 228, 231, 255))
        out_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(out_path, format="PNG")
        return out_path, "(W-w)/2", f"H-h-{int(frame_h * 0.14)}"

    if kind == "qr_card" and op.url_for_qr:
        import qrcode  # type: ignore

        qr = qrcode.QRCode(box_size=5, border=2)
        qr.add_data(op.url_for_qr[:256])
        qr.make(fit=True)
        qr_img = qr.make_image(fill_color="black", back_color="white").convert("RGBA")
        qr_sz = min(200, max(120, int(base_dim * 0.22)))
        qr_img = qr_img.resize((qr_sz, qr_sz))
        w, h = qr_sz + 32, qr_sz + 64
        img = Image.new("RGBA", (w, h), dark_bg)
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([(0, 0), (w - 1, h - 1)], radius=16, outline=accent, width=3)
        img.paste(qr_img, (16, 12))
        d.text((16, qr_sz + 20), (op.title or "Scan Link")[:18], font=f_sub, fill=(255, 255, 255, 255))
        out_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(out_path, format="PNG")
        return out_path, f"W-w-{margin}", f"H-h-{margin}"

    if kind == "infographic_chart" and op.chart_values:
        w, h = min(frame_w - 40, int(frame_w * 0.62)), max(180, int(frame_h * 0.28))
        img = Image.new("RGBA", (w, h), dark_bg)
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([(0, 0), (w - 1, h - 1)], radius=18, outline=accent, width=3)
        d.text((20, 14), (op.title or "Verified Data")[:32], font=f_sub, fill=(255, 255, 255, 255))
        vals = [max(0.0, float(v)) for v in op.chart_values[:6]]
        vmax = max(vals) or 1.0
        bar_area_h = h - 76
        bw = max(24, (w - 60) // max(1, len(vals)) - 12)
        for idx, val in enumerate(vals):
            bx = 28 + idx * (bw + 12)
            bh = max(8, int((val / vmax) * bar_area_h))
            by = h - 22 - bh
            d.rounded_rectangle([(bx, by), (bx + bw, h - 22)], radius=6, fill=accent)
            d.text((bx, max(44, by - 22)), f"{val:g}", font=_load_font(max(14, sub_sz - 4), False), fill=(244, 244, 245, 255))
        out_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(out_path, format="PNG")
        return out_path, f"W-w-{margin}", f"{int(frame_h * 0.14)}"

    if kind in {"arrow_callout", "highlight_circle", "underline_highlight"}:
        w, h = max(240, int(base_dim * 0.34)), max(90, int(base_dim * 0.14))
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        if kind == "highlight_circle":
            d.ellipse([(6, 6), (w - 6, h - 6)], outline=accent, width=6)
        elif kind == "underline_highlight":
            d.text((16, 12), (op.title or "KEY POINT")[:24], font=f_title, fill=(255, 255, 255, 255))
            d.line([(14, h - 18), (w - 14, h - 18)], fill=accent, width=7)
        else:
            d.line([(20, h // 2), (w - 34, h // 2)], fill=accent, width=7)
            d.polygon([(w - 12, h // 2), (w - 42, h // 2 - 16), (w - 42, h // 2 + 16)], fill=accent)
            if op.title:
                d.text((20, 8), op.title[:20], font=f_sub, fill=(255, 255, 255, 255))
        out_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(out_path, format="PNG")
        return out_path, "(W-w)/2", f"{int(frame_h * 0.24)}"

    # Generic clean lower-third, chapter card, title, bullet list, countdown/number, comparison card
    lines: list[str] = []
    if op.title:
        lines.append(op.title)
    if op.subtitle:
        lines.append(op.subtitle)
    for item in op.items[:4]:
        lines.append(f"• {item}")
    if not lines:
        lines = ["AV Studio"]

    w = min(frame_w - 40, max(320, int(frame_w * 0.72)))
    line_h = title_sz + 10
    h = max(84, 34 + len(lines) * line_h)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([(0, 0), (w - 1, h - 1)], radius=18, fill=dark_bg, outline=accent, width=3)
    # Left accent bar for crisp editorial broadcast feel
    d.rounded_rectangle([(0, 0), (12, h - 1)], radius=6, fill=accent)
    y = 16
    for idx, ln in enumerate(lines):
        font = f_title if idx == 0 else f_sub
        fill = (255, 255, 255, 255) if idx == 0 else (212, 212, 216, 255)
        d.text((26, y), ln[:46], font=font, fill=fill)
        y += line_h
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")

    y_map = {
        "top_center": f"{margin}",
        "top_left": f"{margin}",
        "top_right": f"{margin}",
        "center": "(H-h)/2",
        "bottom_third": f"H-h-{int(frame_h * 0.14)}",
        "bottom_left": f"H-h-{margin}",
        "bottom_right": f"H-h-{margin}",
    }
    x_map = {
        "top_left": f"{margin}",
        "bottom_left": f"{margin}",
        "top_right": f"W-w-{margin}",
        "bottom_right": f"W-w-{margin}",
    }
    return out_path, x_map.get(op.position, "(W-w)/2"), y_map.get(op.position, f"H-h-{int(frame_h * 0.14)}")


def create_branded_thumbnail(base_frame_jpg: Path, out_path: Path, headline: str, accent_hex: str = "#7C3AED") -> Path:
    """Overlay crisp high-contrast YouTube thumbnail text banner onto an extracted video keyframe."""
    with Image.open(base_frame_jpg).convert("RGBA") as base:
        base = ImageEnhance.Contrast(base).enhance(1.12)
        base = ImageEnhance.Color(base).enhance(1.15)
        w, h = base.size
        overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(overlay)
        band_top = int(h * 0.62)
        d.rectangle([(0, band_top), (w, h)], fill=(10, 10, 16, 200))
        accent = _hex_rgba(accent_hex, 255)
        d.rectangle([(0, band_top), (w, band_top + 6)], fill=accent)
        fsz = max(32, int(min(w, h) * 0.085))
        font = _load_font(fsz, bold=True)
        txt = (headline or "WATCH THIS")[:38].upper()
        d.text((int(w * 0.05), band_top + int(h * 0.07)), txt, font=font, fill=(255, 255, 255, 255))
        merged = Image.alpha_composite(base, overlay).convert("RGB")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        merged.save(out_path, format="JPEG", quality=92)
    return out_path


def create_thumbnail_variations(
    base_frame_jpg: Path,
    out_dir: Path,
    headline: str,
    subtitle: str = "",
    accent_hex: str = "#7C3AED",
) -> list[dict[str, Any]]:
    """Generate 3 distinct real thumbnail styles (Professional YouTube, Minimal, Cinematic) from the best frame."""
    out_dir.mkdir(parents=True, exist_ok=True)
    accent = _hex_rgba(accent_hex, 255)
    txt = (headline or "HIGHLIGHTS")[:34].upper()
    sub = (subtitle or "")[:40]
    variants: list[dict[str, Any]] = []

    # 1. Professional YouTube Thumbnail (bold contrast, brand bar, readable bottom banner)
    pro_path = create_branded_thumbnail(base_frame_jpg, out_dir / "thumb_pro_youtube.jpg", headline, accent_hex)
    variants.append({"style": "professional_youtube", "label": "Professional YouTube", "path": pro_path})

    # 2. Minimal Clean Thumbnail (subtle dark gradient, clean sans badge, airy frame)
    with Image.open(base_frame_jpg).convert("RGBA") as base:
        w, h = base.size
        ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        pad_x = int(w * 0.05)
        pad_y = int(h * 0.72)
        d.rounded_rectangle([(pad_x, pad_y), (min(w - pad_x, pad_x + int(w * 0.62)), h - int(h * 0.06))], radius=16, fill=(14, 14, 20, 185), outline=accent, width=3)
        fsz = max(24, int(min(w, h) * 0.062))
        d.text((pad_x + 20, pad_y + 16), txt[:26], font=_load_font(fsz, True), fill=(255, 255, 255, 255))
        if sub:
            d.text((pad_x + 20, pad_y + 16 + fsz + 8), sub, font=_load_font(max(16, int(fsz * 0.6)), False), fill=(212, 212, 216, 255))
        min_path = out_dir / "thumb_minimal.jpg"
        Image.alpha_composite(base, ov).convert("RGB").save(min_path, format="JPEG", quality=92)
        variants.append({"style": "minimal", "label": "Minimal Studio", "path": min_path})

    # 3. Cinematic Thumbnail (warm dramatic contrast + top/bottom cinema framing + centered title)
    with Image.open(base_frame_jpg).convert("RGBA") as base:
        graded = ImageEnhance.Contrast(base).enhance(1.22)
        graded = ImageEnhance.Color(graded).enhance(1.10)
        w, h = graded.size
        ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        bar_h = int(h * 0.11)
        d.rectangle([(0, 0), (w, bar_h)], fill=(8, 8, 12, 240))
        d.rectangle([(0, h - bar_h - int(h * 0.12)), (w, h)], fill=(8, 8, 12, 225))
        fsz = max(28, int(min(w, h) * 0.075))
        f_cen = _load_font(fsz, True)
        tw = d.textlength(txt[:28], font=f_cen)
        d.text((max(20, int((w - tw) / 2)), h - bar_h - int(h * 0.09)), txt[:28], font=f_cen, fill=(250, 204, 21, 255))
        cin_path = out_dir / "thumb_cinematic.jpg"
        Image.alpha_composite(graded, ov).convert("RGB").save(cin_path, format="JPEG", quality=92)
        variants.append({"style": "cinematic", "label": "Cinematic Look", "path": cin_path})

    return variants
