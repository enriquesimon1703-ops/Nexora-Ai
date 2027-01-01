import tempfile
import unittest
from pathlib import Path

from nexora_core.storage import ConversationStore


class MediaJobHistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.store = ConversationStore(Path(self.temp_dir.name) / "nexora.sqlite3")

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_media_job_survives_store_reopen(self):
        job = self.store.save_media_job(
            "job_123", "image", "A lighthouse at sunset", "queued", []
        )
        reopened = ConversationStore(self.store.db_path)
        saved = reopened.get_media_job("job_123")
        self.assertEqual(saved["prompt"], "A lighthouse at sunset")
        self.assertEqual(saved["kind"], "image")
        self.assertEqual(saved["status"], "queued")
        self.assertEqual(saved["created_at"], job["created_at"])

    def test_media_job_update_preserves_creation_time_and_saves_outputs(self):
        first = self.store.save_media_job("job_456", "video", "Ocean waves", "queued")
        updated = self.store.save_media_job(
            "job_456", "video", "Ocean waves", "completed",
            [{"filename": "clip.mp4", "type": "videos"}]
        )
        self.assertEqual(updated["created_at"], first["created_at"])
        self.assertEqual(self.store.get_media_job("job_456")["outputs"][0]["filename"], "clip.mp4")
        self.assertEqual(self.store.list_media_jobs()[0]["status"], "completed")

    def test_media_asset_persists_searches_and_deletes(self):
        asset_id = "4f64e92d-a9c0-4f1f-9c0d-0a2e6b20f2f8"
        asset = self.store.save_media_asset(
            asset_id, "job_123", "image", "A lighthouse at sunset",
            asset_id + ".png", "image/png", 1234
        )
        reopened = ConversationStore(self.store.db_path)
        self.assertEqual(reopened.get_media_asset(asset_id)["filename"], asset["filename"])
        self.assertEqual(reopened.list_media_assets(kind="image")[0]["id"], asset_id)
        self.assertEqual(reopened.list_media_assets(query="lighthouse")[0]["prompt"], "A lighthouse at sunset")
        self.assertEqual(reopened.list_media_assets(kind="video"), [])
        self.assertTrue(reopened.delete_media_asset(asset_id))
        self.assertIsNone(reopened.get_media_asset(asset_id))

    def test_media_asset_rejects_unsafe_filename_and_type(self):
        asset_id = "4f64e92d-a9c0-4f1f-9c0d-0a2e6b20f2f8"
        with self.assertRaises(ValueError):
            self.store.save_media_asset(
                asset_id, "job_123", "image", "prompt", "../outside.png", "image/png", 100
            )
        with self.assertRaises(ValueError):
            self.store.save_media_asset(
                asset_id, "job_123", "image", "prompt", asset_id + ".mp4", "video/mp4", 100
            )

    def test_media_asset_schema_migrates_existing_library(self):
        import sqlite3
        legacy_path = Path(self.temp_dir.name) / "legacy.sqlite3"
        with sqlite3.connect(legacy_path) as db:
            db.execute("""CREATE TABLE media_assets (
                id TEXT PRIMARY KEY, job_id TEXT NOT NULL, kind TEXT NOT NULL,
                prompt TEXT NOT NULL, filename TEXT NOT NULL UNIQUE, mime_type TEXT NOT NULL,
                size INTEGER NOT NULL, created_at TEXT NOT NULL
            )""")
            db.execute("""INSERT INTO media_assets VALUES(?,?,?,?,?,?,?,?)""", (
                "4f64e92d-a9c0-4f1f-9c0d-0a2e6b20f2f8", "job_123", "image",
                "Legacy image", "4f64e92d-a9c0-4f1f-9c0d-0a2e6b20f2f8.png",
                "image/png", 100, "2026-01-01T00:00:00+00:00"
            ))
        migrated = ConversationStore(legacy_path)
        asset = migrated.get_media_asset("4f64e92d-a9c0-4f1f-9c0d-0a2e6b20f2f8")
        self.assertFalse(asset["is_favorite"])
        self.assertEqual(asset["tags"], [])
        self.assertEqual(asset["collections"], [])

    def test_media_asset_favorites_tags_and_collections_survive_reopen(self):
        asset_id = "4f64e92d-a9c0-4f1f-9c0d-0a2e6b20f2f8"
        self.store.save_media_asset(asset_id, "job_123", "image", "Mountain lake",
                                    asset_id + ".png", "image/png", 100)
        collection = self.store.create_media_collection("Paisajes")
        updated = self.store.update_media_asset_metadata(
            asset_id, True, ["Naturaleza", "Montaña", "naturaleza"], [collection["id"]]
        )
        self.assertTrue(updated["is_favorite"])
        self.assertEqual(updated["tags"], ["Naturaleza", "Montaña"])
        self.assertEqual(updated["collections"][0]["name"], "Paisajes")
        reopened = ConversationStore(self.store.db_path)
        self.assertEqual(reopened.list_media_assets(favorite=True)[0]["id"], asset_id)
        self.assertEqual(reopened.list_media_assets(tag="montaña")[0]["id"], asset_id)
        self.assertEqual(reopened.list_media_assets(collection_id=collection["id"])[0]["id"], asset_id)
        self.assertEqual(reopened.list_media_collections()[0]["asset_count"], 1)
        self.assertTrue(reopened.delete_media_collection(collection["id"]))
        self.assertEqual(reopened.get_media_asset(asset_id)["collections"], [])

    def test_media_asset_metadata_rejects_invalid_tags_and_collections(self):
        asset_id = "4f64e92d-a9c0-4f1f-9c0d-0a2e6b20f2f8"
        self.store.save_media_asset(asset_id, "job_123", "image", "Mountain lake",
                                    asset_id + ".png", "image/png", 100)
        with self.assertRaises(ValueError):
            self.store.update_media_asset_metadata(asset_id, True, ["x" * 31], [])
        with self.assertRaises(ValueError):
            self.store.update_media_asset_metadata(asset_id, True, ["valid"], ["missing"])

    def test_media_job_validation_and_delete(self):
        with self.assertRaises(ValueError):
            self.store.save_media_job("../bad", "image", "prompt")
        self.store.save_media_job("job_789", "image", "prompt")
        self.assertTrue(self.store.delete_media_job("job_789"))
        self.assertIsNone(self.store.get_media_job("job_789"))
        self.assertFalse(self.store.delete_media_job("job_789"))


if __name__ == "__main__":
    unittest.main()
