"""SRT, VTT, and styled ASS subtitle generator supporting Hindi (Devanagari), English, Hinglish, and safe-area positioning."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Sequence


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
    h = hex_color.strip().lstrip("#")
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
    highlight_color: str = "#A78BFA",
    outline_color: str = "#000000",
) -> Path:
    """
    Generate styled ASS subtitle file with Devanagari-safe Unicode encoding,
    safe-area margin placement, and karaoke/word-highlight tags when word timing exists.
    """
    # ASS alignment: 2 = bottom-center, 8 = top-center, 5 = middle-center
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
    primary_ass = _hex_to_ass_bgr(primary_color, "00")
    secondary_ass = _hex_to_ass_bgr(highlight_color, "00")
    outline_ass = _hex_to_ass_bgr(outline_color, "00")
    back_ass = "&H8009090B"
    border_style = 3 if style_name in {"clean_modern", "brand"} else 1

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {play_res_x}
PlayResY: {play_res_y}
ScaledBorderAndShadow: yes
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font_family},{scaled_font},{primary_ass},{secondary_ass},{outline_ass},{back_ass},-1,0,0,0,100,100,0,0,{border_style},3,1,{alignment},60,60,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events: list[str] = []
    for seg in segments:
        start_tc = _fmt_ass_time(seg.start)
        end_tc = _fmt_ass_time(seg.end)
        text_clean = seg.text.strip().replace("\n", "\\N")
        if style_name in {"karaoke_highlight", "word_pop"} and seg.words:
            parts: list[str] = []
            for w in seg.words:
                dur_cs = max(5, int(round((w.end - w.start) * 100)))
                word_safe = w.word.replace("{", "").replace("}", "")
                parts.append(f"{{\\kf{dur_cs}}}{word_safe}")
            line_text = " ".join(parts)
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
