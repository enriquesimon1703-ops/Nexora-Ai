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

    def test_starter_image_workflow_is_valid_comfyui_api_graph(self):
        workflow = workflow_catalog.build_starter_image_workflow("demo.safetensors")
        from nexora_core import multimedia
        report = multimedia.validate_workflow("image", workflow)
        self.assertTrue(report["valid"])
        self.assertEqual(report["nodes"], 7)
        self.assertEqual(workflow["1"]["inputs"]["ckpt_name"], "demo.safetensors")
        self.assertEqual(workflow["2"]["inputs"]["text"], "{{PROMPT}}")
        self.assertEqual(workflow_catalog.starter_image_mapping()["width"],
                         {"node_id": "4", "input": "width"})

    def test_starter_image_workflow_rejects_checkpoint_paths(self):
        for value in ("", "../model.safetensors", "folder\\\\model.safetensors", "..", "/absolute.safetensors", "folder/../model.safetensors"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                workflow_catalog.build_starter_image_workflow(value)

    def test_starter_workflow_accepts_safe_nested_checkpoint_name(self):
        workflow = workflow_catalog.build_starter_image_workflow("sdxl/realistic.safetensors")
        self.assertEqual(workflow["1"]["inputs"]["ckpt_name"], "sdxl/realistic.safetensors")

    def test_catalog_rejects_unknown_kind(self):
        with self.assertRaises(ValueError):
            workflow_catalog.list_workflow_blueprints("audio")


if __name__ == "__main__":
    unittest.main()
