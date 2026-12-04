import asyncio
import json
import os
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("RAG_SKIP_MODEL_LOAD", "1")

from app.main import app  # noqa: E402


async def asgi_request(method: str, path: str, body: dict | None = None) -> tuple[int, dict[str, str], bytes]:
    """Minimal in-process ASGI client that waits for response completion before signaling disconnect."""
    raw_body = json.dumps(body).encode("utf-8") if body is not None else b""
    headers = [(b"host", b"testserver")]
    if body is not None:
        headers.append((b"content-type", b"application/json"))
        headers.append((b"content-length", str(len(raw_body)).encode("ascii")))

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method.upper(),
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": b"",
        "headers": headers,
        "client": ("127.0.0.1", 12345),
        "server": ("testserver", 80),
    }

    sent_request = False
    response_done = asyncio.Event()
    response_status = 500
    response_headers: dict[str, str] = {}
    response_chunks: list[bytes] = []

    async def receive():
        nonlocal sent_request
        if not sent_request:
            sent_request = True
            return {"type": "http.request", "body": raw_body, "more_body": False}
        await response_done.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        nonlocal response_status, response_headers
        if message["type"] == "http.response.start":
            response_status = message["status"]
            response_headers = {k.decode("latin1").lower(): v.decode("latin1") for k, v in message.get("headers", [])}
        elif message["type"] == "http.response.body":
            response_chunks.append(message.get("body", b""))
            if not message.get("more_body", False):
                response_done.set()

    try:
        await app(scope, receive, send)
    finally:
        response_done.set()
    return response_status, response_headers, b"".join(response_chunks)


class TestMultimodalRagE2E(unittest.TestCase):
    def test_frontend_health_stats_models_and_metrics_flow(self):
        status, _, body = asyncio.run(asgi_request("GET", "/"))
        self.assertEqual(status, 200)
        self.assertIn("Multimodal RAG Studio", body.decode("utf-8"))

        status, _, body = asyncio.run(asgi_request("GET", "/health"))
        self.assertEqual(status, 200)
        health = json.loads(body.decode("utf-8"))
        self.assertEqual(health["status"], "healthy")
        self.assertIn("groq_configured", health)

        status, _, body = asyncio.run(asgi_request("GET", "/models"))
        self.assertEqual(status, 200)
        models_payload = json.loads(body.decode("utf-8"))
        self.assertTrue(len(models_payload.get("models", [])) >= 1)

        status, headers, metrics_body = asyncio.run(asgi_request("GET", "/metrics"))
        self.assertEqual(status, 200)
        self.assertIn("text/plain", headers.get("content-type", ""))
        metrics_text = metrics_body.decode("utf-8")
        self.assertIn("rag_http_requests_total", metrics_text)
        self.assertIn("rag_http_request_duration_seconds_bucket", metrics_text)

    def test_e2e_query_with_mocked_retrieval_and_llm(self):
        mocked_rag = {
            "context": [
                {
                    "section": "SAFETY",
                    "subsection": None,
                    "title": "Cab Door",
                    "page": 79,
                    "pdf_name": "OMT312630.pdf",
                    "text": "Keep cab door latched during operation.",
                    "context_type": "safety",
                }
            ],
            "images": ["cab_door.png"],
            "source_pdf": "OMT312630.pdf",
        }

        with patch("app.main.query_rag", return_value=mocked_rag), \
             patch("app.main.get_groq_api_key", return_value="gsk_e2e_key"), \
             patch("app.main.generate_answer", return_value="Keep the cab door latched during operation."):
            status, _, body = asyncio.run(
                asgi_request("POST", "/query", {"question": "How should the cab door be kept?", "top_k": 5})
            )

        self.assertEqual(status, 200)
        payload = json.loads(body.decode("utf-8"))
        self.assertEqual(payload["answer"], "Keep the cab door latched during operation.")
        self.assertEqual(payload["images"], ["cab_door.png"])
        self.assertEqual(payload["source_pdf"], "OMT312630.pdf")
        self.assertEqual(payload["num_sources"], 1)
        self.assertEqual(payload["sources"][0]["title"], "Cab Door")

        _, _, metrics_body = asyncio.run(asgi_request("GET", "/metrics"))
        self.assertIn('rag_queries_total{status="success"}', metrics_body.decode("utf-8"))

    def test_e2e_missing_api_key_graceful_degradation(self):
        mocked_rag = {
            "context": [
                {
                    "section": "GENERAL",
                    "subsection": None,
                    "title": "Oil Check",
                    "page": 12,
                    "pdf_name": "OMT312630.pdf",
                    "text": "Check hydraulic oil level daily.",
                    "context_type": "procedure",
                }
            ],
            "images": [],
            "source_pdf": "OMT312630.pdf",
        }

        with patch("app.main.query_rag", return_value=mocked_rag), \
             patch("app.main.get_groq_api_key", return_value=None):
            status, _, body = asyncio.run(
                asgi_request("POST", "/query", {"question": "Check hydraulic oil?"})
            )

        self.assertEqual(status, 200)
        payload = json.loads(body.decode("utf-8"))
        self.assertIsNone(payload["answer"])
        self.assertEqual(payload["error_code"], "MISSING_API_KEY")
        self.assertEqual(len(payload["sources"]), 1)

    def test_image_endpoint_blocks_path_traversal(self):
        with tempfile.TemporaryDirectory():
            status, _, _ = asyncio.run(asgi_request("GET", "/images/..%2F..%2F.env"))
            self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
