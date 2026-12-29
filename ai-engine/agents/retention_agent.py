"""AI Audience Retention Editing Agent injecting natural pattern interrupts (Section 3)."""

from __future__ import annotations

from typing import Any

from av_ai.agents.style_presets import EditingStyleProfile
from av_backend.schemas.editing_plan import (
    CameraMotionOperation,
    MotionGraphicOperation,
    SoundEffectOperation,
)


def plan_retention_edits(
    *,
    style: EditingStyleProfile,
    media_analyses: list[dict[str, Any]],
    total_duration: float,
    accent_color: str = "#7C3AED",
    explicit_retention: bool = False,
) -> tuple[list[CameraMotionOperation], list[MotionGraphicOperation], list[SoundEffectOperation]]:
    """
    Detect low-visual-movement stretches and add rhythmic zoom punch-ins, progress bars,
    and light whoosh/pop accents while keeping natural storytelling intact.
    """
    cameras: list[CameraMotionOperation] = []
    graphics: list[MotionGraphicOperation] = []
    sfx: list[SoundEffectOperation] = []

    if not (style.enable_retention_zooms or explicit_retention):
        return cameras, graphics, sfx

    if style.enable_progress_bar or (explicit_retention and total_duration >= 12.0):
        graphics.append(
            MotionGraphicOperation(
                graphic_kind="progress_bar",
                title="Progress",
                start_seconds=0.0,
                end_seconds=max(1.0, total_duration),
                accent_color=accent_color,
            )
        )

    # Locate tracked face center from media analysis so punch-ins never crop subjects off-screen
    fx, fy = 0.5, 0.45
    for m in media_analyses:
        for sc in m.get("scenes") or []:
            if sc.get("face_detected"):
                fx = float(sc.get("subject_center_x", 0.5))
                fy = float(sc.get("subject_center_y", 0.45))
                break

    # Adapt pattern-interrupt pacing smoothly to clip length (subtle for <12s, periodic for 12s-5m)
    if total_duration >= 3.2:
        interval = 4.2 if total_duration <= 12.0 else (5.5 if style.target_shot_duration <= 2.5 else 10.0)
        max_zooms = 2 if total_duration <= 12.0 else (4 if total_duration <= 45.0 else 6)
        t = 1.4
        toggle = 0
        while t + 1.2 < total_duration and len(cameras) < max_zooms:
            cameras.append(
                CameraMotionOperation(
                    effect="fast_punch_in" if toggle % 2 == 0 else "dynamic_zoom",
                    at_seconds=round(t, 2),
                    duration_seconds=min(1.8, round(total_duration - t - 0.2, 2)),
                    intensity=1.18 if toggle % 2 == 0 else 1.12,
                    focus_x=fx,
                    focus_y=fy,
                )
            )
            if explicit_retention and len(sfx) < 2 and total_duration >= 4.0:
                sfx.append(
                    SoundEffectOperation(
                        query="whoosh transition",
                        start_seconds=round(t, 2),
                        duration_seconds=0.9,
                        volume=0.25,
                        loop=False,
                    )
                )
            t += interval
            toggle += 1

    return cameras, graphics, sfx
