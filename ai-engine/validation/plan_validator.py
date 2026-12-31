"""Strict EditingPlan validator ensuring security, bounds, ownership, and voice preservation."""

from __future__ import annotations

from av_audio.voice_preservation.guard import enforce_voice_preservation
from av_backend.schemas.editing_plan import (
    EditingPlanSchema,
    FreezeFrameOperation,
    TransitionOperation,
    TimedAudioAdjustmentOperation,
    TimedVideoAdjustmentOperation,
    TransformOperation,
    TrimOperation,
)


def validate_editing_plan(
    plan: EditingPlanSchema,
    owned_media_durations: dict[str, float],
) -> tuple[bool, list[str], EditingPlanSchema]:
    """
    Validate EditingPlanSchema against owned media IDs, duration bounds,
    max 4K output dimensions, stabilized/timed ranges, and voice preservation invariants.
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
        elif isinstance(op, (TimedVideoAdjustmentOperation, TimedAudioAdjustmentOperation)):
            if op.end_seconds <= op.start_seconds:
                errors.append(f"Operation {idx}: timed adjustment end_seconds ({op.end_seconds}) must exceed start_seconds ({op.start_seconds}).")
        elif isinstance(op, TransformOperation):
            for r in op.stabilize_ranges:
                if r.end_seconds <= r.start_seconds:
                    errors.append(f"Operation {idx}: stabilize range {r.start_seconds}..{r.end_seconds} is invalid.")

    # Compute from the validated source timeline BEFORE rendering, including
    # revisions. Never use the output file to set its own acceptance threshold.
    clips = [op for op in plan.operations if isinstance(op, TrimOperation)]
    if clips and not errors:
        transitions = {op.between_clip_index: op for op in plan.operations
                       if isinstance(op, TransitionOperation) and op.at_seconds is None}
        duration = 0.0
        for index, clip in enumerate(clips):
            span = max(0.2, (clip.end_seconds - clip.start_seconds) / clip.speed)
            tr = transitions.get(index - 1)
            if tr:
                duration -= min(tr.duration_seconds, max(0.05, min(duration, span) * 0.4))
            duration += span
        freezes = sorted((op for op in plan.operations if isinstance(op, FreezeFrameOperation)),
                         key=lambda op: op.at_seconds)
        plan.expected_duration_seconds = round(duration + sum(op.duration_seconds for op in freezes[:4]), 3)
    return len(errors) == 0, errors, plan
