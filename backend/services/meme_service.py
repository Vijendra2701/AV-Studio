"""Original Meme & Reaction Graphic + Comedy SFX generator & resolver (Section 7)."""

from __future__ import annotations

from pathlib import Path
from typing import Sequence

from PIL import Image, ImageDraw
from sqlalchemy.ext.asyncio import AsyncSession

from av_backend.providers.base_provider import BaseMediaProvider
from av_backend.services.sound_search import SelectedSoundEffect, find_or_acquire_sound_effect
from av_backend.services.storage_service import StorageService


def render_reaction_sticker_png(out_path: Path, caption: str = "WHAT?!", accent_rgb: tuple[int, int, int] = (245, 158, 11)) -> Path:
    """Create crisp transparent RGBA reaction badge sticker cleanly without external copyright risk."""
    w, h = 420, 120
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([(4, 4), (w - 4, h - 4)], radius=24, fill=(24, 24, 32, 235), outline=(*accent_rgb, 255), width=5)
    txt = (caption or "REACTION!")[:24]
    draw.text((28, 44), txt, fill=(255, 255, 255, 255))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")
    return out_path


async def acquire_comedy_sfx(
    db: AsyncSession,
    storage: StorageService,
    *,
    user_id: str,
    project_id: str,
    work_dir: Path,
    effect_hint: str = "cartoon boing pop",
    strict_cc0_only: bool = True,
    allow_internet: bool = True,
    providers: Sequence[BaseMediaProvider] | None = None,
    resolve_dns: bool = True,
) -> SelectedSoundEffect:
    return await find_or_acquire_sound_effect(
        db,
        storage,
        user_id=user_id,
        project_id=project_id,
        work_dir=work_dir,
        query=effect_hint,
        duration_seconds=1.8,
        strict_cc0_only=strict_cc0_only,
        allow_internet=allow_internet,
        providers=providers,
        resolve_dns=resolve_dns,
    )
