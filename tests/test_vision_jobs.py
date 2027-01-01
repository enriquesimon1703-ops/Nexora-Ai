from __future__ import annotations

import threading
import unittest

from nexora_core.vision_jobs import VisionJobError, VisionJobManager


class VisionJobManagerTests(unittest.TestCase):
    def test_serializes_jobs_and_consumes_result_once(self):
        entered = threading.Event()
        release = threading.Event()

        def generator(prompt, cancel_event=None, **options):
            entered.set()
            release.wait(2)
            return {"image_bytes": b"png-data", "mime_type": "image/png"}

        manager = VisionJobManager(generator)
        job = manager.start("a landscape")
        self.assertTrue(entered.wait(1))
        self.assertEqual(manager.snapshot()["status"], "running")
        with self.assertRaises(VisionJobError):
            manager.start("another image")
        release.set()
        thread = manager._thread
        thread.join(2)
        self.assertEqual(manager.snapshot()["status"], "completed")
        self.assertTrue(manager.snapshot()["result_ready"])
        preview = manager.take_result(job["job_id"])
        self.assertEqual(preview["image_bytes"], b"png-data")
        manager.restore_result(job["job_id"], preview)
        self.assertTrue(manager.snapshot()["result_ready"])
        self.assertEqual(manager.take_result(job["job_id"])["image_bytes"], b"png-data")
        self.assertIsNone(manager.take_result(job["job_id"]))
        manager.clear(job["job_id"])
        self.assertEqual(manager.snapshot()["status"], "idle")

    def test_cancel_sets_event_and_job_finishes_cancelled(self):
        started = threading.Event()

        def generator(prompt, cancel_event=None, **options):
            started.set()
            cancel_event.wait(2)
            return {"image_bytes": b"discard-me", "mime_type": "image/png"}

        manager = VisionJobManager(generator)
        job = manager.start("test")
        self.assertTrue(started.wait(1))
        manager.cancel(job["job_id"])
        manager._thread.join(2)
        self.assertEqual(manager.snapshot()["status"], "cancelled")
        self.assertIsNone(manager.take_result(job["job_id"]))

    def test_generator_failure_does_not_leak_exception_details(self):
        def generator(prompt, **options):
            raise RuntimeError("private path or prompt details")

        manager = VisionJobManager(generator)
        job = manager.start("test")
        manager._thread.join(2)
        snapshot = manager.snapshot()
        self.assertEqual(snapshot["status"], "failed")
        self.assertEqual(snapshot["error"], "La generación local no pudo completarse.")
        self.assertNotIn("private path", str(snapshot))

    def test_rejects_empty_prompt(self):
        manager = VisionJobManager(lambda *_args, **_kwargs: {})
        with self.assertRaises(VisionJobError):
            manager.start("   ")


if __name__ == "__main__":
    unittest.main()
