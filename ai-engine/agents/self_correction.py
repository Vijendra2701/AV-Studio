"""4.8 Bounded Self-Correction Agent (max 3 iterations, never infinite)."""

from __future__ import annotations

from av_audio.voice_preservation.guard import enforce_voice_preservation
from av_backend.schemas.editing_plan import (
    BackgroundMusicOperation,
    EditingPlanSchema,
    TrimOperation,
)
from av_video.quality_checks.qa_inspector import QACheckResult


def apply_qa_self_correction(plan: EditingPlanSchema, qa: QACheckResult) -> tuple[EditingPlanSchema, list[str]]:
    """
    Mutate a copy of EditingPlanSchema to resolve detected QA issues.
    Returns (patched_plan, actions_taken).
    """
    patched = plan.model_copy(deep=True)
    actions: list[str] = []

    for issue in qa.issues:
        code = issue.get("code")
        if code == "unwanted_black_frames":
            spans = issue.get("spans", [])
            trims = [op for op in patched.operations if isinstance(op, TrimOperation)]
            if trims and spans:
                first_span = spans[0]
                if first_span[0] < 0.6:
                    # Trim black head frame
                    shift = min(first_span[2] + 0.1, max(0.0, (trims[0].end_seconds - trims[0].start_seconds) - 0.8))
                    if shift > 0.1:
                        trims[0].start_seconds = round(trims[0].start_seconds + shift, 3)
                        actions.append(f"Trimmed {shift:.2f}s leading black frames.")

        elif code == "audio_clipping":
            patched.voice_policy.loudness_normalize = True
            for op in patched.operations:
                if isinstance(op, BackgroundMusicOperation):
                    op.volume = round(max(0.04, op.volume * 0.6), 3)
            actions.append("Enabled loudness normalization and reduced background music gain to prevent clipping.")

        elif code == "unexpected_duration_truncation" and patched.expected_duration_seconds:
            trims = [op for op in patched.operations if isinstance(op, TrimOperation)]
            if trims:
                target_span = patched.expected_duration_seconds
                cur_span = sum((t.end_seconds - t.start_seconds) / t.speed for t in trims)
                if cur_span < target_span - 0.5 and len(trims) == 1:
                    trims[0].speed = 1.0
                    trims[0].end_seconds = round(trims[0].start_seconds + target_span, 3)
                    actions.append(f"Restored full {target_span:.2f}s clip duration after unexpected truncation.")

        elif code == "duration_overshoot" and patched.target_duration_seconds:
            trims = [op for op in patched.operations if isinstance(op, TrimOperation)]
            total = sum((t.end_seconds - t.start_seconds) / t.speed for t in trims)
            if total > patched.target_duration_seconds and trims:
                excess = total - patched.target_duration_seconds
                last_t = trims[-1]
                span = last_t.end_seconds - last_t.start_seconds
                if span > excess + 0.6:
                    last_t.end_seconds = round(last_t.end_seconds - excess * last_t.speed, 3)
                    actions.append(f"Trimmed {excess:.2f}s from final clip to match target duration.")

        elif code in {"unauthorized_voice_change", "voice_preservation_disabled"}:
            patched = enforce_voice_preservation(patched)
            actions.append("Re-enforced original voice preservation policy.")

    return patched, actions
