"""AI YouTube Content Assistant generating grounded SEO titles, chapters, descriptions, and thumbnails (Section 23)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from av_video.analysis.inspector import extract_thumbnail
from av_video.graphics.motion_graphics import create_branded_thumbnail


def _fmt_chapter_ts(seconds: float) -> str:
    tot = max(0, int(round(seconds)))
    m, s = divmod(tot, 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def generate_youtube_content_package(
    *,
    project_title: str,
    instruction: str,
    rendered_video_path: Path,
    work_dir: Path,
    duration_seconds: float,
    chapters: list[dict[str, Any]],
    transcript_segments: list[Any],
    brand_profile: dict[str, Any] | None = None,
    ffmpeg_bin: str = "ffmpeg",
) -> dict[str, Any]:
    """
    Build grounded YouTube metadata strictly from actual transcript, chapters, video duration,
    and brand details — never fabricating engagement statistics or unrelated claims.
    """
    full_transcript = " ".join(getattr(s, "text", "").strip() for s in transcript_segments if getattr(s, "text", "").strip()).strip()
    topic_words = [
        w.lower()
        for w in re.findall(r"[a-zA-Z]{4,}", f"{project_title} {instruction} {full_transcript}")
        if w.lower() not in {"create", "video", "youtube", "edit", "make", "with", "this", "that", "from", "into", "your", "have"}
    ]
    keywords = list(dict.fromkeys(topic_words))[:8] or ["video", "creator", "tutorial"]
    lead_kw = keywords[0].title()
    channel = (brand_profile or {}).get("name") or project_title or "AV Studio Creator"

    titles = [
        f"{lead_kw}: Complete Guide & Highlights ({project_title})",
        f"How {lead_kw} Works — Full Breakdown",
        f"{project_title} | {lead_kw} Explained",
    ]
    chapter_lines = [f"{_fmt_chapter_ts(float(c.get('start_seconds', 0.0)))} - {c.get('title', 'Section')}" for c in chapters] or [
        "00:00 - Introduction",
        f"{_fmt_chapter_ts(max(1.0, duration_seconds * 0.5))} - Main Highlights",
    ]

    summary = (
        full_transcript[:320] + ("..." if len(full_transcript) > 320 else "")
        if full_transcript
        else f"Edited {duration_seconds:.1f}s video based on instructions: {instruction[:180]}"
    )

    desc_parts = [summary, "", "Chapters:", *chapter_lines]
    if brand_profile and brand_profile.get("website"):
        desc_parts.extend(["", f"Website: {brand_profile['website']}"])
    hashtags = [f"#{re.sub(r'[^a-zA-Z0-9]', '', k)}" for k in keywords[:6]]

    thumb_text = lead_kw.upper()[:28] if keywords else "HIGHLIGHTS"
    raw_frame = work_dir / "yt_raw_frame.jpg"
    branded_thumb = work_dir / "yt_thumbnail.jpg"
    thumb_path_out: Path | None = None
    try:
        extract_thumbnail(rendered_video_path, raw_frame, at_seconds=min(1.0, duration_seconds * 0.25), ffmpeg_bin=ffmpeg_bin)
        accent = (brand_profile or {}).get("accent_color", "#7C3AED")
        thumb_path_out = create_branded_thumbnail(raw_frame, branded_thumb, thumb_text, accent_hex=accent)
    except Exception:
        thumb_path_out = None

    shorts_suggestions = []
    if duration_seconds >= 8.0:
        shorts_suggestions.append(
            {
                "start_seconds": 0.0,
                "end_seconds": round(min(30.0, duration_seconds), 1),
                "hook": titles[0][:60],
            }
        )

    return {
        "titles": titles,
        "description": "\n".join(desc_parts),
        "seo_keywords": keywords,
        "hashtags": hashtags,
        "chapters": chapters,
        "summary": summary,
        "transcript_text": full_transcript,
        "pinned_comment": f"Which part helped you most? Drop a timestamp below! — {channel}",
        "thumbnail_text": thumb_text,
        "thumbnail_suggestions": [
            f"Close-up keyframe with bold '{thumb_text}' headline band",
            "High-contrast split comparison before vs after frame",
        ],
        "thumbnail_path": thumb_path_out,
        "shorts_suggestions": shorts_suggestions,
        "social_captions": {
            "youtube_shorts": f"{titles[0]} {' '.join(hashtags[:3])}",
            "instagram_reels": f"{summary[:120]} {' '.join(hashtags[:4])}",
        },
    }
