"""Full HTTP regression plus catalog registration, only on soundgraph-test:18080."""
import subprocess
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import test_api as regression


class CatalogApiTests(regression.ApiTests):
    def editor(self):
        return self.login("p-editor", "DEMO_CODE_EDITOR")

    def cleanup_songs(self, title):
        program = """
import sys
from scripts.storage import open_stores
with open_stores() as s:
    rows = list(s.mongo.song_registrations.find({'payload.title':sys.argv[1]}))
    for r in rows:
        s.graph.execute_query('MATCH (c:Cancion {songId:$id}) DETACH DELETE c',id=r['songId'],database_='neo4j')
        s.mongo.songs.delete_one({'_id':r['songId']})
    s.mongo.song_registrations.delete_many({'payload.title':sys.argv[1]})
"""
        subprocess.run((*regression.SQL_COMPOSE, "run", "--rm", "--no-deps", "tools", "python", "-c", program, title),
                       cwd=regression.ROOT, check=True, capture_output=True)

    def body(self):
        return {"title": "HTTP catalog " + uuid4().hex, "editorial": {
            "credits": [{"name": "HTTP artist", "role": "artista"}],
            "notes": [{"text": "Test note", "source": "Isolated test"}]}}

    def test_08_catalog_authorization_and_validation(self):
        body, headers = self.body(), {"Idempotency-Key": str(uuid4())}
        self.assertEqual(regression.Client().send("POST", regression.BASE + "/songs", body, headers)[0], 401)
        self.assertEqual(self.login().send("POST", regression.BASE + "/songs", body, headers)[0], 403)
        editor = self.editor()
        self.assertEqual(editor.send("POST", regression.BASE + "/songs", body)[0], 422)
        self.assertEqual(editor.send("POST", regression.BASE + "/songs", {**body, "title": " "}, headers)[0], 422)
        body["editorial"]["credits"][0]["role"] = "compositor"
        self.assertEqual(editor.send("POST", regression.BASE + "/songs", body, headers)[0], 422)
        body["editorial"]["credits"][0]["role"] = "artista"
        headers["Origin"] = "http://other.example"
        self.assertEqual(editor.send("POST", regression.BASE + "/songs", body, headers)[0], 403)

    def test_09_catalog_concurrent_creation_and_persistence(self):
        editor, body = self.editor(), self.body()
        headers = {"Idempotency-Key": str(uuid4())}
        try:
            def create(_):
                return editor.send("POST", regression.BASE + "/songs", body, headers)
            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(create, range(4)))
            self.assertTrue(all(s in (200, 201) for s, _, _ in results), results)
            ids = {b["songId"] for _, b, _ in results}
            self.assertEqual(len(ids), 1)
            song_id = ids.pop()
            self.assertRegex(song_id, r"^c-[a-f0-9]{32}$")
            self.assertEqual(editor.send("POST", regression.BASE + "/songs", body, {"Idempotency-Key": str(uuid4())})[0], 409)
            self.assertEqual(editor.send("POST", regression.BASE + "/songs", {**body, "title": body["title"] + " changed"}, headers)[0], 409)
            detail = editor.send("GET", regression.BASE + "/songs/" + song_id + "/editorial")
            self.assertEqual(detail[0], 200)
            self.assertEqual(detail[1]["title"], body["title"])
            self.assertEqual(self.editor().send("GET", regression.BASE + "/songs/" + song_id + "/editorial")[1], detail[1])
            recommendations = self.login().send("GET", regression.BASE + "/recommendations")[1]
            self.assertNotIn(song_id, [r["song"]["songId"] for r in recommendations["items"]])
        finally:
            self.cleanup_songs(body["title"])

    def test_10_catalog_pending_survives_api_restart(self):
        editor, body = self.editor(), self.body()
        headers = {"Idempotency-Key": str(uuid4())}
        subprocess.run((*regression.SQL_COMPOSE, "stop", "neo4j"), cwd=regression.ROOT, check=True, capture_output=True)
        try:
            status, result, _ = editor.send("POST", regression.BASE + "/songs", body, headers)
            self.assertEqual((status, result["status"]), (202, "pending"))
            song_id = result["songId"]
            self.assertEqual(editor.send("GET", regression.BASE + "/songs/" + song_id + "/editorial")[0], 404)
            self.assertEqual(self.login().send("PUT", regression.BASE + "/playlists/pl-ana-demo/tracks/" + song_id)[0], 404)
            page = editor.send("GET", regression.BASE + "/songs?limit=50")[1]
            self.assertEqual(next(s for s in page["items"] if s["songId"] == song_id)["registrationStatus"], "pending")
            subprocess.run((*regression.SQL_COMPOSE, "restart", "api"), cwd=regression.ROOT, check=True, capture_output=True)
        finally:
            subprocess.run((*regression.SQL_COMPOSE, "up", "-d", "--wait", "--wait-timeout", "100", "neo4j"),
                           cwd=regression.ROOT, check=True, capture_output=True)
        try:
            deadline = time.monotonic() + 75
            while True:
                status, _, _ = editor.send("GET", regression.BASE + "/songs/" + song_id + "/editorial")
                if status == 200:
                    break
                if time.monotonic() > deadline:
                    self.fail("Pending registration was not recovered after restart")
                time.sleep(1)
            retry = editor.send("POST", regression.BASE + "/songs", body, headers)
            self.assertEqual((retry[0], retry[1]), (200, {"songId": song_id, "status": "ready"}))
        finally:
            self.cleanup_songs(body["title"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
