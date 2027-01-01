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
            result = multimedia.engine_status()
        self.assertFalse(result["available"])
        self.assertIn("localhost", result["error"])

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

    def test_workflow_inspection_reports_models_nodes_and_linked_inputs(self):
        report = multimedia.inspect_workflow("image", {
            "1": {"class_type": "CheckpointLoaderSimple", "inputs": {
                "ckpt_name": "sample-model.safetensors"
            }},
            "2": {"class_type": "KSampler", "inputs": {
                "steps": 30, "model": ["1", 0]
            }},
            "3": {"class_type": "CLIPTextEncode", "inputs": {"text": "{{PROMPT}}"}},
            "4": {"class_type": "SaveImage", "inputs": {"images": ["2", 0]}}
        })
        self.assertTrue(report["valid"])
        self.assertEqual(report["node_count"], 4)
        self.assertEqual(report["linked_inputs"], 2)
        self.assertEqual(report["model_references"][0]["value"], "sample-model.safetensors")
        self.assertTrue(report["possible_components"]["checkpoint_loaders"])
        self.assertTrue(report["possible_components"]["samplers"])
        self.assertTrue(report["possible_components"]["output_nodes"])
        self.assertIn("sample-model.safetensors", report["model_references"][0]["value"])

    def test_workflow_inspection_marks_external_node_candidates_without_claiming_installation(self):
        report = multimedia.inspect_workflow("video", {
            "1": {"class_type": "VHS_VideoCombine", "inputs": {"frame_rate": 24}},
            "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "{{PROMPT}}"}}
        })
        self.assertIn("VHS_VideoCombine", report["custom_node_candidates"])
        self.assertTrue(report["possible_components"]["video_nodes"])
        self.assertTrue(any("no confirman" in item for item in report["limitations"]))

    def test_workflow_inspection_rejects_malformed_workflow(self):
        with self.assertRaises(multimedia.MediaEngineError):
            multimedia.inspect_workflow("image", {"1": {"inputs": {"text": "fixed"}}})

    def test_dependency_check_confirms_local_checkpoint_and_node(self):
        workflow = {
            "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "base.safetensors"}},
            "2": {"class_type": "KSampler", "inputs": {"model": ["1", 0]}},
            "3": {"class_type": "CLIPTextEncode", "inputs": {"text": "{{PROMPT}}"}}
        }
        with patch.object(multimedia, "engine_status", return_value={"available": True}), \
             patch.object(multimedia, "_request_json", side_effect=[
                 ["base.safetensors", "other.safetensors"],
                 {"CLIPTextEncode": {"input": {}}},
                 {"CheckpointLoaderSimple": {"input": {}}},
                 {"KSampler": {"input": {}}}
             ]):
            result = multimedia.check_workflow_dependencies("image", workflow)
        self.assertEqual(result["models"][0]["status"], "available")
        self.assertEqual(result["summary"]["models_found"], 1)
        self.assertEqual(result["summary"]["nodes_found"], 3)

    def test_dependency_check_normalizes_windows_model_paths(self):
        workflow = {
            "1": {"class_type": "CheckpointLoaderSimple", "inputs": {
                "ckpt_name": r"folder\base.safetensors"
            }},
            "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "{{PROMPT}}"}}
        }
        with patch.object(multimedia, "engine_status", return_value={"available": True}), \
             patch.object(multimedia, "_request_json", side_effect=[
                 ["base.safetensors"],
                 {"CLIPTextEncode": {"input": {}}},
                 {"CheckpointLoaderSimple": {"input": {}}}
             ]):
            result = multimedia.check_workflow_dependencies("image", workflow)
        self.assertEqual(result["models"][0]["status"], "available")

    def test_dependency_check_detects_missing_required_node_inputs(self):
        workflow = {
            "1": {"class_type": "KSampler", "inputs": {"steps": 20}},
            "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "{{PROMPT}}"}}
        }
        schemas = {
            "/object_info/CLIPTextEncode": {"CLIPTextEncode": {"input": {}}},
            "/object_info/KSampler": {"KSampler": {"input": {
                "required": {"steps": ["INT", {}], "seed": ["INT", {}]}
            }}},
        }
        with patch.object(multimedia, "engine_status", return_value={"available": True}), \
             patch.object(multimedia, "_request_json", side_effect=lambda path: schemas[path]):
            result = multimedia.check_workflow_dependencies("image", workflow)
        sampler = next(node for node in result["nodes"] if node["class_type"] == "KSampler")
        self.assertEqual(sampler["compatibility"], "incompatible")
        self.assertEqual(sampler["missing_required_inputs"], ["seed"])
        self.assertEqual(sampler["missing_by_node"], {"1": ["seed"]})
        self.assertEqual(result["summary"]["nodes_incompatible"], 1)

    def test_dependency_check_does_not_claim_unknown_model_is_installed(self):
        workflow = {
            "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "missing.safetensors"}},
            "2": {"class_type": "CustomModelLoader", "inputs": {"custom_model": "mystery.bin"}},
            "3": {"class_type": "CLIPTextEncode", "inputs": {"text": "{{PROMPT}}"}}
        }
        with patch.object(multimedia, "engine_status", return_value={"available": True}), \
             patch.object(multimedia, "_request_json", side_effect=[
                 ["available.safetensors"], {}, {}, {}
             ]):
            result = multimedia.check_workflow_dependencies("image", workflow)
        self.assertEqual(result["models"][0]["status"], "missing_or_unverified")
        self.assertEqual(result["models"][1]["status"], "unknown")
        self.assertEqual(result["nodes"][0]["status"], "unknown")

    def test_dependency_check_reports_engine_unavailable(self):
        with patch.object(multimedia, "engine_status", return_value={"available": False}):
            result = multimedia.check_workflow_dependencies("image", {
                "1": {"class_type": "CLIPTextEncode", "inputs": {"text": "{{PROMPT}}"}}
            })
        self.assertFalse(result["available"])
        self.assertEqual(result["models"], [])

    def test_dependency_check_rejects_unvalidated_inspection(self):
        with self.assertRaises(multimedia.MediaEngineError):
            multimedia.check_workflow_dependencies("image", {
                "1": {"class_type": "CLIPTextEncode", "inputs": {"text": "no placeholder"}}
            })

    def test_setup_plan_is_read_only_and_flags_missing_dependencies(self):
        workflow = {
            "1": {"class_type": "CheckpointLoaderSimple", "inputs": {
                "ckpt_name": "missing.safetensors"
            }},
            "2": {"class_type": "VHS_VideoCombine", "inputs": {"frame_rate": 24}},
            "3": {"class_type": "CLIPTextEncode", "inputs": {"text": "{{PROMPT}}"}}
        }
        dependencies = {
            "available": True,
            "models": [{"value": "missing.safetensors", "status": "missing_or_unverified",
                        "detail": "No aparece en el catálogo."}],
            "nodes": [
                {"class_type": "CheckpointLoaderSimple", "status": "available"},
                {"class_type": "VHS_VideoCombine", "status": "unknown"},
                {"class_type": "CLIPTextEncode", "status": "available"}
            ],
            "summary": {"models_found": 0, "models_unverified": 1,
                        "nodes_found": 2, "nodes_unverified": 1}
        }
        with patch.object(multimedia, "check_workflow_dependencies", return_value=dependencies):
            plan = multimedia.build_media_setup_plan("video", workflow)
        self.assertTrue(plan["read_only"])
        self.assertFalse(plan["installation_performed"])
        self.assertEqual(plan["status"], "setup_required")
        self.assertTrue(any("missing.safetensors" in step["title"] for step in plan["steps"]))
        self.assertTrue(any("VHS_VideoCombine" in step["title"] for step in plan["steps"]))

    def test_setup_plan_marks_ready_only_when_all_visible_dependencies_are_confirmed(self):
        workflow = {
            "1": {"class_type": "CLIPTextEncode", "inputs": {"text": "{{PROMPT}}"}}
        }
        dependencies = {
            "available": True, "models": [],
            "nodes": [{"class_type": "CLIPTextEncode", "status": "available",
                        "compatibility": "compatible"}],
            "summary": {"models_found": 0, "models_unverified": 0,
                        "nodes_found": 1, "nodes_unverified": 0}
        }
        with patch.object(multimedia, "check_workflow_dependencies", return_value=dependencies):
            plan = multimedia.build_media_setup_plan("image", workflow)
        self.assertEqual(plan["status"], "ready_to_test")
        self.assertFalse(plan["installation_performed"])
        self.assertEqual(plan["steps"][-1]["id"], "validation")

    def test_setup_plan_blocks_ready_status_for_missing_required_node_inputs(self):
        workflow = {
            "1": {"class_type": "KSampler", "inputs": {"steps": 20, "text": "{{PROMPT}}"}}
        }
        dependencies = {
            "available": True, "models": [],
            "nodes": [{
                "class_type": "KSampler", "status": "available",
                "compatibility": "incompatible",
                "missing_required_inputs": ["seed"],
                "missing_by_node": {"1": ["seed"]}
            }],
            "summary": {"models_found": 0, "models_unverified": 0,
                        "nodes_found": 1, "nodes_unverified": 0, "nodes_incompatible": 1}
        }
        with patch.object(multimedia, "check_workflow_dependencies", return_value=dependencies):
            plan = multimedia.build_media_setup_plan("image", workflow)
        self.assertEqual(plan["status"], "setup_required")
        self.assertTrue(any("seed" in step["detail"] for step in plan["steps"]))
        self.assertNotEqual(plan["steps"][-1]["id"], "validation")

    def test_setup_plan_requires_review_when_node_schema_is_unknown(self):
        workflow = {"1": {"class_type": "CustomNode", "inputs": {"text": "{{PROMPT}}"}}}
        dependencies = {
            "available": True, "models": [],
            "nodes": [{"class_type": "CustomNode", "status": "available",
                       "compatibility": "unknown"}],
            "summary": {"models_found": 0, "models_unverified": 0,
                        "nodes_found": 1, "nodes_unverified": 0, "nodes_schema_unverified": 1}
        }
        with patch.object(multimedia, "check_workflow_dependencies", return_value=dependencies):
            plan = multimedia.build_media_setup_plan("image", workflow)
        self.assertEqual(plan["status"], "setup_required")
        self.assertTrue(any("esquema verificable" in step["detail"] for step in plan["steps"]))

    def test_setup_plan_reports_comfyui_as_required_when_unavailable(self):
        workflow = {
            "1": {"class_type": "CLIPTextEncode", "inputs": {"text": "{{PROMPT}}"}}
        }
        dependencies = {"available": False, "models": [], "nodes": [],
                        "message": "ComfyUI no disponible"}
        with patch.object(multimedia, "check_workflow_dependencies", return_value=dependencies):
            plan = multimedia.build_media_setup_plan("image", workflow)
        self.assertEqual(plan["status"], "setup_required")
        self.assertEqual(plan["steps"][0]["id"], "comfyui")
        self.assertEqual(plan["steps"][0]["status"], "required")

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

    def test_media_preset_validation_accepts_image_preferences(self):
        result = multimedia.validate_media_preset("image", {
            "aspect_ratio": "16:9", "width": 1024, "height": 1024,
            "steps": 30, "cfg": 7, "sampler": "euler", "seed": -1
        })
        self.assertTrue(result["valid"])
        self.assertEqual(result["settings"]["seed"], -1)

    def test_media_preset_validation_requires_video_frames_in_range(self):
        with self.assertRaises(multimedia.MediaEngineError):
            multimedia.validate_media_preset("video", {"frames": 0})

    def test_media_preset_validation_rejects_unknown_fields_and_bad_types(self):
        with self.assertRaises(multimedia.MediaEngineError):
            multimedia.validate_media_preset("image", {"frames": 24})
        with self.assertRaises(multimedia.MediaEngineError):
            multimedia.validate_media_preset([], {})

    def test_job_status_reports_real_queue_position(self):
        with patch.object(multimedia, "_request", side_effect=[
            {},
            {"queue_running": [], "queue_pending": [
                [1, "other-job", {}, [], {}],
                [2, "job-123", {}, [], {}]
            ]}
        ]):
            result = multimedia.job_status("job-123")
        self.assertEqual(result["status"], "queued")
        self.assertEqual(result["queue_position"], 2)
        self.assertEqual(result["queue_total"], 2)

    def test_job_status_does_not_claim_running_when_queue_is_unavailable(self):
        with patch.object(multimedia, "_request", side_effect=[
            multimedia.MediaEngineError("offline"),
            multimedia.MediaEngineError("offline")
        ]):
            result = multimedia.job_status("job-123")
        self.assertEqual(result["status"], "unknown")
        self.assertFalse(result["engine_reachable"])

    def test_job_status_reports_running_queue_state(self):
        with patch.object(multimedia, "_request", side_effect=[
            {},
            {"queue_running": [[1, "job-123", {}, [], {}]], "queue_pending": []}
        ]):
            result = multimedia.job_status("job-123")
        self.assertEqual(result["status"], "running")
        self.assertEqual(result["queue_position"], 0)

    def test_explicit_preset_mapping_changes_only_selected_input(self):
        workflow = {
            "1": {"class_type": "KSampler", "inputs": {"steps": 20, "cfg": 5.0, "seed": 12}},
            "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "{{PROMPT}}"}}
        }
        settings = {"steps": 40, "cfg": 8.0, "seed": 99}
        mapping = {"steps": {"node_id": "1", "input": "steps"},
                   "seed": {"node_id": "1", "input": "seed"}}
        updated = multimedia.apply_media_preset(workflow, settings, mapping)
        self.assertEqual(updated["1"]["inputs"]["steps"], 40)
        self.assertEqual(updated["1"]["inputs"]["seed"], 99)
        self.assertEqual(updated["1"]["inputs"]["cfg"], 5.0)
        self.assertEqual(workflow["1"]["inputs"]["steps"], 20)

    def test_random_seed_is_resolved_to_valid_comfyui_integer(self):
        workflow = {
            "1": {"class_type": "KSampler", "inputs": {"seed": 0}},
            "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "{{PROMPT}}"}}
        }
        with patch.object(multimedia.secrets, "randbelow", return_value=123456789) as random_seed:
            updated = multimedia.apply_media_preset(
                workflow, {"seed": -1}, {"seed": {"node_id": "1", "input": "seed"}}
            )
        random_seed.assert_called_once_with(2**64)
        self.assertEqual(updated["1"]["inputs"]["seed"], 123456789)
        self.assertEqual(workflow["1"]["inputs"]["seed"], 0)

    def test_preset_mapping_rejects_missing_node_or_input(self):
        workflow = {"1": {"inputs": {"text": "{{PROMPT}}"}}}
        with self.assertRaises(multimedia.MediaEngineError):
            multimedia.apply_media_preset(workflow, {"steps": 30}, {
                "steps": {"node_id": "missing", "input": "steps"}
            })
        with self.assertRaises(multimedia.MediaEngineError):
            multimedia.apply_media_preset(workflow, {"steps": 30}, {
                "steps": {"node_id": "1", "input": "missing"}
            })

    def test_preset_mapping_rejects_type_mismatch_and_duplicate_target(self):
        workflow = {"1": {"inputs": {"steps": 20, "cfg": 5.0, "text": "{{PROMPT}}"}}}
        with self.assertRaises(multimedia.MediaEngineError):
            multimedia.apply_media_preset(workflow, {"sampler": "euler"}, {
                "sampler": {"node_id": "1", "input": "steps"}
            })
        with self.assertRaises(multimedia.MediaEngineError):
            multimedia.apply_media_preset(workflow, {"steps": 30, "cfg": 8.0}, {
                "steps": {"node_id": "1", "input": "steps"},
                "cfg": {"node_id": "1", "input": "steps"}
            })

    def test_media_preset_validation_accepts_node_mapping(self):
        result = multimedia.validate_media_preset("image", {
            "width": 1024, "node_mapping": {
                "width": {"node_id": "5", "input": "width"}
            }
        })
        self.assertEqual(result["settings"]["node_mapping"]["width"]["node_id"], "5")

    def test_submission_applies_explicit_mapping_before_queueing(self):
        workflow = {
            "1": {"class_type": "KSampler", "inputs": {"steps": 20, "text": "{{PROMPT}}"}}
        }
        settings = {"steps": 42, "node_mapping": {"steps": {"node_id": "1", "input": "steps"}}}
        with patch.object(multimedia, "_request", return_value={"prompt_id": "mapped-job"}) as request:
            multimedia.submit_workflow("image", "A test scene", workflow, settings)
        queued = request.call_args.args[1]["prompt"]
        self.assertEqual(queued["1"]["inputs"]["steps"], 42)
        self.assertEqual(queued["1"]["inputs"]["text"], "A test scene")
        self.assertEqual(workflow["1"]["inputs"]["steps"], 20)

    def test_engine_diagnostics_reports_system_devices_and_model_catalogs(self):
        responses = {
            "/system_stats": {
                "system": {"comfyui_version": "0.3.0", "python_version": "3.13"},
                "devices": [{"name": "AMD Radeon RX 7900 XTX", "type": "cuda",
                             "vram_total": 24 * 1024**3, "vram_free": 20 * 1024**3}],
            },
            "/models/checkpoints": ["sdxl_base.safetensors"],
            "/models/loras": [],
            "/models/vae": ["vae.safetensors"],
            "/models/diffusion_models": ["video_model.safetensors"],
            "/models/controlnet": [],
            "/models/embeddings": [],
            "/models/upscale_models": [],
        }
        with patch.object(multimedia, "_request_json", side_effect=lambda path: responses[path]):
            report = multimedia.engine_diagnostics()
        self.assertTrue(report["available"])
        self.assertEqual(report["devices"][0]["name"], "AMD Radeon RX 7900 XTX")
        self.assertEqual(report["devices"][0]["vram_total_bytes"], 24 * 1024**3)
        self.assertEqual(report["models"][0]["count"], 1)
        self.assertEqual(report["models"][0]["examples"], ["sdxl_base.safetensors"])
        self.assertEqual(report["models"][1]["count"], 0)
        self.assertTrue(report["local_only"])
        self.assertTrue(any("solo lectura" in item for item in report["limitations"]))

    def test_engine_diagnostics_reports_comfyui_unavailable_without_model_queries(self):
        with patch.object(multimedia, "_request_json", side_effect=multimedia.MediaEngineError("offline")) as request:
            report = multimedia.engine_diagnostics()
        self.assertFalse(report["available"])
        self.assertEqual(report["models"], [])
        self.assertEqual(request.call_count, 1)

    def test_job_id_rejects_path_traversal(self):
        with self.assertRaises(multimedia.MediaEngineError):
            multimedia.job_status("../secrets")


if __name__ == "__main__":
    unittest.main()
