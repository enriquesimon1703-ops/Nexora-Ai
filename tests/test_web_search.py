import unittest
from unittest.mock import patch

from nexora_core import web_search


class WebSearchTests(unittest.TestCase):
    def test_private_and_local_addresses_are_blocked(self):
        with patch("nexora_core.web_search.socket.getaddrinfo", return_value=[
            (2, 1, 6, "", ("127.0.0.1", 443))
        ]):
            with self.assertRaisesRegex(web_search.WebSearchError, "privada"):
                web_search._validate_public_url("https://localhost/")

    def test_non_http_schemes_and_credentials_are_blocked(self):
        for url in ("file:///etc/passwd", "https://user:pass@example.com/"):
            with self.subTest(url=url), self.assertRaises(web_search.WebSearchError):
                web_search._validate_public_url(url)

    def test_search_parser_extracts_result_title_and_url(self):
        parser = web_search._SearchParser()
        parser.feed('<a class="result__a" href="https://example.com/story">Example story</a>')
        self.assertEqual(parser.items[0]["title"], "Example story")
        self.assertEqual(parser.items[0]["url"], "https://example.com/story")

    def test_search_returns_only_validated_public_results(self):
        html = b'<a class="result__a" href="https://example.com/a">A story</a>'
        with patch("nexora_core.web_search._request", return_value=(html, "utf-8")), \
             patch("nexora_core.web_search._validate_public_url", side_effect=lambda url: url):
            results = web_search.search_web("test query", 1)
        self.assertEqual(results, [{
            "title": "A story", "url": "https://example.com/a", "snippet": ""
        }])

    def test_page_reader_removes_script_content_and_limits_text(self):
        html = b"<html><head><title>Sample page</title><script>secret()</script></head><body><h1>Hello</h1><p>World</p></body></html>"
        with patch("nexora_core.web_search._request", return_value=(html, "utf-8")), \
             patch("nexora_core.web_search._validate_public_url", return_value="https://example.com/"):
            result = web_search.read_webpage("https://example.com/")
        self.assertEqual(result["title"], "Sample page")
        self.assertIn("Hello", result["text"])
        self.assertIn("World", result["text"])
        self.assertNotIn("secret", result["text"])

    def test_invalid_queries_are_rejected(self):
        with self.assertRaises(web_search.WebSearchError):
            web_search.search_web(" ")
        with self.assertRaises(web_search.WebSearchError):
            web_search.search_web("hello", 6)


if __name__ == "__main__":
    unittest.main()
