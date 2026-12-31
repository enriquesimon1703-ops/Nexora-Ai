import tempfile
import unittest
from pathlib import Path

from nexora_core.storage import ConversationStore


class MediaWorkflowProfileStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = ConversationStore(Path(self.temp.name) / "nexora.sqlite3")

    def tearDown(self):
        self.temp.cleanup()

    def test_profiles_persist_and_filter_by_kind(self):
        graph = {"1": {"class_type": "CLIPTextEncode", "inputs": {"text": "{{PROMPT}}"}}}
        saved = self.store.save_media_workflow("SDXL base", "image", graph)
        self.assertEqual(saved["name"], "SDXL base")
        self.assertEqual(self.store.list_media_workflows("image")[0]["workflow"], graph)
        self.assertEqual(self.store.list_media_workflows("video"), [])

    def test_profile_can_be_deleted(self):
        graph = {"1": {"inputs": {"text": "{{PROMPT}}"}}}
        saved = self.store.save_media_workflow("Video profile", "video", graph)
        self.assertTrue(self.store.delete_media_workflow(saved["id"]))
        self.assertFalse(self.store.delete_media_workflow(saved["id"]))
        self.assertEqual(self.store.list_media_workflows(), [])


if __name__ == "__main__":
    unittest.main()
