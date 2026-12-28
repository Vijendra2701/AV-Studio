"""AI B-Roll & Subject Visual Extraction Agent matching speech/instruction topics to internet visuals."""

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
        "background", "music", "voice", "audio",
    }
)


def extract_broll_cues(
    intent: ParsedCommandIntent,
    media_analyses: list[dict[str, Any]],
    total_duration: float,
) -> list[BrollOverlayOperation]:
    if not intent.broll_requested and not intent.broll_keywords:
        return []

    cues: list[tuple[str, float, float]] = []

    # 1. Extract concrete topic words directly from timestamped ASR transcript segments
    for analysis in media_analyses:
        for seg in analysis.get("transcript", []):
            text = str(seg.get("text") or "")
            tokens = [t for t in re.findall(r"[a-zA-Z]{4,}", text.lower()) if t not in STOPWORDS]
            if tokens:
                st = max(0.2, float(seg.get("start") or 0.2))
                en = min(max(st + 1.4, float(seg.get("end") or (st + 2.5))), max(1.0, total_duration - 0.1))
                cues.append((tokens[0], st, en))

    # 2. Fall back to explicit keywords mentioned in the user's command
    if not cues and intent.broll_keywords:
        span = min(2.6, max(1.0, total_duration * 0.55))
        for idx, kw in enumerate(intent.broll_keywords[:3]):
            st = min(max(0.2, 0.3 + idx * span), max(0.3, total_duration - 0.8))
            en = min(st + span, max(0.8, total_duration - 0.1))
            cues.append((kw, st, en))

    # 3. Last resort when speech-matched B-roll requested on silent clip with no explicit topic
    if not cues:
        tokens = [
            t
            for t in re.findall(r"[a-zA-Z]{4,}", intent.raw_instruction.lower())
            if t not in STOPWORDS
        ]
        kw = tokens[0] if tokens else "nature sky"
        cues.append((kw, 0.3, min(max(1.2, total_duration * 0.7), max(1.3, total_duration - 0.1))))

    ops: list[BrollOverlayOperation] = []
    prefer_video = any(w in intent.raw_instruction.lower() for w in ("footage", "b-roll", "broll", "background video", "cinematic background"))
    mode = "cutaway" if "background footage" in intent.raw_instruction.lower() else "pip"
    for kw, st, en in cues[:3]:
        if en <= st + 0.3:
            continue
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
