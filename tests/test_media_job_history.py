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

    def test_media_job_validation_and_delete(self):
        with self.assertRaises(ValueError):
            self.store.save_media_job("../bad", "image", "prompt")
        self.store.save_media_job("job_789", "image", "prompt")
        self.assertTrue(self.store.delete_media_job("job_789"))
        self.assertIsNone(self.store.get_media_job("job_789"))
        self.assertFalse(self.store.delete_media_job("job_789"))


if __name__ == "__main__":
    unittest.main()
