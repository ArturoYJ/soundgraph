"""Recoverable Mongo -> graph registration; no listens and no compensating deletes."""
import asyncio
import hashlib
import json
import logging
import unicodedata

from backend.errors import ApiError
from backend.schemas import SongRegistration
from scripts.storage import DATABASE_ERRORS

log = logging.getLogger("soundgraph.catalog")


def normalized(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def identity(payload):
    artists = sorted({normalized(c["name"]) for c in payload["editorial"].get("credits", [])
                      if normalized(c["role"]) == "artista"})
    if not artists:
        raise ApiError(422, "artist_required", "Incluye al menos un crédito con rol artista.")
    text = json.dumps([normalized(payload["title"]), artists], ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def synchronize(record, catalog, graph, registrations):
    if record["status"] == "ready":
        return True
    try:
        registrations.touch(record["_id"])
        catalog.insert_song(record["songId"], record["payload"])
        graph.ensure_song(record["songId"])
        registrations.complete(record["_id"])
        return True
    except DATABASE_ERRORS as error:
        log.warning("song_registration_pending song_id=%s type=%s", record["songId"], type(error).__name__)
        return False


def create(payload, key, catalog, graph, registrations):
    data = payload.model_dump()
    for credit in data["editorial"]["credits"]:
        if normalized(credit["role"]) == "artista":
            credit["role"] = "artista"
    # Mongo's validator rejects explicitly empty optional lists.
    if not data["editorial"]["notes"]:
        del data["editorial"]["notes"]
    fingerprint = identity(data)
    previous = registrations.find_request(key)
    if previous:
        record = registrations.check(previous, key, data)
        fresh = False
    else:
        for doc in catalog.identity_documents():
            try:
                duplicate = identity(doc) == fingerprint
            except ApiError:  # Legacy editorial documents may contain only notes.
                duplicate = False
            if duplicate:
                # An interrupted/concurrent request may already have inserted its ficha.
                previous = registrations.find_request(key)
                if previous:
                    break
                raise ApiError(409, "song_duplicate", "Ya existe una canción con ese título y artistas.")
        record, fresh = registrations.reserve(fingerprint, key, data)
    ready = synchronize(record, catalog, graph, registrations)
    return SongRegistration(songId=record["songId"], status="ready" if ready else "pending"), (201 if fresh else 200) if ready else 202


async def recover(catalog, graph, registrations, stop):
    def batch():
        for record in registrations.pending():
            if stop.is_set():
                break
            synchronize(record, catalog, graph, registrations)
    while not stop.is_set():
        try:
            await asyncio.to_thread(batch)
        except DATABASE_ERRORS as error:
            log.warning("song_recovery_unavailable type=%s", type(error).__name__)
        try:
            await asyncio.wait_for(stop.wait(), timeout=15)
        except TimeoutError:
            pass
