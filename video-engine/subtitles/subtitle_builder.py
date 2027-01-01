"""SRT, VTT, and styled ASS subtitle generator supporting Hindi (Devanagari), English, Hinglish, and safe-area positioning."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

NAMED_HIGHLIGHT_HEX: dict[str, str] = {
    "yellow": "#FACC15",
    "violet": "#A78BFA",
    "cyan": "#22D3EE",
    "green": "#4ADE80",
    "red": "#F87171",
    "white": "#FFFFFF",
}

OFFLINE_HI_MAP: dict[str, str] = {
    "hello": "नमस्ते",
    "welcome": "स्वागत है",
    "subscribe": "सब्सक्राइब करें",
    "like": "लाइक करें",
    "share": "शेयर करें",
    "video": "वीडियो",
    "money": "पैसा",
    "business": "बिज़नेस",
    "technology": "टेक्नोलॉजी",
    "travel": "यात्रा",
    "important": "महत्वपूर्ण",
    "today": "आज",
    "thank you": "धन्यवाद",
}


@dataclass
class SubtitleWord:
    word: str
    start: float
    end: float


@dataclass
class SubtitleSegment:
    start: float
    end: float
    text: str
    words: list[SubtitleWord] | None = None
    speaker: str | None = None
    is_important: bool = False


def polish_caption_text(text: str) -> str:
    """Apply clean spacing, capitalization, and light punctuation polish without changing spoken meaning."""
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if not cleaned:
        return ""
    # Light filler clean in displayed caption text only when standalone hesitations start a line
    cleaned = cleaned[0].upper() + cleaned[1:]
    if cleaned[-1] not in ".!?।":
        cleaned += "."
    return cleaned


def filter_and_translate_segments(
    segments: Sequence[SubtitleSegment],
    *,
    translate_to: str | None = None,
    important_only: bool = False,
    important_keywords: list[str] | None = None,
    add_emoji: bool = False,
) -> list[SubtitleSegment]:
    kw_set = {k.lower().strip() for k in (important_keywords or []) if k.strip()}
    out: list[SubtitleSegment] = []
    for seg in segments:
        low = seg.text.lower()
        is_imp = seg.is_important or any(k in low for k in kw_set) or ("important" in low or "tip" in low or "key" in low or len(seg.text) >= 42)
        if important_only and not is_imp and len(segments) > 2:
            continue
        txt = polish_caption_text(seg.text)
        if translate_to and translate_to.lower() in {"hi", "hindi"}:
            for en_tok, hi_tok in OFFLINE_HI_MAP.items():
                txt = re.sub(rf"\b{re.escape(en_tok)}\b", hi_tok, txt, flags=re.IGNORECASE)
        if add_emoji:
            if any(w in low for w in ("money", "profit", "revenue", "पैसा")):
                txt = f"💰 {txt}"
            elif any(w in low for w in ("tip", "secret", "important", "key")):
                txt = f"🔥 {txt}"
            elif any(w in low for w in ("funny", "laugh", "joke")):
                txt = f"😂 {txt}"
        out.append(SubtitleSegment(start=seg.start, end=seg.end, text=txt, words=seg.words, speaker=seg.speaker, is_important=is_imp))
    return out or list(segments)


def _fmt_srt_time(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    hrs, rem = divmod(ms_total, 3600000)
    mins, rem = divmod(rem, 60000)
    secs, ms = divmod(rem, 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{ms:03d}"


def _fmt_vtt_time(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    hrs, rem = divmod(ms_total, 3600000)
    mins, rem = divmod(rem, 60000)
    secs, ms = divmod(rem, 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d}.{ms:03d}"


def _fmt_ass_time(seconds: float) -> str:
    cs_total = max(0, int(round(seconds * 100)))
    hrs, rem = divmod(cs_total, 360000)
    mins, rem = divmod(rem, 6000)
    secs, cs = divmod(rem, 100)
    return f"{hrs:d}:{mins:02d}:{secs:02d}.{cs:02d}"


def _hex_to_ass_bgr(hex_color: str, alpha_hex: str = "00") -> str:
    resolved = NAMED_HIGHLIGHT_HEX.get((hex_color or "").strip().lower(), hex_color or "#FFFFFF")
    h = resolved.strip().lstrip("#")
    if len(h) != 6:
        return f"&H{alpha_hex}FFFFFF"
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha_hex}{b}{g}{r}".upper()


def write_srt(segments: Sequence[SubtitleSegment], out_path: Path) -> Path:
    lines: list[str] = []
    for idx, seg in enumerate(segments, start=1):
        lines.append(str(idx))
        lines.append(f"{_fmt_srt_time(seg.start)} --> {_fmt_srt_time(seg.end)}")
        lines.append(seg.text.strip())
        lines.append("")
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path


def write_vtt(segments: Sequence[SubtitleSegment], out_path: Path) -> Path:
    lines: list[str] = ["WEBVTT", ""]
    for idx, seg in enumerate(segments, start=1):
        lines.append(str(idx))
        lines.append(f"{_fmt_vtt_time(seg.start)} --> {_fmt_vtt_time(seg.end)}")
        lines.append(seg.text.strip())
        lines.append("")
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path


def write_ass(
    segments: Sequence[SubtitleSegment],
    out_path: Path,
    play_res_x: int = 1080,
    play_res_y: int = 1920,
    style_name: str = "clean_modern",
    position: str = "bottom",
    font_family: str = "Noto Sans",
    font_size: int = 52,
    primary_color: str = "#FFFFFF",
    highlight_color: str = "#FACC15",
    outline_color: str = "#000000",
    important_keywords: list[str] | None = None,
    include_speaker_labels: bool = False,
) -> Path:
    """
    Generate styled ASS subtitle file with Devanagari-safe Unicode encoding,
    safe-area margin placement, speaker prefixes, keyword highlights, and karaoke timing.
    """
    if position == "top":
        alignment = 8
        margin_v = int(play_res_y * 0.12)
    elif position == "center_lower":
        alignment = 2
        margin_v = int(play_res_y * 0.24)
    else:
        alignment = 2
        margin_v = int(play_res_y * 0.11)

    scaled_font = max(24, int(font_size * (min(play_res_x, play_res_y) / 1080.0)))
    if style_name == "minimal_cinema":
        scaled_font = max(20, int(scaled_font * 0.85))
    elif style_name in {"youtube_shorts", "gaming_neon"}:
        scaled_font = max(28, int(scaled_font * 1.12))

    primary_ass = _hex_to_ass_bgr(primary_color, "00")
    secondary_ass = _hex_to_ass_bgr(highlight_color, "00")
    outline_ass = _hex_to_ass_bgr(outline_color, "00")
    back_ass = "&H8009090B"
    border_style = 3 if style_name in {"clean_modern", "brand", "documentary"} else 1
    outline_px = 5 if style_name == "gaming_neon" else 3
    shadow_px = 2 if style_name == "gaming_neon" else 1
    hl_tag = secondary_ass if secondary_ass.startswith("&H") else "&H0015CCFA"
    kw_set = {k.lower() for k in (important_keywords or [])}
    gaming_hype = {"headshot", "kill", "clutch", "ace", "booyah", "win", "victory", "op", "bhai", "arey", "arre", "gaya", "khatam", "noob", "pro", "wtf", "lol"}

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {play_res_x}
PlayResY: {play_res_y}
ScaledBorderAndShadow: yes
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font_family},{scaled_font},{primary_ass},{secondary_ass},{outline_ass},{back_ass},-1,0,0,0,100,100,0,0,{border_style},{outline_px},{shadow_px},{alignment},60,60,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events: list[str] = []
    for seg in segments:
        start_tc = _fmt_ass_time(seg.start)
        end_tc = _fmt_ass_time(seg.end)
        prefix = f"[{seg.speaker}] " if (include_speaker_labels and seg.speaker) else ""
        text_clean = (prefix + seg.text.strip()).replace("\n", "\\N")
        if style_name in {"karaoke_highlight", "word_pop", "youtube_shorts", "gaming_neon"} and seg.words:
            parts: list[str] = []
            for w in seg.words:
                dur_cs = max(5, int(round((w.end - w.start) * 100)))
                word_safe = w.word.replace("{", "").replace("}", "")
                if style_name == "gaming_neon" and word_safe.strip(".,!?।").lower() in (kw_set | gaming_hype):
                    parts.append(f"{{\\kf{dur_cs}\\c{hl_tag}}}{word_safe.upper()}{{\\c{primary_ass}}}")
                else:
                    parts.append(f"{{\\kf{dur_cs}}}{word_safe}")
            line_text = prefix + " ".join(parts)
        elif kw_set or style_name in {"youtube_shorts", "gaming_neon"}:
            tokens = text_clean.split(" ")
            styled = []
            for tok in tokens:
                bare = tok.strip(".,!?।").lower()
                if bare in kw_set or (style_name == "gaming_neon" and bare in gaming_hype) or (style_name == "youtube_shorts" and len(bare) >= 6):
                    disp = tok.upper() if style_name == "gaming_neon" else tok
                    styled.append(f"{{\\c{hl_tag}}}{disp}{{\\c{primary_ass}}}")
                else:
                    styled.append(tok)
            line_text = " ".join(styled)
        else:
            line_text = text_clean
        events.append(f"Dialogue: 0,{start_tc},{end_tc},Default,,0,0,0,,{line_text}")

    out_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return out_path


def clip_segments_to_duration(
    segments: Sequence[SubtitleSegment],
    max_duration: float,
) -> list[SubtitleSegment]:
    """Ensure subtitle timestamps strictly stay within rendered video bounds."""
    out: list[SubtitleSegment] = []
    for seg in segments:
        if seg.start >= max_duration:
            continue
        end_clamped = min(seg.end, max_duration)
        if end_clamped - seg.start >= 0.15:
            out.append(SubtitleSegment(start=round(seg.start, 3), end=round(end_clamped, 3), text=seg.text, words=seg.words))
    return out
