import unittest

from nexora_core import workflow_catalog


class WorkflowCatalogTests(unittest.TestCase):
    def test_catalog_separates_image_and_video_blueprints(self):
        images = workflow_catalog.list_workflow_blueprints("image")
        videos = workflow_catalog.list_workflow_blueprints("video")
        self.assertTrue(images)
        self.assertTrue(videos)
        self.assertTrue(all(item["kind"] == "image" for item in images))
        self.assertTrue(all(item["kind"] == "video" for item in videos))

    def test_blueprints_are_not_claimed_as_executable_or_verified(self):
        for item in workflow_catalog.list_workflow_blueprints():
            self.assertEqual(item["verification"], "blueprint_only")
            self.assertIn("requirements", item)
            self.assertIn("node_families", item)

    def test_catalog_rejects_unknown_kind(self):
        with self.assertRaises(ValueError):
            workflow_catalog.list_workflow_blueprints("audio")


if __name__ == "__main__":
    unittest.main()
