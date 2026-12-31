import unittest

from nexora_core.documents import DocumentError, MAX_DOCUMENT_BYTES, extract_document_text


class DocumentExtractionTests(unittest.TestCase):
    def test_extracts_utf8_text(self):
        self.assertEqual(extract_document_text("notes.txt", b"Hola NEXORA"), "Hola NEXORA")

    def test_rejects_unsupported_extension(self):
        with self.assertRaises(DocumentError):
            extract_document_text("payload.exe", b"hello")

    def test_rejects_empty_document(self):
        with self.assertRaises(DocumentError):
            extract_document_text("empty.txt", b"   ")

    def test_rejects_invalid_utf8(self):
        with self.assertRaises(DocumentError):
            extract_document_text("bad.txt", b"\\xff\\xfe")

    def test_rejects_oversized_document(self):
        with self.assertRaises(DocumentError):
            extract_document_text("large.txt", b"x" * (MAX_DOCUMENT_BYTES + 1))


if __name__ == "__main__":
    unittest.main()
