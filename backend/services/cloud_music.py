"""Resolve authorized tracks on the server. Exports use the saved ID, never a new search."""

from sqlalchemy import select

from av_backend.database.models import AIGeneratedAsset


async def find_track(db, user_id, asset_id=None):
    query = select(AIGeneratedAsset).where(
        AIGeneratedAsset.user_id == user_id,
        AIGeneratedAsset.asset_type == "music",
        AIGeneratedAsset.status == "completed",
        AIGeneratedAsset.storage_key.is_not(None),
    )
    if asset_id is not None:
        query = query.where(AIGeneratedAsset.id == asset_id)
    return await db.scalar(query.order_by(AIGeneratedAsset.created_at.desc(), AIGeneratedAsset.id.desc()).limit(1))


async def resolve_track(db, user_id, storage, sources, operation):
    key = operation.source_id
    if key and operation.source == "generated_music":
        asset = await find_track(db, user_id, key)
        if not asset:
            raise ValueError("Cloud track unavailable. Select another song.")
        sources[key] = (storage.resolve_key(asset.storage_key), "audio", {})
    if not key or key not in sources or sources[key][1] != "audio" or not sources[key][0].is_file():
        raise ValueError("Selected track unavailable. Attach the audio file again.")
    return sources[key][0]
