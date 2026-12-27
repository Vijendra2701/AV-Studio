"""4.9 Memory & Preference Agent (Retrieval-based per-user preference learning)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from av_backend.database.models import Feedback, UserPreference
from av_backend.schemas.editing_plan import BackgroundMusicOperation, ColorGradeOperation, EditingPlanSchema, GenerateSubtitlesOperation


async def get_active_user_preferences(db: AsyncSession, user_id: str) -> dict[str, Any]:
    rows = (
        await db.scalars(
            select(UserPreference).where(UserPreference.user_id == user_id, UserPreference.is_enabled.is_(True))
        )
    ).all()
    prefs: dict[str, Any] = {}
    for row in rows:
        val = row.value_json.get("value") if isinstance(row.value_json, dict) else None
        if val is not None:
            prefs[row.key] = val
    return prefs


async def upsert_preference(
    db: AsyncSession,
    user_id: str,
    category: str,
    key: str,
    value: Any,
    source: str = "learned",
    confidence: float = 0.75,
) -> UserPreference:
    existing = await db.scalar(
        select(UserPreference).where(
            UserPreference.user_id == user_id,
            UserPreference.category == category,
            UserPreference.key == key,
        )
    )
    if existing:
        existing.value_json = {"value": value}
        existing.source = source
        existing.confidence = min(1.0, max(existing.confidence, confidence))
        return existing
    pref = UserPreference(
        user_id=user_id,
        category=category,
        key=key,
        value_json={"value": value},
        source=source,
        confidence=confidence,
        is_enabled=True,
    )
    db.add(pref)
    return pref


async def learn_from_approved_plan(
    db: AsyncSession,
    user_id: str,
    project_id: str,
    version_id: str,
    plan: EditingPlanSchema,
    rating: int | None = 5,
) -> None:
    """Persist user preferences when the user approves a rendered video version."""
    await upsert_preference(db, user_id, "platform", "preferred_platform", plan.target_platform, "learned", 0.85)
    await upsert_preference(db, user_id, "format", "preferred_aspect_ratio", plan.aspect_ratio, "learned", 0.85)
    await upsert_preference(db, user_id, "style", "preferred_style", plan.creative_style, "learned", 0.80)

    for op in plan.operations:
        if isinstance(op, ColorGradeOperation):
            await upsert_preference(db, user_id, "color", "preferred_color_preset", op.preset, "learned", 0.85)
        elif isinstance(op, GenerateSubtitlesOperation):
            await upsert_preference(db, user_id, "subtitles", "preferred_subtitle_style", op.style, "learned", 0.85)
            await upsert_preference(db, user_id, "subtitles", "always_subtitles", True, "learned", 0.75)
        elif isinstance(op, BackgroundMusicOperation):
            await upsert_preference(db, user_id, "music", "preferred_music_volume", op.volume, "learned", 0.80)

    db.add(
        Feedback(
            user_id=user_id,
            project_id=project_id,
            version_id=version_id,
            feedback_type="approve",
            rating=rating,
            affected_categories_json=["style", "color", "subtitles", "music"],
        )
    )


async def reset_user_preferences(db: AsyncSession, user_id: str) -> None:
    await db.execute(delete(UserPreference).where(UserPreference.user_id == user_id))
