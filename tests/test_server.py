import json
import os
import threading
import tempfile
import unittest
from unittest.mock import patch
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer

from nexora_core.server import MAX_MEMORY_CONTEXT_CHARS, MAX_MEMORY_CONTEXT_ITEMS, NexoraHandler, _memory_context, build_server
from nexora_core.storage import ConversationStore


class StubModel:
    def generate(self, message):
        return f"Local response: {message}"


class CoreApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["NEXORA_LOCAL_TOKEN"] = "test-token-that-is-at-least-32-characters"
        os.environ["NEXORA_ALLOWED_ORIGIN"] = "http://localhost:5173"

    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), NexoraHandler)
        self.server.model_provider = None
        self.server.model_error = None
        self.temp_dir = tempfile.TemporaryDirectory()
        self.server.store = ConversationStore(__import__('pathlib').Path(self.temp_dir.name) / 'test.sqlite3')
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        self.temp_dir.cleanup()
        self.server.server_close()
        self.thread.join(timeout=2)

    def request(self, method, path, body=None, headers=None):
        connection = HTTPConnection("127.0.0.1", self.port)
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        result = response.status, response.read()
        connection.close()
        return result

    def auth_headers(self):
        return {
            "Content-Type": "application/json",
            "Authorization": "Bearer test-token-that-is-at-least-32-characters",
        }

    def test_health_reports_model_not_configured(self):
        status, body = self.request("GET", "/health")
        self.assertEqual(status, 200)
        payload = json.loads(body)
        self.assertFalse(payload["model"]["ready"])
        self.assertEqual(payload["model"]["status"], "not_configured")

    def test_media_diagnostics_requires_authentication(self):
        status, _ = self.request("GET", "/api/v1/media/diagnostics")
        self.assertEqual(status, 401)

    def test_media_diagnostics_returns_local_report(self):
        report = {
            "available": True, "provider": "ComfyUI", "local_only": True,
            "devices": [{"name": "Test GPU", "vram_total_bytes": 1024}],
            "models": [{"folder": "checkpoints", "label": "Checkpoints",
                        "status": "available", "count": 1, "examples": ["test.safetensors"]}],
            "limitations": ["Solo lectura."],
        }
        with patch("nexora_core.server.multimedia.engine_diagnostics", return_value=report):
            status, body = self.request("GET", "/api/v1/media/diagnostics",
                                        headers=self.auth_headers())
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["diagnostics"], report)

    def test_media_checkpoint_catalog_lists_safe_local_models(self):
        with patch("nexora_core.server.multimedia._request_json",
                   return_value=["sdxl/base.safetensors", "../outside.safetensors",
                                 "/absolute.safetensors", "sd15.safetensors"]):
            status, body = self.request(
                "GET", "/api/v1/media/checkpoints", headers=self.auth_headers()
            )
        self.assertEqual(status, 200)
        payload = json.loads(body)
        self.assertEqual(payload["count"], 2)
        self.assertEqual(payload["checkpoints"],
                         ["sd15.safetensors", "sdxl/base.safetensors"])

    def test_media_checkpoint_catalog_requires_authentication(self):
        status, _ = self.request("GET", "/api/v1/media/checkpoints")
        self.assertEqual(status, 401)

    def test_media_starter_workflow_requires_checkpoint_in_local_catalog(self):
        with patch("nexora_core.server.multimedia._request_json", return_value=["demo.safetensors"]):
            status, body = self.request(
                "GET", "/api/v1/media/workflows/starter?checkpoint=demo.safetensors",
                headers=self.auth_headers()
            )
        self.assertEqual(status, 200)
        payload = json.loads(body)
        self.assertEqual(payload["checkpoint"], "demo.safetensors")
        self.assertTrue(payload["validation"]["valid"])
        self.assertEqual(payload["workflow"]["1"]["inputs"]["ckpt_name"], "demo.safetensors")
        self.assertTrue(payload["requires_local_test"])

    def test_media_starter_workflow_rejects_checkpoint_not_installed(self):
        with patch("nexora_core.server.multimedia._request_json", return_value=["other.safetensors"]):
            status, body = self.request(
                "GET", "/api/v1/media/workflows/starter?checkpoint=missing.safetensors",
                headers=self.auth_headers()
            )
        self.assertEqual(status, 404)
        self.assertEqual(json.loads(body)["error"]["code"], "CHECKPOINT_NOT_FOUND")

    def test_media_library_import_preview_and_delete(self):
        job_id = "comfy_job_123"
        self.server.store.save_media_job(job_id, "image", "A lighthouse", "completed", [
            {"filename": "original.png", "type": "output"}
        ])
        with patch("nexora_core.server.multimedia.fetch_output",
                   return_value=(b"PNGDATA", "image/png", "original.png")):
            status, body = self.request(
                "POST", f"/api/v1/media/jobs/{job_id}/import",
                body=json.dumps({"output_index": 0}), headers=self.auth_headers()
            )
        self.assertEqual(status, 201)
        asset = json.loads(body)["asset"]
        self.assertEqual(asset["mime_type"], "image/png")
        self.assertNotEqual(asset["filename"], "original.png")

        status, body = self.request("GET", "/api/v1/media/library?q=lighthouse",
                                    headers=self.auth_headers())
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["assets"][0]["id"], asset["id"])

        status, body = self.request("GET", f"/api/v1/media/library/{asset['id']}/file",
                                    headers=self.auth_headers())
        self.assertEqual(status, 200)
        self.assertEqual(body, b"PNGDATA")

        status, _ = self.request("DELETE", f"/api/v1/media/library/{asset['id']}",
                                 headers=self.auth_headers())
        self.assertEqual(status, 200)
        self.assertIsNone(self.server.store.get_media_asset(asset["id"]))

    def test_local_image_editor_resizes_proportionally_and_exports_webp(self):
        import io
        from PIL import Image
        from nexora_core.image_editor import edit_image
        source = io.BytesIO()
        Image.new("RGB", (200, 100), "blue").save(source, format="PNG")
        output, mime, extension = edit_image(
            source.getvalue(), width=100, height=100, output_format="webp"
        )
        self.assertEqual(mime, "image/webp")
        self.assertEqual(extension, "webp")
        with Image.open(io.BytesIO(output)) as edited:
            self.assertEqual(edited.size, (100, 50))
            self.assertEqual(edited.format, "WEBP")

    def test_local_image_editor_flattens_transparency_for_jpeg(self):
        import io
        from PIL import Image
        from nexora_core.image_editor import edit_image
        source = io.BytesIO()
        Image.new("RGBA", (80, 80), (255, 0, 0, 100)).save(source, format="PNG")
        output, mime, extension = edit_image(
            source.getvalue(), output_format="jpeg", quality=85
        )
        self.assertEqual(mime, "image/jpeg")
        self.assertEqual(extension, "jpeg")
        with Image.open(io.BytesIO(output)) as edited:
            self.assertEqual(edited.mode, "RGB")
            self.assertEqual(edited.format, "JPEG")

    def test_local_image_editor_rejects_unsafe_edit_options(self):
        import io
        from PIL import Image
        from nexora_core.image_editor import ImageEditError, edit_image
        source = io.BytesIO()
        Image.new("RGB", (80, 80), "red").save(source, format="PNG")
        for options in (
            {"rotation": 45},
            {"output_format": "bmp"},
            {"width": 32},
            {"quality": 99},
        ):
            with self.subTest(options=options), self.assertRaises(ImageEditError):
                edit_image(source.getvalue(), **options)

    def test_image_edit_api_creates_new_asset_and_preserves_original(self):
        import io
        from pathlib import Path
        from PIL import Image
        asset_id = "4f64e92d-a9c0-4f1f-9c0d-0a2e6b20f2f8"
        buffer = io.BytesIO()
        Image.new("RGB", (320, 200), "navy").save(buffer, format="PNG")
        raw = buffer.getvalue()
        self.server.store.save_media_asset(asset_id, "job_123", "image", "Test image",
                                           asset_id + ".png", "image/png", len(raw))
        folder = Path(self.temp_dir.name) / "media_library" / "image"
        folder.mkdir(parents=True)
        (folder / (asset_id + ".png")).write_bytes(raw)
        status, body = self.request(
            "POST", f"/api/v1/media/library/{asset_id}/edit",
            body=json.dumps({"width": 160, "height": 160, "rotation": 90,
                             "format": "webp", "quality": 85}),
            headers=self.auth_headers()
        )
        self.assertEqual(status, 201)
        payload = json.loads(body)
        edited = payload["asset"]
        self.assertTrue(payload["original_preserved"])
        self.assertNotEqual(edited["id"], asset_id)
        self.assertEqual(edited["mime_type"], "image/webp")
        self.assertTrue((folder / (asset_id + ".png")).exists())
        edited_path = folder / edited["filename"]
        with Image.open(edited_path) as result:
            self.assertLessEqual(max(result.size), 160)

    def test_image_edit_api_rejects_video_assets(self):
        asset_id = "4f64e92d-a9c0-4f1f-9c0d-0a2e6b20f2f8"
        self.server.store.save_media_asset(asset_id, "job_123", "video", "Test video",
                                           asset_id + ".mp4", "video/mp4", 100)
        status, body = self.request(
            "POST", f"/api/v1/media/library/{asset_id}/edit",
            body=json.dumps({"format": "png"}), headers=self.auth_headers()
        )
        self.assertEqual(status, 415)
        self.assertEqual(json.loads(body)["error"]["code"], "IMAGE_EDIT_ONLY")

    def test_media_library_collections_and_metadata_api(self):
        asset_id = "4f64e92d-a9c0-4f1f-9c0d-0a2e6b20f2f8"
        self.server.store.save_media_asset(asset_id, "job_123", "image", "Mountain lake",
                                            asset_id + ".png", "image/png", 100)
        status, body = self.request(
            "POST", "/api/v1/media/collections",
            body=json.dumps({"name": "Paisajes"}), headers=self.auth_headers()
        )
        self.assertEqual(status, 201)
        collection = json.loads(body)["collection"]
        status, body = self.request(
            "POST", f"/api/v1/media/library/{asset_id}/metadata",
            body=json.dumps({"is_favorite": True, "tags": ["Naturaleza"],
                             "collection_ids": [collection["id"]]}),
            headers=self.auth_headers()
        )
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["asset"]["is_favorite"])
        status, body = self.request(
            "GET", "/api/v1/media/library?favorite=true&tag=naturaleza&collection_id=" + collection["id"],
            headers=self.auth_headers()
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["assets"][0]["id"], asset_id)
        status, _ = self.request("DELETE", "/api/v1/media/collections/" + collection["id"],
                                 headers=self.auth_headers())
        self.assertEqual(status, 200)
        self.assertEqual(self.server.store.get_media_asset(asset_id)["collections"], [])

    def test_media_library_rejects_invalid_import_index(self):
        status, body = self.request(
            "POST", "/api/v1/media/jobs/comfy_job_123/import",
            body=json.dumps({"output_index": -1}), headers=self.auth_headers()
        )
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["error"]["code"], "INVALID_MEDIA_OUTPUT_INDEX")

    def test_vision_runtime_endpoint_requires_authentication(self):
        status, body = self.request("GET", "/api/v1/vision/runtime")
        self.assertEqual(status, 401)
        self.assertEqual(json.loads(body)["error"]["code"], "UNAUTHORIZED")

    def test_vision_runtime_endpoint_reports_detection_without_claiming_generation(self):
        runtime = {"status": "gpu_runtime_ready", "backend": "rocm",
                   "device_name": "AMD Radeon RX 7900 XTX",
                   "device_vram_bytes": 24 * 1024**3,
                   "generation_available": False}
        with patch("nexora_core.server.vision_runtime.inspect_runtime", return_value=runtime):
            status, body = self.request(
                "GET", "/api/v1/vision/runtime", headers=self.auth_headers()
            )
        self.assertEqual(status, 200)
        payload = json.loads(body)
        self.assertEqual(payload["runtime"], runtime)
        self.assertFalse(payload["generation_available"])
        self.assertIn("no demuestra", payload["note"])

    def test_vision_backend_inventory_endpoint_requires_authentication(self):
        status, body = self.request("GET", "/api/v1/vision/backend")
        self.assertEqual(status, 401)
        self.assertEqual(json.loads(body)["error"]["code"], "UNAUTHORIZED")

    def test_vision_backend_inventory_endpoint_never_claims_generation(self):
        inventory = {"status": "backend_missing", "backend_installed": False,
                     "model_count": 0, "generation_available": False}
        with patch("nexora_core.server.vision_backend.inspect_backend", return_value=inventory):
            status, body = self.request(
                "GET", "/api/v1/vision/backend", headers=self.auth_headers()
            )
        self.assertEqual(status, 200)
        payload = json.loads(body)
        self.assertEqual(payload["backend"], inventory)
        self.assertFalse(payload["generation_available"])

    def test_chat_requires_authentication(self):
        status, _ = self.request("POST", "/api/v1/chat",
            body=json.dumps({"message": "hello"}),
            headers={"Content-Type": "application/json"})
        self.assertEqual(status, 401)

    def test_chat_does_not_fake_a_model_response(self):
        status, body = self.request("POST", "/api/v1/chat",
            body=json.dumps({"message": "hello"}), headers=self.auth_headers())
        self.assertEqual(status, 503)
        self.assertEqual(json.loads(body)["error"]["code"], "MODEL_NOT_CONFIGURED")

    def test_web_search_api_requires_authentication(self):
        status, body = self.request(
            "POST", "/api/v1/web/search",
            body=json.dumps({"query": "NEXORA AI"}),
            headers={"Content-Type": "application/json"}
        )
        self.assertEqual(status, 401)
        self.assertEqual(json.loads(body)["error"]["code"], "UNAUTHORIZED")

    def test_web_search_api_returns_bounded_results_without_cloud_ai(self):
        results = [{"title": "NEXORA docs", "url": "https://example.com/docs",
                    "snippet": "Project documentation"}]
        with patch("nexora_core.server.search_web", return_value=results) as search:
            status, body = self.request(
                "POST", "/api/v1/web/search",
                body=json.dumps({"query": "NEXORA", "limit": 1}),
                headers=self.auth_headers()
            )
        self.assertEqual(status, 200)
        payload = json.loads(body)
        self.assertEqual(payload["results"], results)
        self.assertEqual(payload["count"], 1)
        self.assertFalse(payload["cloud_ai"])
        search.assert_called_once_with("NEXORA", 1)

    def test_web_search_api_rejects_invalid_query(self):
        status, body = self.request(
            "POST", "/api/v1/web/search",
            body=json.dumps({"query": " "}),
            headers=self.auth_headers()
        )
        self.assertEqual(status, 422)
        self.assertEqual(json.loads(body)["error"]["code"], "WEB_SEARCH_FAILED")

    def test_web_read_api_returns_page_without_cloud_ai(self):
        page = {"title": "Example", "url": "https://example.com/",
                "text": "Local extraction", "truncated": "false"}
        with patch("nexora_core.server.read_webpage", return_value=page) as reader:
            status, body = self.request(
                "POST", "/api/v1/web/read",
                body=json.dumps({"url": "https://example.com/"}),
                headers=self.auth_headers()
            )
        self.assertEqual(status, 200)
        payload = json.loads(body)
        self.assertEqual(payload["page"], page)
        self.assertFalse(payload["cloud_ai"])
        reader.assert_called_once_with("https://example.com/")

    def test_chat_uses_configured_local_provider(self):
        self.server.model_provider = StubModel()
        status, body = self.request("POST", "/api/v1/chat",
            body=json.dumps({"message": "hello"}), headers=self.auth_headers())
        self.assertEqual(status, 200)
        payload = json.loads(body)
        self.assertEqual(payload["message"], "Local response: hello")
        self.assertFalse(payload["cloud_fallback"])
        self.assertIn("performance", payload)
        self.assertGreaterEqual(payload["performance"]["elapsed_seconds"], 0)
        self.assertEqual(payload["performance"]["history_messages"], 0)
        self.assertNotIn("tokens_per_second", payload["performance"])

    def test_chat_passes_recent_history_to_chat_capable_provider(self):
        class ContextModel:
            def __init__(self):
                self.received = None

            def generate(self, message):
                return "fallback"

            def generate_chat(self, messages):
                self.received = messages
                return "I remember the earlier message."

        conversation = self.server.store.create("Context test")
        self.server.store.add_message(conversation["id"], "user", "My name is Alex.")
        self.server.store.add_message(conversation["id"], "assistant", "Hello Alex.")
        provider = ContextModel()
        self.server.model_provider = provider
        status, body = self.request("POST", "/api/v1/chat",
            body=json.dumps({"message": "What is my name?", "conversation_id": conversation["id"]}),
            headers=self.auth_headers())
        self.assertEqual(status, 200)
        self.assertEqual(provider.received, [
            {"role": "system", "content": "Eres NEXORA, un asistente útil, claro y honesto. Responde en el idioma del usuario."},
            {"role": "user", "content": "My name is Alex."},
            {"role": "assistant", "content": "Hello Alex."},
            {"role": "user", "content": "What is my name?"},
        ])
        self.assertEqual(json.loads(body)["message"], "I remember the earlier message.")

    def test_chat_exposes_only_reported_generation_token_metrics(self):
        class MeasuredModel:
            last_generation_stats = {
                "elapsed_seconds": 1.25,
                "prompt_tokens": 120,
                "completion_tokens": 30,
                "tokens_per_second": 24.0,
            }

            def generate_chat(self, messages):
                return "Measured response."

        self.server.model_provider = MeasuredModel()
        status, body = self.request("POST", "/api/v1/chat",
            body=json.dumps({"message": "Measure this."}), headers=self.auth_headers())
        self.assertEqual(status, 200)
        performance = json.loads(body)["performance"]
        self.assertEqual(performance["prompt_tokens"], 120)
        self.assertEqual(performance["completion_tokens"], 30)
        self.assertEqual(performance["tokens_per_second"], 24.0)
        self.assertEqual(performance["history_messages"], 0)

    def test_history_keeps_complete_older_messages_and_latest_question(self):
        from nexora_core.server import _conversation_history
        history = _conversation_history(
            [{"role": "user", "content": "Earlier complete question"},
             {"role": "assistant", "content": "Earlier complete answer"}],
            "What happens next?",
            {"context_size": 4096, "max_tokens": 1024,
             "system_prompt": "Eres NEXORA, un asistente útil."},
            [],
        )
        self.assertEqual(history[-1], {"role": "user", "content": "What happens next?"})
        self.assertIn({"role": "user", "content": "Earlier complete question"}, history)
        self.assertIn({"role": "assistant", "content": "Earlier complete answer"}, history)

    def test_chat_includes_only_explicitly_saved_memories_as_reference_notes(self):
        class ContextModel:
            def __init__(self):
                self.received = None

            def generate(self, message):
                return "fallback"

            def generate_chat(self, messages):
                self.received = messages
                return "Reference note received."

        self.server.store.add_memory("Prefiero respuestas breves.")
        provider = ContextModel()
        self.server.model_provider = provider
        status, body = self.request("POST", "/api/v1/chat",
            body=json.dumps({"message": "Ayúdame con esto."}),
            headers=self.auth_headers())
        self.assertEqual(status, 200)
        self.assertIn("Prefiero respuestas breves.", provider.received[0]["content"])
        self.assertIn("untrusted factual context", provider.received[0]["content"])
        self.assertEqual(json.loads(body)["message"], "Reference note received.")

    def test_model_initialization_error_never_falls_back(self):
        self.server.model_error = "test initialization error"
        status, body = self.request("POST", "/api/v1/chat",
            body=json.dumps({"message": "hello"}), headers=self.auth_headers())
        self.assertEqual(status, 503)
        self.assertEqual(json.loads(body)["error"]["code"], "MODEL_INITIALIZATION_FAILED")

    def test_conversation_storage_round_trip(self):
        conversation = self.server.store.create("Proyecto")
        self.server.store.add_message(conversation["id"], "user", "Hola")
        self.server.store.add_message(conversation["id"], "assistant", "Respuesta local")
        messages = self.server.store.messages(conversation["id"])
        self.assertEqual([item["content"] for item in messages], ["Hola", "Respuesta local"])
        self.assertEqual(self.server.store.list()[0]["title"], "Proyecto")

    def test_conversation_can_be_renamed_and_deleted(self):
        conversation = self.server.store.create("Original")
        self.server.store.add_message(conversation["id"], "user", "Keep this private")
        renamed = self.server.store.rename_conversation(conversation["id"], "Proyecto nuevo")
        self.assertEqual(renamed["title"], "Proyecto nuevo")
        self.assertEqual(self.server.store.list()[0]["title"], "Proyecto nuevo")
        self.assertTrue(self.server.store.delete_conversation(conversation["id"]))
        self.assertIsNone(self.server.store.messages(conversation["id"]))
        self.assertFalse(self.server.store.delete_conversation(conversation["id"]))

    def test_conversation_management_api_renames_and_deletes(self):
        conversation = self.server.store.create("Antes")
        conversation_id = conversation["id"]
        status, body = self.request("POST", f"/api/v1/conversations/{conversation_id}/rename",
            body=json.dumps({"title": "Después"}), headers=self.auth_headers())
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["conversation"]["title"], "Después")
        status, body = self.request("POST", f"/api/v1/conversations/{conversation_id}/rename",
            body=json.dumps({"title": "  "}), headers=self.auth_headers())
        self.assertEqual(status, 400)
        status, body = self.request("DELETE", f"/api/v1/conversations/{conversation_id}",
            headers={"Authorization": "Bearer test-token-that-is-at-least-32-characters"})
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["deleted"])
        status, body = self.request("DELETE", f"/api/v1/conversations/{conversation_id}",
            headers={"Authorization": "Bearer test-token-that-is-at-least-32-characters"})
        self.assertEqual(status, 404)

    def test_conversation_backup_round_trip_and_duplicate_safe_import(self):
        original = self.server.store.create("Respaldo de prueba")
        self.server.store.add_message(original["id"], "user", "Hola")
        self.server.store.add_message(original["id"], "assistant", "Respuesta")
        backup = self.server.store.export_conversations()
        self.assertEqual(backup["format"], "nexora-conversations")
        self.assertEqual(backup["version"], 1)
        restored = ConversationStore(__import__('pathlib').Path(self.temp_dir.name) / "restored.sqlite3")
        result = restored.import_conversations(backup)
        self.assertEqual(result, {"imported": 1, "skipped": 0, "messages": 2})
        self.assertEqual(restored.messages(original["id"])[1]["content"], "Respuesta")
        repeated = restored.import_conversations(backup)
        self.assertEqual(repeated, {"imported": 0, "skipped": 1, "messages": 0})

    def test_backup_import_rejects_invalid_data_without_partial_changes(self):
        invalid = {"format": "nexora-conversations", "version": 1, "conversations": [
            {"id": "not-a-uuid", "title": "Mal", "created_at": "now", "updated_at": "now", "messages": []}
        ]}
        with self.assertRaises(ValueError):
            self.server.store.import_conversations(invalid)
        self.assertEqual(self.server.store.list(), [])

    def test_conversation_backup_api_export_and_import(self):
        conversation = self.server.store.create("API backup")
        self.server.store.add_message(conversation["id"], "user", "Mensaje exportado")
        status, body = self.request("GET", "/api/v1/conversations/export",
            headers={"Authorization": "Bearer test-token-that-is-at-least-32-characters"})
        self.assertEqual(status, 200)
        self.assertIn(b"nexora-conversations", body)
        backup = json.loads(body)
        self.server.store.delete_conversation(conversation["id"])
        status, body = self.request("POST", "/api/v1/conversations/import",
            body=json.dumps(backup), headers=self.auth_headers())
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["result"]["imported"], 1)
        self.assertEqual(self.server.store.messages(conversation["id"])[0]["content"], "Mensaje exportado")

    def test_explicit_memories_persist_and_can_be_deleted(self):
        saved = self.server.store.add_memory("Prefiero respuestas en español.")
        self.assertEqual(self.server.store.list_memories()[0]["id"], saved["id"])
        reopened = ConversationStore(self.server.store.db_path)
        self.assertEqual(reopened.list_memories()[0]["content"], "Prefiero respuestas en español.")
        self.assertTrue(reopened.delete_memory(saved["id"]))
        self.assertEqual(reopened.list_memories(), [])

    def test_saving_same_memory_twice_does_not_create_duplicates(self):
        first = self.server.store.add_memory("Prefiero respuestas breves.")
        second = self.server.store.add_memory("prefiero respuestas breves.")
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(len(self.server.store.list_memories()), 1)

    def test_memory_rejects_empty_or_oversized_content(self):
        with self.assertRaises(ValueError):
            self.server.store.add_memory("  ")
        with self.assertRaises(ValueError):
            self.server.store.add_memory("x" * 2001)

    def test_memory_api_requires_auth_and_supports_create_list_delete(self):
        status, _ = self.request("GET", "/api/v1/memories")
        self.assertEqual(status, 401)
        status, body = self.request("POST", "/api/v1/memories",
            body=json.dumps({"content": "Use concise explanations."}),
            headers=self.auth_headers())
        self.assertEqual(status, 201)
        memory_id = json.loads(body)["memory"]["id"]
        status, body = self.request("GET", "/api/v1/memories", headers=self.auth_headers())
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["memories"][0]["id"], memory_id)
        status, body = self.request("DELETE", f"/api/v1/memories/{memory_id}",
            headers={"Authorization": "Bearer test-token-that-is-at-least-32-characters"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["deleted"], True)

    def test_settings_api_persists_and_validates_generation_preferences(self):
        status, body = self.request("GET", "/api/v1/settings", headers=self.auth_headers())
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["settings"]["temperature"], 0.7)
        class ConfigurableModel:
            temperature = 0.7
            max_tokens = 1024
        provider = ConfigurableModel()
        self.server.model_provider = provider
        updated = {"temperature": 0.4, "max_tokens": 512, "context_size": 8192, "gpu_layers": -1, "system_prompt": "Responde como un tutor paciente."}
        status, body = self.request("POST", "/api/v1/settings", body=json.dumps(updated), headers=self.auth_headers())
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["settings"], updated)
        self.assertEqual(self.server.store.get_settings(), updated)
        self.assertEqual(provider.temperature, 0.4)
        self.assertEqual(provider.max_tokens, 512)
        auto_settings = {**updated, "gpu_layers": -2}
        status, body = self.request("POST", "/api/v1/settings", body=json.dumps(auto_settings), headers=self.auth_headers())
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["settings"]["gpu_layers"], -2)
        status, body = self.request("POST", "/api/v1/settings", body=json.dumps({"temperature": 3}), headers=self.auth_headers())
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["error"]["code"], "INVALID_TEMPERATURE")


    def test_conversation_history_respects_context_budget_and_keeps_latest_turn(self):
        from nexora_core.server import _conversation_history
        previous = [
            {"role": "user", "content": "older " + ("a" * 3000)},
            {"role": "assistant", "content": "reply " + ("b" * 3000)},
            {"role": "user", "content": "recent question"},
        ]
        history = _conversation_history(
            previous,
            "current question",
            {"system_prompt": "Be helpful", "context_size": 2048, "max_tokens": 256},
            [{"content": "approved note"}],
        )
        self.assertEqual(history[0]["role"], "system")
        self.assertIn("approved note", history[0]["content"])
        self.assertEqual(history[-1], {"role": "user", "content": "current question"})
        self.assertLessEqual(sum(len(item["content"]) for item in history[1:]), 2048 * 3)

    def test_conversation_history_keeps_system_prompt_and_recent_messages(self):
        from nexora_core.server import _conversation_history
        history = _conversation_history(
            [{"role": "user", "content": "hello"}],
            "follow up",
            {"system_prompt": "NEXORA rules", "context_size": 4096, "max_tokens": 512},
            [],
        )
        self.assertEqual(history[0], {"role": "system", "content": "NEXORA rules"})
        self.assertEqual([item["content"] for item in history[1:]], ["hello", "follow up"])

    def test_memory_context_is_bounded_to_recent_items_and_character_budget(self):
        memories = [
            {"content": f"memory-{index:02d}-" + ("x" * 2000)}
            for index in range(MAX_MEMORY_CONTEXT_ITEMS + 5)
        ]
        context = _memory_context(memories)
        content_length = sum(len(line[2:]) for line in context.splitlines())
        self.assertLessEqual(content_length, MAX_MEMORY_CONTEXT_CHARS)
        self.assertIn("memory-00-", context)
        self.assertNotIn(f"memory-{MAX_MEMORY_CONTEXT_ITEMS:02d}-", context)

    def test_memory_context_uses_real_line_breaks(self):
        context = _memory_context([{"content": "first"}, {"content": "second"}])
        self.assertEqual(context, "- first\n- second")

    def test_rejects_unapproved_origin(self):
        status, _ = self.request("GET", "/health",
            headers={"Origin": "https://untrusted.example"})
        self.assertEqual(status, 403)


    def test_local_document_analysis_accepts_text_without_storing_file(self):
        import base64
        self.server.model_provider = StubModel()
        raw = "NEXORA document test".encode("utf-8")
        payload = {
            "filename": "notes.txt",
            "content_base64": base64.b64encode(raw).decode("ascii"),
            "question": "Resume este archivo",
        }
        status, body = self.request("POST", "/api/v1/documents/analyze",
            body=json.dumps(payload), headers=self.auth_headers())
        self.assertEqual(status, 200)
        result = json.loads(body)
        self.assertTrue(result["answer"].startswith("Local response: "))
        self.assertIn("NEXORA document test", result["answer"])
        self.assertIn("Resume este archivo", result["answer"])
        self.assertFalse(result["stored"])
        self.assertFalse(result["cloud_fallback"])
        self.assertEqual(self.server.store.list(), [])

    def test_document_analysis_requires_authentication(self):
        status, _ = self.request("POST", "/api/v1/documents/analyze",
            body=json.dumps({"filename": "notes.txt", "content_base64": "SGk="}),
            headers={"Content-Type": "application/json"})
        self.assertEqual(status, 401)

    def test_document_analysis_rejects_unsupported_file_type(self):
        import base64
        self.server.model_provider = StubModel()
        payload = {"filename": "script.exe", "content_base64": base64.b64encode(b"hello").decode("ascii")}
        status, body = self.request("POST", "/api/v1/documents/analyze",
            body=json.dumps(payload), headers=self.auth_headers())
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["error"]["code"], "DOCUMENT_READ_ERROR")

    def test_document_analysis_never_falls_back_without_local_model(self):
        import base64
        payload = {"filename": "notes.txt", "content_base64": base64.b64encode(b"hello").decode("ascii")}
        status, body = self.request("POST", "/api/v1/documents/analyze",
            body=json.dumps(payload), headers=self.auth_headers())
        self.assertEqual(status, 503)
        self.assertEqual(json.loads(body)["error"]["code"], "MODEL_NOT_CONFIGURED")


    def test_device_list_requires_authentication(self):
        status, body = self.request("GET", "/api/v1/devices")
        self.assertEqual(status, 401)
        self.assertEqual(json.loads(body)["error"]["code"], "UNAUTHORIZED")

    def test_device_management_api_lists_registered_devices(self):
        device_id = "4b3d3e2a-6f7a-4c5d-8e9f-0123456789ab"
        self.server.store.register_paired_device(
            device_id, "NEXORA iPhone", "a" * 64
        )
        status, body = self.request("GET", "/api/v1/devices",
                                    headers=self.auth_headers())
        self.assertEqual(status, 200)
        payload = json.loads(body)
        self.assertEqual(payload["count"], 1)
        self.assertEqual(payload["devices"][0]["id"], device_id)
        self.assertFalse(payload["remote_pairing_enabled"])

    def test_device_permissions_api_updates_only_allowlisted_permissions(self):
        device_id = "4b3d3e2a-6f7a-4c5d-8e9f-0123456789ab"
        self.server.store.register_paired_device(
            device_id, "NEXORA iPhone", "a" * 64, permissions=[]
        )
        status, body = self.request(
            "POST", f"/api/v1/devices/{device_id}/permissions",
            body=json.dumps({"permissions": ["chat:read_write"]}),
            headers=self.auth_headers()
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["device"]["permissions"], ["chat:read_write"])
        self.assertTrue(self.server.store.paired_device_allows(device_id, "chat:read_write"))

        status, body = self.request(
            "POST", f"/api/v1/devices/{device_id}/permissions",
            body=json.dumps({"permissions": ["media:generate"]}),
            headers=self.auth_headers()
        )
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["error"]["code"], "INVALID_DEVICE_PERMISSIONS")

    def test_device_delete_revokes_and_blocks_authorization(self):
        device_id = "4b3d3e2a-6f7a-4c5d-8e9f-0123456789ab"
        self.server.store.register_paired_device(
            device_id, "NEXORA iPhone", "a" * 64
        )
        status, body = self.request("DELETE", f"/api/v1/devices/{device_id}",
                                    headers=self.auth_headers())
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["revoked"])
        self.assertFalse(self.server.store.paired_device_allows(device_id, "chat:read_write"))

        status, body = self.request("DELETE", f"/api/v1/devices/{device_id}",
                                    headers=self.auth_headers())
        self.assertEqual(status, 404)
        self.assertEqual(json.loads(body)["error"]["code"], "DEVICE_NOT_FOUND_OR_REVOKED")


    def test_device_registration_is_not_exposed_as_an_api(self):
        status, body = self.request(
            "POST", "/api/v1/devices",
            body=json.dumps({"id": "4b3d3e2a-6f7a-4c5d-8e9f-0123456789ab",
                             "label": "Unverified phone",
                             "key_fingerprint": "a" * 64}),
            headers=self.auth_headers()
        )
        self.assertEqual(status, 404)
        self.assertEqual(json.loads(body)["error"]["code"], "NOT_FOUND")
        self.assertEqual(self.server.store.list_paired_devices(), [])

    def test_device_permissions_reject_non_object_json(self):
        device_id = "4b3d3e2a-6f7a-4c5d-8e9f-0123456789ab"
        self.server.store.register_paired_device(
            device_id, "NEXORA iPhone", "a" * 64
        )
        status, body = self.request(
            "POST", f"/api/v1/devices/{device_id}/permissions",
            body=json.dumps(["chat:read_write"]),
            headers=self.auth_headers()
        )
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["error"]["code"], "INVALID_BODY")
        self.assertTrue(self.server.store.paired_device_allows(device_id, "chat:read_write"))

    def test_core_refuses_non_loopback_bind_addresses(self):
        with self.assertRaisesRegex(ValueError, "only bind to localhost"):
            build_server(host="0.0.0.0", port=0)


if __name__ == "__main__":
    unittest.main()


class AgentEngineTests(unittest.TestCase):
    def test_safe_calculator_allows_arithmetic(self):
        from nexora_core.agent import safe_calculate
        self.assertEqual(safe_calculate("(12 + 3) * 4"), 60)
        self.assertEqual(safe_calculate("2 ** 3"), 8)

    def test_safe_calculator_rejects_code_and_names(self):
        from nexora_core.agent import safe_calculate
        for expression in ("__import__('os').system('whoami')", "x + 1", "1 / 0"):
            with self.subTest(expression=expression), self.assertRaises(ValueError):
                safe_calculate(expression)

    def test_agent_executes_only_allowlisted_calculator_tool(self):
        from nexora_core.agent import run_agent
        class FakeProvider:
            def __init__(self): self.calls = 0
            def generate_chat(self, messages):
                self.calls += 1
                if self.calls == 1:
                    return json.dumps({"type":"plan","summary":"Calcular","steps":[{"tool":"calculator","input":{"expression":"7*8"}}]})
                return "El resultado es 56."
        result = run_agent(FakeProvider(), "¿Cuánto es 7 por 8?")
        self.assertTrue(result["completed"])
        self.assertEqual(result["steps"][0]["result"], 56)
        self.assertEqual(result["answer"], "El resultado es 56.")

    def test_agent_rejects_unapproved_tool(self):
        from nexora_core.agent import run_agent
        class FakeProvider:
            def generate_chat(self, messages):
                return json.dumps({"type":"plan","summary":"Ejecutar","steps":[{"tool":"run_command","input":{"command":"whoami"}}]})
        with self.assertRaises(ValueError):
            run_agent(FakeProvider(), "Ejecuta algo.")
