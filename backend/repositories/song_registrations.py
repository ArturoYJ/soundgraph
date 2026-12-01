"""Durable reservations. Identity and request keys arbitrate concurrent requests."""
from datetime import datetime, timezone
from uuid import uuid4

from pymongo.errors import DuplicateKeyError
from pymongo.write_concern import WriteConcern

from backend.errors import ApiError


class RegistrationRepository:
    def __init__(self, client):
        self.records = client.soundgraph.get_collection(
            "song_registrations", write_concern=WriteConcern(w=1, j=True))

    def reserve(self, identity, request_key, payload):
        self.records.create_index("requestKey", unique=True)
        self.records.create_index("songId", unique=True)
        previous = self.records.find_one({"requestKey": request_key})
        if previous:
            return self.check(previous, request_key, payload), False
        record = {"_id": identity, "requestKey": request_key, "payload": payload,
                  "songId": "c-" + uuid4().hex, "status": "pending",
                  "attemptedAt": datetime.now(timezone.utc)}
        try:
            self.records.insert_one(record)
            return record, True
        except DuplicateKeyError:
            previous = self.records.find_one({"$or": [{"_id": identity}, {"requestKey": request_key}]})
            if previous is None:
                raise
            return self.check(previous, request_key, payload), False

    @staticmethod
    def check(record, key, payload):
        if record["requestKey"] != key:
            raise ApiError(409, "song_duplicate", "Ya existe una canción con ese título y artistas.")
        if record["payload"] != payload:
            raise ApiError(409, "idempotency_conflict", "Este intento ya se utilizó con otros datos.")
        return record

    def find_request(self, key):
        return self.records.find_one({"requestKey": key})

    def pending(self, limit=10):
        return list(self.records.find({"status": "pending"}).sort("attemptedAt", 1).limit(limit))

    def touch(self, identity):
        self.records.update_one({"_id": identity, "status": "pending"},
                                {"$set": {"attemptedAt": datetime.now(timezone.utc)}})

    def complete(self, identity):
        self.records.update_one({"_id": identity}, {"$set": {"status": "ready"}})
