"""Disposable SQLite and temporary storage only."""
import pytest

from av_backend.database.models import Project, ProjectConversation, SourceMedia, ProcessingJob
from av_backend.database.session import session_scope
from av_backend.services.storage_service import StorageService
from backend.tests.test_end_to_end_scenarios import _register_and_login


@pytest.mark.asyncio
async def test_manage_projects(test_app):
    _, client, _ = test_app
    owner, _ = await _register_and_login(client, "owner@example.com")
    other, _ = await _register_and_login(client, "other@example.com")
    base = "/api/v1/projects"
    async def create(headers, title):
        return (await client.post(base, headers=headers, json={"title": title})).json()["id"]

    first = await create(owner, "One")
    second = await create(owner, "Two")
    third = await create(owner, "Three")
    foreign = await create(other, "Private")
    storage = StorageService()
    async with session_scope() as db:
        uid = (await db.get(Project, first)).user_id
        key, digest, size = storage.store_bytes(b"test data", uid, "sources", "clip.mp4", "fixture")
        db.add(SourceMedia(user_id=uid, project_id=first, media_type="video", original_filename="clip.mp4",
                           mime_type="video/mp4", file_size_bytes=size, sha256_checksum=digest, storage_key=key))
        for pid in (first, second):
            db.add(ProjectConversation(user_id=uid, project_id=pid, role="user", message_text="test"))
        db.add(ProcessingJob(user_id=uid, project_id=third, job_type="edit", status="running"))

    async def manage(ids, action="delete-projects"):
        return (await client.post(base + "/manage/" + action, headers=owner, json=ids)).status_code

    async def messages(pid):
        return (await client.get(f"{base}/{pid}/conversation", headers=owner)).json()

    assert await manage([]) == 400
    assert await manage([first, foreign]) == 404
    assert await manage([foreign], "clear-chats") == 404
    assert await manage([first, third]) == 409
    assert len(await messages(first)) == 1
    assert await manage([first], "clear-chats") == 200
    assert await messages(first) == []
    assert len(await messages(second)) == 1
    assert storage.resolve_key(key).is_file()
    assert await manage([first, second], "clear-chats") == 200
    assert await messages(second) == []
    assert await manage([first]) == 200
    assert not storage.resolve_key(key).exists()
    assert (await client.get(f"{base}/{second}", headers=owner)).status_code == 200
    fourth = await create(owner, "Four")
    assert await manage([second, fourth]) == 200
    assert [p["id"] for p in (await client.get(base, headers=owner)).json()] == [third]
    assert (await client.get(f"{base}/{foreign}", headers=other)).status_code == 200
