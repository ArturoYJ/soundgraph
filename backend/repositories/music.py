from neo4j import Query
from pymongo import ReturnDocument
from pymongo.write_concern import WriteConcern

from backend.schemas import Song, SongPage, SongSummary
from scripts.storage import DATABASE_DIR

RECOMMENDATIONS_QUERY = (DATABASE_DIR / "neo4j/queries/recommendations.cypher").read_text(encoding="utf-8")


class CatalogRepository:
    def __init__(self, client):
        self.client = client
        self.songs = client.soundgraph.songs

    @staticmethod
    def song(document):
        return Song(songId=document["_id"], title=document["title"], editorial=document["editorial"])

    def ready(self):
        self.client.admin.command("ping")

    def by_ids(self, song_ids):
        if not song_ids:
            self.ready()
            return {}
        documents = list(self.songs.find({"_id": {"$in": list(song_ids)}}))
        pending = self.pending_ids()
        return {doc["_id"]: self.song(doc) for doc in documents
                if doc["_id"] not in pending}

    def pending_ids(self):
        return {row["songId"] for row in self.client.soundgraph.song_registrations.find(
            {"status": "pending"}, {"songId": 1})}

    def identity_documents(self):
        return self.songs.find({}, {"title": 1, "editorial.credits": 1})

    def insert_song(self, song_id, payload):
        self.songs.with_options(write_concern=WriteConcern(w=1, j=True)).update_one(
            {"_id": song_id}, {"$setOnInsert": payload}, upsert=True)

    def exists(self, song_id):
        return self.songs.find_one({"_id": song_id}, {"_id": 1}) is not None and song_id not in self.pending_ids()

    def list_songs(self, after, limit):
        criteria = {"_id": {"$gt": after}} if after is not None else {}
        documents = list(self.songs.find(criteria, {"title": 1}).sort("_id", 1).limit(limit + 1))
        pending = self.pending_ids()
        return SongPage(
            items=[SongSummary(songId=doc["_id"], title=doc["title"],
                               **({"registrationStatus": "pending"} if doc["_id"] in pending else {}))
                   for doc in documents[:limit]],
            nextAfter=documents[limit - 1]["_id"] if len(documents) > limit else None,
        )

    def find_song(self, song_id):
        document = self.songs.find_one({"_id": song_id})
        if song_id in self.pending_ids():
            return None
        return self.song(document) if document else None

    def replace_notes(self, song_id, notes):
        if self.find_song(song_id) is None:
            return None
        document = self.songs.find_one_and_update(
            {"_id": song_id}, {"$set": {"editorial.notes": [note.model_dump() for note in notes]}},
            return_document=ReturnDocument.AFTER,
        )
        return self.song(document) if document else None


class GraphRepository:
    def __init__(self, driver):
        self.driver = driver

    def ready(self):
        # RETURN 1 can succeed before the recommendation plan has compiled after
        # a restart. Exercise the real read (including its timeout) before 200.
        self.recommendations("p-ana-main", 1)

    def ensure_profile(self, profile_id):
        # One attempt: SQL retains the pending flag, so retrying a managed
        # transaction here only delays sign-in while a dependency is offline.
        with self.driver.session(database="neo4j") as session:
            session.run(
                Query("MERGE (:Perfil {profileId: $profile_id})", timeout=4),
                profile_id=profile_id,
            ).consume()

    def ensure_song(self, song_id):
        with self.driver.session(database="neo4j") as session:
            session.run(Query("MERGE (:Cancion {songId: $song_id})", timeout=4),
                        song_id=song_id).consume()

    def recommendations(self, profile_id, limit):
        records, _, _ = self.driver.execute_query(
            Query(RECOMMENDATIONS_QUERY, timeout=4), profile_id=profile_id, limit=limit,
            database_="neo4j", routing_="r",
        )
        return [(row["song_id"], row["affinity"]) for row in records]
