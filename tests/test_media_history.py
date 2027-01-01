"""Regression tests for durable media generation history."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from nexora_core.storage import ConversationStore


class MediaHistoryTests(unittest.TestCase):
    def test_vision_job_history_survives_status_updates(self):
        with tempfile.TemporaryDirectory() as directory:
            store = ConversationStore(Path(directory) / "nexora.sqlite3")
            job_id = "vision-job-123"
            marker = [{"source": "vision"}]

            created = store.save_media_job(
                job_id, "image", "A cinematic coastal city", "queued", marker
            )
            self.assertEqual(created["status"], "queued")

            updated = store.save_media_job(
                job_id, "image", "A cinematic coastal city", "running", marker
            )
            self.assertEqual(updated["status"], "running")

            stored = store.get_media_job(job_id)
            self.assertEqual(stored["outputs"], marker)
            self.assertEqual(stored["status"], "running")

            asset_reference = [{
                "source": "vision",
                "asset_id": "b83e0d40-7d34-4d79-bc93-48c0c51c53f7",
                "filename": "b83e0d40-7d34-4d79-bc93-48c0c51c53f7.png",
                "mime_type": "image/png",
                "size": 1024,
            }]
            store.save_media_job(
                job_id, "image", "A cinematic coastal city", "completed", asset_reference
            )
            recovered = store.list_media_jobs()
            self.assertEqual(recovered[0]["job_id"], job_id)
            self.assertEqual(recovered[0]["outputs"], asset_reference)

    def test_cancelled_vision_job_status_is_valid(self):
        with tempfile.TemporaryDirectory() as directory:
            store = ConversationStore(Path(directory) / "nexora.sqlite3")
            record = store.save_media_job(
                "vision-cancelled-1", "image", "Test prompt", "cancelled",
                [{"source": "vision"}],
            )
            self.assertEqual(record["status"], "cancelled")
            self.assertEqual(store.get_media_job("vision-cancelled-1")["status"], "cancelled")


if __name__ == "__main__":
    unittest.main()
