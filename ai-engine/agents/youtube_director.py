"""Professional YouTube Structure & Engagement Graphics Director (Sections 2 & 17)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from av_ai.agents.command_understanding import ParsedCommandIntent
from av_backend.schemas.editing_plan import MotionGraphicOperation


@dataclass
class YouTubeStructureResult:
    chapters: list[dict[str, Any]]
    graphics: list[MotionGraphicOperation]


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

    # Build real chapters from scenes/transcripts when video >= 8s or YouTube mode
    if youtube_mode or total_duration >= 10.0 or any(k in low for k in ("chapter", "youtube", "section")):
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

    # Explicit / tasteful engagement elements (avoid over-cluttering short clips)
    wants_subscribe = any(k in low for k in ("subscribe", "bell", "youtube engagement", "like button", "end screen", "end-screen"))
    wants_youtube_pkg = youtube_mode or getattr(intent, "editing_style", "") == "professional_youtube"

    if wants_youtube_pkg and total_duration >= 6.0:
        if channel_name:
            graphics.append(
                MotionGraphicOperation(
                    graphic_kind="lower_third",
                    title=channel_name,
                    subtitle=(brand_profile or {}).get("tagline") or "Official Channel",
                    start_seconds=0.6,
                    end_seconds=min(3.4, max(1.6, total_duration * 0.3)),
                    position="bottom_left",
                    accent_color=accent,
                    animation="slide_left",
                )
            )
        if len(chapters) >= 2 and total_duration >= 12.0:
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

    if (wants_subscribe or (wants_youtube_pkg and total_duration >= 9.0)) and not any(g.graphic_kind == "subscribe_cta" for g in graphics):
        st = min(max(1.2, total_duration * 0.55), max(1.5, total_duration - 2.6))
        graphics.append(
            MotionGraphicOperation(
                graphic_kind="bell_cta" if "bell" in low else "subscribe_cta",
                title=channel_name or "Subscribe for More",
                start_seconds=round(st, 2),
                end_seconds=round(min(total_duration - 0.2, st + 2.4), 2),
                position="bottom_third",
                accent_color=accent,
                animation="slide_up",
            )
        )

    if ("like" in low or "share" in low or "comment" in low) and not any(g.graphic_kind == "like_comment_share" for g in graphics):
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

    if ("end screen" in low or "end-screen" in low or (wants_youtube_pkg and total_duration >= 14.0)) and total_duration >= 5.0:
        st = round(max(1.0, total_duration - 3.2), 2)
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
        import re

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
