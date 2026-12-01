import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from neo4j.exceptions import ServiceUnavailable

from backend.errors import ApiError
from backend.repositories.music import CatalogRepository, GraphRepository
from backend.repositories.song_registrations import RegistrationRepository
from backend.schemas import SongInput
from backend.services.catalog import create, recover
from scripts.check_references import collect_issues
from scripts.storage import open_stores

pytestmark = pytest.mark.skipif(os.getenv("SOUNDGRAPH_ISOLATED_TEST") != "1", reason="Requires isolated stores")


@pytest.fixture
def resources():
    with open_stores() as stores:
        cat = CatalogRepository(stores.mongo.client)
        reg = RegistrationRepository(stores.mongo.client)
        graph = GraphRepository(stores.graph)
        title = "Registration test " + uuid4().hex
        payload = SongInput(title=title, editorial={"credits": [{"name": "Test artist", "role": "artista"}]})
        try:
            yield stores, cat, reg, graph, payload
        finally:
            rows = list(reg.records.find({"payload.title": title}))
            for row in rows:
                stores.graph.execute_query("MATCH (s:Cancion {songId:$id}) DETACH DELETE s", id=row["songId"], database_="neo4j")
                cat.songs.delete_one({"_id": row["songId"]})
            reg.records.delete_many({"payload.title": title})


def test_concurrent_retry_and_duplicate(resources):
    stores, cat, reg, graph, payload = resources
    key = str(uuid4())
    def submit(_):
        return create(payload, key, cat, graph, reg)
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(submit, range(6)))
    assert len({r.songId for r, _ in results}) == 1
    assert all(r.status == "ready" for r, _ in results)
    with pytest.raises(ApiError) as error:
        create(payload, str(uuid4()), cat, graph, reg)
    assert error.value.status == 409
    altered = payload.model_copy(update={"title": payload.title + " changed"})
    with pytest.raises(ApiError) as error:
        create(altered, key, cat, graph, reg)
    assert error.value.code == "idempotency_conflict"
    song = results[0][0].songId
    assert cat.songs.count_documents({"_id": song}) == 1
    records, _, _ = stores.graph.execute_query("MATCH (s:Cancion {songId:$id}) OPTIONAL MATCH ()-[r:`ESCUCHÓ`]->(s) RETURN count(DISTINCT s) AS songs, count(r) AS listens", id=song, database_="neo4j")
    assert (records[0]["songs"], records[0]["listens"]) == (1, 0)
    assert not collect_issues(stores)


def test_pending_hidden_and_recovery_preserves_editorial(resources):
    stores, cat, reg, graph, payload = resources
    broken = MagicMock()
    broken.ensure_song.side_effect = ServiceUnavailable("offline")
    key = str(uuid4())
    result, status = create(payload, key, cat, broken, reg)
    assert status == 202 and result.status == "pending"
    assert not cat.exists(result.songId)
    assert cat.find_song(result.songId) is None
    assert cat.by_ids([result.songId]) == {}
    page = cat.list_songs(None, 50)
    assert next(s for s in page.items if s.songId == result.songId).registrationStatus == "pending"
    # A fresh recovery loop (as on restart), concurrently with a request retry.
    async def recover_once():
        stop = asyncio.Event()
        task = asyncio.create_task(recover(cat, graph, reg, stop))
        for _ in range(100):
            if reg.find_request(key)["status"] == "ready":
                break
            await asyncio.sleep(.05)
        stop.set()
        await task
    with ThreadPoolExecutor(max_workers=2) as pool:
        background = pool.submit(asyncio.run, recover_once())
        retry = pool.submit(create, payload, key, cat, graph, reg)
        background.result()
        assert retry.result()[0].status == "ready"
    cat.songs.update_one({"_id": result.songId}, {"$set": {"editorial.notes": [{"text": "Edited", "source": "Test"}]}})
    create(payload, key, cat, graph, reg)
    assert cat.find_song(result.songId).editorial.notes[0].text == "Edited"
    assert not collect_issues(stores)


def test_distinct_concurrent_requests_reserve_one_identity(resources):
    stores, cat, reg, graph, payload = resources
    def submit(_):
        try:
            result, status = create(payload, str(uuid4()), cat, graph, reg)
            return status, result.songId
        except ApiError as error:
            return error.status, None
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(submit, range(6)))
    assert sum(status == 201 for status, _ in results) == 1
    assert sum(status == 409 for status, _ in results) == 5
    assert reg.records.count_documents({"payload.title": payload.title}) == 1
    assert cat.songs.count_documents({"title": payload.title}) == 1
    assert not collect_issues(stores)


def test_seed_catalog_duplicate_is_rejected(resources):
    _, cat, reg, graph, _ = resources
    payload = SongInput(title="  so WHAT  ", editorial={"credits": [{"name": "MILES   DAVIS", "role": "artista"}]})
    with pytest.raises(ApiError) as error:
        create(payload, str(uuid4()), cat, graph, reg)
    assert error.value.code == "song_duplicate"
