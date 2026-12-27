"""Strict EditingPlan validator ensuring security, bounds, ownership, and voice preservation."""

from __future__ import annotations

from av_audio.voice_preservation.guard import enforce_voice_preservation
from av_backend.schemas.editing_plan import EditingPlanSchema, TrimOperation


def validate_editing_plan(
    plan: EditingPlanSchema,
    owned_media_durations: dict[str, float],
) -> tuple[bool, list[str], EditingPlanSchema]:
    """
    Validate EditingPlanSchema against owned media IDs, duration bounds,
    max 4K output dimensions, and voice preservation invariants.
    """
    errors: list[str] = []

    # 1. Enforce mandatory voice preservation guard
    plan = enforce_voice_preservation(plan)

    # 2. Enforce 4K ceiling
    if plan.resolution.width > 3840 or plan.resolution.height > 3840:
        errors.append("Resolution exceeds maximum supported 4K dimension (3840px).")

    # 3. Verify ownership & clamp/check trim timestamps
    for idx, op in enumerate(plan.operations):
        if isinstance(op, TrimOperation):
            if op.source_id not in owned_media_durations:
                errors.append(f"Operation {idx}: source_id '{op.source_id}' is not owned by this project.")
                continue
            max_dur = owned_media_durations[op.source_id]
            if max_dur > 0:
                if op.start_seconds >= max_dur:
                    errors.append(f"Operation {idx}: start_seconds {op.start_seconds} >= media duration {max_dur}.")
                elif op.end_seconds > max_dur + 0.25:
                    op.end_seconds = round(max_dur, 3)

    return len(errors) == 0, errors, plan
