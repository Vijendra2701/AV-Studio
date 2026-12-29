"""Sound Effect Agent planning environmental ambience and comedic/transition SFX."""

from __future__ import annotations

from av_ai.agents.command_understanding import ParsedCommandIntent
from av_backend.schemas.editing_plan import SoundEffectOperation


def plan_sound_effect_operations(
    intent: ParsedCommandIntent,
    total_duration: float,
) -> list[SoundEffectOperation]:
    ops: list[SoundEffectOperation] = []
    if not intent.sfx_requested and not intent.sfx_queries:
        return ops

    ambient_tokens = ("rain", "thunder", "wind", "forest", "ocean", "fire", "nature", "city", "traffic")
    for idx, q in enumerate(intent.sfx_queries[:3]):
        is_ambient = any(tok in q.lower() for tok in ambient_tokens)
        if is_ambient:
            ops.append(
                SoundEffectOperation(
                    query=q,
                    start_seconds=0.0,
                    duration_seconds=max(1.0, total_duration),
                    volume=0.28,
                    loop=True,
                )
            )
        else:
            at_t = min(max(0.2, total_duration * 0.25 + idx * 1.6), max(0.3, total_duration - 0.6))
            ops.append(
                SoundEffectOperation(
                    query=q,
                    start_seconds=round(at_t, 2),
                    duration_seconds=1.5,
                    volume=0.45,
                    loop=False,
                )
            )
    return ops
