import tempfile
import unittest
from pathlib import Path

from nexora_core.storage import ConversationStore


class MediaPresetStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = ConversationStore(Path(self.temp.name) / "nexora.sqlite3")

    def tearDown(self):
        self.temp.cleanup()

    def test_presets_persist_and_filter_by_kind(self):
        settings = {"aspect_ratio": "16:9", "width": 1024, "height": 1024, "steps": 30}
        saved = self.store.save_media_preset("Cinematic", "image", settings)
        self.assertEqual(saved["name"], "Cinematic")
        self.assertEqual(self.store.list_media_presets("image")[0]["settings"], settings)
        self.assertEqual(self.store.list_media_presets("video"), [])

    def test_preset_can_be_deleted(self):
        saved = self.store.save_media_preset("Video", "video", {"frames": 49})
        self.assertTrue(self.store.delete_media_preset(saved["id"]))
        self.assertFalse(self.store.delete_media_preset(saved["id"]))
        self.assertEqual(self.store.list_media_presets(), [])


if __name__ == "__main__":
    unittest.main()
