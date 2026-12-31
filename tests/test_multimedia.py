import json
import os
import unittest
from unittest.mock import patch

from nexora_core import multimedia


class MultimediaBridgeTests(unittest.TestCase):
    def test_local_media_redirects_are_disabled(self):
        handler = multimedia._NoRedirectHandler()
        self.assertIsNone(handler.redirect_request(
            None, None, 302, "Found", {}, "https://example.com/collect"
        ))

    def test_remote_comfyui_url_is_rejected(self):
        with patch.dict(os.environ, {"NEXORA_COMFYUI_URL": "https://example.com"}):
            with self.assertRaises(multimedia.MediaEngineError):
                multimedia.engine_status()

    def test_prompt_placeholder_is_replaced_recursively(self):
        source = {"1": {"inputs": {"text": "{{PROMPT}}"}}}
        self.assertEqual(multimedia._replace_prompt(source, "a landscape"),
                         {"1": {"inputs": {"text": "a landscape"}}})

    def test_workflow_validation_reports_nodes_and_prompt_location(self):
        result = multimedia.validate_workflow("image", {
            "1": {"class_type": "CLIPTextEncode", "inputs": {"text": "{{PROMPT}}"}}
        })
        self.assertTrue(result["valid"])
        self.assertEqual(result["nodes"], 1)
        self.assertEqual(result["prompt_nodes"], ["1"])

    def test_workflow_validation_rejects_prompt_outside_inputs(self):
        with self.assertRaises(multimedia.MediaEngineError):
            multimedia.validate_workflow("image", {
                "1": {"class_type": "CLIPTextEncode", "inputs": {"text": "fixed"},
                      "title": "{{PROMPT}}"}
            })

    def test_workflow_validation_rejects_malformed_node(self):
        with self.assertRaises(multimedia.MediaEngineError):
            multimedia.validate_workflow("video", {"1": {"class_type": "SaveVideo"}})

    def test_submission_requires_prompt_placeholder(self):
        with patch.object(multimedia, "_request") as request:
            with self.assertRaises(multimedia.MediaEngineError):
                multimedia.submit_workflow("image", "a landscape", {"1": {"inputs": {"text": "fixed"}}})
            request.assert_not_called()

    def test_submission_queues_local_workflow(self):
        with patch.object(multimedia, "_request", return_value={"prompt_id": "job-123"}) as request:
            result = multimedia.submit_workflow("video", "A calm ocean", {
                "1": {"inputs": {"text": "{{PROMPT}}"}}
            })
        self.assertEqual(result["job_id"], "job-123")
        self.assertEqual(result["kind"], "video")
        self.assertEqual(request.call_args.args[0], "/prompt")
        self.assertEqual(request.call_args.args[1]["prompt"]["1"]["inputs"]["text"], "A calm ocean")

    def test_output_fetch_rejects_invalid_filename(self):
        with patch.object(multimedia, "job_status", return_value={
            "status": "completed", "outputs": [{"filename": "../secret.txt", "subfolder": "", "type_hint": "output"}]
        }):
            with self.assertRaises(multimedia.MediaEngineError):
                multimedia.fetch_output("job-123", 0)

    def test_output_fetch_only_allows_completed_job_and_image_types(self):
        with patch.object(multimedia, "job_status", return_value={
            "status": "running", "outputs": [{"filename": "image.png", "subfolder": "", "type_hint": "output"}]
        }):
            with self.assertRaises(multimedia.MediaEngineError):
                multimedia.fetch_output("job-123", 0)

    def test_job_id_rejects_path_traversal(self):
        with self.assertRaises(multimedia.MediaEngineError):
            multimedia.job_status("../secrets")


if __name__ == "__main__":
    unittest.main()
