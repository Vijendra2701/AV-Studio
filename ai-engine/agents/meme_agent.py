"""AI Meme Editing Agent scheduling synchronized comedy stickers, zoom punches, freeze reactions, and SFX (Section 13)."""

from __future__ import annotations

from typing import Any

from av_ai.agents.command_understanding import ParsedCommandIntent
from av_backend.schemas.editing_plan import MemeEffectOperation, SoundEffectOperation


def plan_meme_operations(
    intent: ParsedCommandIntent,
    media_analyses: list[dict[str, Any]],
    total_duration: float,
) -> tuple[list[MemeEffectOperation], list[SoundEffectOperation]]:
    if not intent.meme_requested and getattr(intent, "editing_style", "") != "funny_meme":
        return [], []

    candidate_times: list[float] = []
    for analysis in media_analyses:
        audio = analysis.get("audio") or {}
        for sp in audio.get("silence_spans", [])[:2]:
            st = float(sp.get("start") or 0.0)
            if 0.3 <= st <= max(0.5, total_duration - 0.8):
                candidate_times.append(st)
        for bt in audio.get("beat_timestamps", [])[:2]:
            if 0.5 <= float(bt) <= max(0.6, total_duration - 0.8):
                candidate_times.append(float(bt))

    if not candidate_times:
        candidate_times = [round(min(max(0.35, total_duration * 0.30), max(0.4, total_duration - 0.7)), 2)]
        if total_duration >= 4.0:
            candidate_times.append(round(min(total_duration * 0.65, total_duration - 0.7), 2))

    meme_ops: list[MemeEffectOperation] = []
    sfx_ops: list[SoundEffectOperation] = []
    captions = ["WAIT FOR IT...", "PLOT TWIST!", "NO WAY!"]
    effects = ["reaction_sticker", "zoom_punch", "camera_shake", "freeze_reaction"]
    sfx_choices = ["cartoon boing pop", "record scratch", "comedy spring", "camera shutter"]

    for idx, t in enumerate(candidate_times[:3]):
        dur = min(1.3, max(0.45, total_duration - t - 0.1))
        if dur < 0.4:
            continue
        meme_ops.append(
            MemeEffectOperation(
                effect_type=effects[idx % len(effects)],  # type: ignore[arg-type]
                caption=captions[idx % len(captions)],
                sfx_query=sfx_choices[idx % len(sfx_choices)],
                at_seconds=round(t, 2),
                duration_seconds=round(dur, 2),
            )
        )
        sfx_ops.append(
            SoundEffectOperation(
                query=sfx_choices[idx % len(sfx_choices)],
                start_seconds=round(t, 2),
                duration_seconds=round(dur, 2),
                volume=0.45,
                loop=False,
            )
        )

    return meme_ops, sfx_ops
