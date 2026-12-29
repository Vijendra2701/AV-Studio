"""Professional YouTube Structure & Engagement Graphics Director (Sections 2 & 17)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from av_ai.agents.command_understanding import ParsedCommandIntent
from av_backend.schemas.editing_plan import MotionGraphicOperation


@dataclass
class YouTubeStructureResult:
    chapters: list[dict[str, Any]]
    graphics: list[MotionGraphicOperation]


def requested(text, pattern):
    """Interpret direct requests and scoped exclusions, including Hinglish."""
    result = None
    for clause in re.split(r"[,.;!]|\b(?:but|instead|lekin)\b", text.lower().replace("’", "'")):
        for hit in re.finditer(r"\b(?:" + pattern + r")\b", clause):
            before = clause[:hit.start()]
            after = clause[hit.end():]
            neg = re.search(r"\b(no|without|skip|remove|avoid|never|don't|dont|do not|mat|nahi|nhi)\b", before)
            if neg and re.search(r"\b(add|show|include|animate|lagao)\b", before[neg.end():]) and not before[neg.end():].strip().startswith(("add", "show", "include", "animate")):
                neg = None
            result = not (neg or re.match(r"\s*(?:(?:button|icon|animation|ko)\s+)?(?:mat|nahi|nhi|hatao|remove karo)\b", after))
    return result


def build_youtube_structure(
    *,
    intent: ParsedCommandIntent,
    media_analyses: list[dict[str, Any]],
    total_duration: float,
    brand_profile: dict[str, Any] | None = None,
    youtube_mode: bool = False,
) -> YouTubeStructureResult:
    """
    Construct tasteful YouTube structural chapters and engagement graphics ONLY when
    appropriate for YouTube/long-form content or explicitly requested. Never fabricates metrics.
    """
    chapters: list[dict[str, Any]] = []
    graphics: list[MotionGraphicOperation] = []
    accent = (brand_profile or {}).get("accent_color", "#7C3AED")
    channel_name = (brand_profile or {}).get("name") or ""
    low = intent.raw_instruction.lower()

    # Build real chapters from scenes/transcripts cleanly scaled to video length (skip chapter clutter on <11s clips)
    if (youtube_mode and total_duration >= 11.0) or total_duration >= 14.0 or any(k in low for k in ("chapter", "section")):
        chapters.append({"start_seconds": 0.0, "title": "Opening Hook & Intro"})
        transcripts = [seg for m in media_analyses for seg in (m.get("transcript") or [])]
        scenes = [sc for m in media_analyses for sc in (m.get("scenes") or [])]
        if transcripts and len(transcripts) >= 2:
            step = max(1, len(transcripts) // 3)
            for idx in range(step, len(transcripts), step):
                seg = transcripts[idx]
                st = float(seg.get("start") or 0.0)
                if 2.0 < st < total_duration - 2.0:
                    words = str(seg.get("text") or "").strip().split()[:4]
                    label = " ".join(words).title() or f"Part {len(chapters) + 1}"
                    chapters.append({"start_seconds": round(st, 1), "title": label})
        elif len(scenes) >= 2:
            for sc in scenes[1:4]:
                st = float(sc.get("start_seconds") or 0.0)
                if 1.5 < st < total_duration - 1.5:
                    chapters.append({"start_seconds": round(st, 1), "title": f"Section {len(chapters) + 1}"})
        if total_duration >= 10.0:
            chapters.append({"start_seconds": round(max(1.0, total_duration - 3.5), 1), "title": "Conclusion & Outro"})

    # Earned, duration-adapted engagement graphics (never obscure centered speaker or over-clutter short 9s videos)
    sub = requested(low, "subscribe|subscription|सब्सक्राइब")
    bell = requested(low, r"bell(?! (?:sound|sfx|audio))|ghanti|घंटी")
    wants_subscribe = sub or bell
    wants_youtube_pkg = requested(low, "chapters?|channel name|lower third")
    cta_pos = "bottom_right" if total_duration < 12.0 else "bottom_third"

    if wants_youtube_pkg and total_duration >= 6.0:
        if channel_name and requested(low, "channel name|lower third"):
            graphics.append(
                MotionGraphicOperation(
                    graphic_kind="lower_third",
                    title=channel_name,
                    subtitle=(brand_profile or {}).get("tagline") or "Official Channel",
                    start_seconds=0.5,
                    end_seconds=min(2.6 if total_duration < 12.0 else 3.4, max(1.4, total_duration * 0.28)),
                    position="top_left" if total_duration < 12.0 else "bottom_left",
                    accent_color=accent,
                    animation="slide_left",
                )
            )
        if requested(low, "chapters?") and len(chapters) >= 2 and total_duration >= 14.0:
            ch = chapters[1]
            graphics.append(
                MotionGraphicOperation(
                    graphic_kind="chapter_card",
                    title=ch["title"],
                    subtitle=f"Chapter 2 • {int(ch['start_seconds'])}s",
                    start_seconds=ch["start_seconds"],
                    end_seconds=min(total_duration - 0.5, ch["start_seconds"] + 2.4),
                    position="top_left",
                    accent_color=accent,
                    animation="slide_left",
                )
            )

    if wants_subscribe and total_duration >= 0.4:
        span = min(3.0, total_duration * .80)
        time = re.search(r"(?:at|after)\s+(\d+(?:\.\d+)?)\s*(?:s|sec|seconds?)\b", low)
        st = float(time[1]) if time else min(total_duration * .60, total_duration - span - .05)
        if st > total_duration - .25:
            raise ValueError("Choose an animation time inside the clip.")
        graphics.append(MotionGraphicOperation(
            graphic_kind="bell_cta" if bell else "subscribe_cta",
            title="Subscribe" if sub else "Notifications",
            items=[k for k,v in (("subscribe", sub), ("bell", bell)) if v],
            start_seconds=max(0, st), end_seconds=min(total_duration,st+span),
            position="top_right" if "top right" in low else cta_pos,
            accent_color=accent, animation="pop",
        ))

    if requested(low, "like button|like and share|share button|comment button") and not any(g.graphic_kind == "like_comment_share" for g in graphics):
        st = round(max(0.5, total_duration * 0.35), 2)
        graphics.append(
            MotionGraphicOperation(
                graphic_kind="like_comment_share",
                title="Drop a Comment!",
                start_seconds=st,
                end_seconds=round(min(total_duration - 0.2, st + 2.2), 2),
                position="bottom_third",
                accent_color=accent,
                animation="pop",
            )
        )

    if requested(low, "end screen|end-screen|outro") and total_duration > 1:
        span_end = 2.0 if total_duration < 12.0 else 3.2
        st = round(max(0.8, total_duration - span_end), 2)
        graphics.append(
            MotionGraphicOperation(
                graphic_kind="end_screen",
                title="Up Next",
                subtitle=channel_name or "SUBSCRIBE",
                start_seconds=st,
                end_seconds=round(total_duration - 0.1, 2),
                position="center",
                accent_color=accent,
                animation="fade",
            )
        )

    # QR code only when user supplies a real URL
    if "qr" in low:

        url_m = re.search(r"(https?://\S+|[a-z0-9.-]+\.(?:com|org|in|io|net)(?:/\S*)?)", intent.raw_instruction, re.IGNORECASE)
        if url_m:
            raw_u = url_m.group(1)
            qr_url = raw_u if raw_u.startswith("http") else f"https://{raw_u}"
            graphics.append(
                MotionGraphicOperation(
                    graphic_kind="qr_card",
                    title="Scan Now",
                    url_for_qr=qr_url,
                    start_seconds=0.8,
                    end_seconds=round(min(total_duration - 0.2, 4.0), 2),
                    position="bottom_right",
                    accent_color=accent,
                )
            )

    return YouTubeStructureResult(chapters=chapters, graphics=graphics)
