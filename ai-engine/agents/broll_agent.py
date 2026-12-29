"""AI B-Roll & Subject Visual Extraction Agent matching speech topics to internet visuals (Section 4)."""

from __future__ import annotations

import re
from typing import Any

from av_ai.agents.command_understanding import ParsedCommandIntent
from av_backend.schemas.editing_plan import BrollOverlayOperation

STOPWORDS = frozenset(
    {
        "about", "after", "again", "against", "also", "and", "another", "any", "are", "around", "because",
        "been", "before", "being", "between", "both", "but", "can", "could", "create", "does", "doing",
        "during", "each", "edit", "video", "clip", "footage", "relevant", "image", "images", "picture",
        "pictures", "photos", "broll", "b-roll", "according", "speech", "what", "saying", "talking", "from",
        "have", "having", "here", "into", "just", "keep", "like", "make", "more", "most", "much", "need",
        "only", "other", "over", "same", "should", "some", "such", "than", "that", "their", "them", "then",
        "there", "these", "they", "this", "those", "through", "using", "very", "want", "were", "when",
        "where", "which", "while", "with", "would", "your", "please", "add", "find", "internet", "cinematic",
        "background", "music", "voice", "audio", "youtube", "short", "reel",
    }
)

TOPIC_EXPANSIONS: dict[str, str] = {
    "money": "money finance cash chart",
    "finance": "finance investment graph",
    "rupee": "money finance currency",
    "dollar": "dollar finance economy",
    "profit": "business growth chart",
    "technology": "computer technology laptop code",
    "tech": "computer technology circuit",
    "coding": "programming computer screen",
    "software": "computer code software",
    "travel": "travel destination landscape",
    "vacation": "travel mountains beach",
    "mountain": "mountain landscape nature",
    "mountains": "mountain landscape nature",
    "business": "business meeting office team",
    "startup": "startup office team",
    "process": "workflow steps diagram",
    "tutorial": "step by step learning screen",
    "food": "cooking kitchen food",
    "fitness": "fitness workout gym",
}


def extract_broll_cues(
    intent: ParsedCommandIntent,
    media_analyses: list[dict[str, Any]],
    total_duration: float,
) -> list[BrollOverlayOperation]:
    auto_topic_broll = getattr(intent, "youtube_mode", False) and any(
        (m.get("transcript") or []) for m in media_analyses
    )
    if not intent.broll_requested and not intent.broll_keywords and not auto_topic_broll:
        return []

    cues: list[tuple[str, float, float]] = []

    # 1. Extract concrete topic words directly from timestamped ASR transcript segments
    for analysis in media_analyses:
        for seg in analysis.get("transcript", []):
            text = str(seg.get("text") or "")
            tokens = [t for t in re.findall(r"[a-zA-Z]{4,}", text.lower()) if t not in STOPWORDS]
            if tokens:
                mapped = next((TOPIC_EXPANSIONS[t] for t in tokens if t in TOPIC_EXPANSIONS), tokens[0])
                st = max(0.2, float(seg.get("start") or 0.2))
                en = min(max(st + 1.4, float(seg.get("end") or (st + 2.5))), max(1.0, total_duration - 0.1))
                cues.append((mapped, st, en))

    # 2. Explicit keywords mentioned in the user's command
    if not cues and intent.broll_keywords:
        span = min(2.6, max(1.0, total_duration * 0.55))
        for idx, kw in enumerate(intent.broll_keywords[:3]):
            mapped = TOPIC_EXPANSIONS.get(kw.lower(), kw)
            st = min(max(0.2, 0.3 + idx * span), max(0.3, total_duration - 0.8))
            en = min(st + span, max(0.8, total_duration - 0.1))
            cues.append((mapped, st, en))

    # 3. Fallback when B-roll explicitly requested on silent clip
    if not cues and (intent.broll_requested or intent.broll_keywords):
        tokens = [
            t
            for t in re.findall(r"[a-zA-Z]{4,}", intent.raw_instruction.lower())
            if t not in STOPWORDS
        ]
        kw = TOPIC_EXPANSIONS.get(tokens[0], tokens[0]) if tokens else "nature sky"
        cues.append((kw, 0.3, min(max(1.2, total_duration * 0.7), max(1.3, total_duration - 0.1))))

    ops: list[BrollOverlayOperation] = []
    prefer_video = any(w in intent.raw_instruction.lower() for w in ("footage", "b-roll", "broll", "background video", "cinematic background", "full-screen", "fullscreen"))
    mode = "cutaway" if any(w in intent.raw_instruction.lower() for w in ("background footage", "full-screen", "fullscreen")) else "pip"
    seen_kw: set[str] = set()
    for kw, st, en in cues[:4]:
        if en <= st + 0.3 or kw in seen_kw:
            continue
        seen_kw.add(kw)
        ops.append(
            BrollOverlayOperation(
                keyword=kw,
                media_type="video" if prefer_video else "image",
                start_seconds=round(st, 2),
                end_seconds=round(en, 2),
                mode=mode,  # type: ignore[arg-type]
                position="top_right",
                scale_ratio=0.42 if mode == "pip" else 1.0,
            )
        )
    return ops
