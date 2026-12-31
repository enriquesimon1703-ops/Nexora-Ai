import json
import os
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer

from nexora_core.server import NexoraHandler


class CoreApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["NEXORA_LOCAL_TOKEN"] = "test-token-that-is-at-least-32-characters"
        os.environ["NEXORA_ALLOWED_ORIGIN"] = "http://localhost:5173"
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), NexoraHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.port = cls.server.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def request(self, method, path, body=None, headers=None):
        connection = HTTPConnection("127.0.0.1", self.port)
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        result = response.status, response.read()
        connection.close()
        return result

    def test_health_reports_model_not_configured(self):
        status, body = self.request("GET", "/health")
        self.assertEqual(status, 200)
        payload = json.loads(body)
        self.assertFalse(payload["model"]["ready"])
        self.assertEqual(payload["model"]["status"], "not_configured")

    def test_chat_requires_authentication(self):
        status, _ = self.request(
            "POST", "/api/v1/chat",
            body=json.dumps({"message": "hello"}),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(status, 401)

    def test_chat_does_not_fake_a_model_response(self):
        status, body = self.request(
            "POST", "/api/v1/chat",
            body=json.dumps({"message": "hello"}),
            headers={
                "Content-Type": "application/json",
                "Authorization": "Bearer test-token-that-is-at-least-32-characters",
            },
        )
        self.assertEqual(status, 503)
        self.assertEqual(json.loads(body)["error"]["code"], "MODEL_NOT_CONFIGURED")

    def test_rejects_unapproved_origin(self):
        status, _ = self.request(
            "GET", "/health",
            headers={"Origin": "https://untrusted.example"},
        )
        self.assertEqual(status, 403)


if __name__ == "__main__":
    unittest.main()
