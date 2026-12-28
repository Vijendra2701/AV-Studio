"""Speech-matched internet B-roll and visual image search + fallback procedural graphic generation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from PIL import Image, ImageDraw
from sqlalchemy.ext.asyncio import AsyncSession

from av_backend.providers.base_provider import BaseMediaProvider
from av_backend.services.asset_manager import lock_project_asset, register_internal_substitution_asset
from av_backend.services.media_discovery import discover_and_acquire_media
from av_backend.services.storage_service import StorageService


def generate_topic_visual_card_png(out_path: Path, topic: str, width: int = 640, height: int = 360) -> Path:
    """Create a clean vector-like illustration graphic when no external CC0 image is reachable."""
    img = Image.new("RGB", (width, height), (24, 24, 34))
    draw = ImageDraw.Draw(img)
    draw.rectangle([(18, 18), (width - 18, height - 18)], outline=(167, 139, 250), width=4)
    draw.ellipse([(width // 2 - 48, height // 2 - 64), (width // 2 + 48, height // 2 + 32)], fill=(124, 58, 237))
    label = (topic or "Visual")[:36].upper()
    draw.text((width // 2 - min(140, len(label) * 4), height // 2 + 48), label, fill=(244, 244, 245))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")
    return out_path


@dataclass
class SelectedVisualAsset:
    file_path: Path
    media_type: str  # image | video
    external_asset_id: str | None
    licence_record_id: str | None
    title: str
    keyword: str
    substituted: bool
    note: str


async def find_or_acquire_visual(
    db: AsyncSession,
    storage: StorageService,
    *,
    user_id: str,
    project_id: str,
    work_dir: Path,
    keyword: str,
    prefer_video: bool = False,
    strict_cc0_only: bool = True,
    allow_internet: bool = True,
    providers: Sequence[BaseMediaProvider] | None = None,
    resolve_dns: bool = True,
) -> SelectedVisualAsset:
    categories = ("broll", "image") if prefer_video else ("image", "broll")
    if allow_internet:
        for cat in categories:
            discovered, _ = await discover_and_acquire_media(
                db,
                storage,
                user_id=user_id,
                project_id=project_id,
                query=keyword,
                category=cat,
                strict_cc0_only=strict_cc0_only,
                providers=providers,
                resolve_dns=resolve_dns,
            )
            if discovered:
                await lock_project_asset(
                    db,
                    user_id=user_id,
                    project_id=project_id,
                    external_asset_id=discovered.asset.id,
                    licence_record_id=discovered.licence_record.id,
                    role="broll",
                )
                kind = "video" if discovered.asset.media_type in {"video", "broll"} else "image"
                return SelectedVisualAsset(
                    file_path=discovered.file_path,
                    media_type=kind,
                    external_asset_id=discovered.asset.id,
                    licence_record_id=discovered.licence_record.id,
                    title=discovered.asset.title,
                    keyword=keyword,
                    substituted=False,
                    note=f"Verified {discovered.licence_record.licence_type.upper()} visual for '{keyword}' from {discovered.asset.provider_name}.",
                )

    safe_tag = "".join(c if c.isalnum() else "_" for c in keyword.lower())[:20] or "visual"
    png_path = generate_topic_visual_card_png(work_dir / f"topic_{safe_tag}.png", keyword)
    note = f"No external CC0 image available for '{keyword}'; generated original topic graphic."
    asset, stored_path, lic = await register_internal_substitution_asset(
        db,
        storage,
        user_id=user_id,
        project_id=project_id,
        role="broll",
        title=f"AV Studio Topic Graphic: {keyword[:60]}",
        media_type="image",
        file_path=png_path,
        mime_type="image/png",
        note=note,
    )
    return SelectedVisualAsset(
        file_path=stored_path,
        media_type="image",
        external_asset_id=asset.id,
        licence_record_id=lic.id,
        title=asset.title,
        keyword=keyword,
        substituted=True,
        note=note,
    )
