import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import numpy as np

os.environ.setdefault("RAG_SKIP_MODEL_LOAD", "1")

import app.vector_store as vs_module  # noqa: E402
from app.ingest import build_chunk, extract_overlap, find_nearby_images, is_toc_entry  # noqa: E402
from app.llm import generate_answer, get_groq_api_key  # noqa: E402
from app.query import is_safety_section, merge_overlapping_contexts, query_rag  # noqa: E402


class TestVectorStoreAndChunkingIntegration(unittest.TestCase):
    def test_vector_store_add_save_load_search_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            idx_path = os.path.join(tmpdir, "index.faiss")
            meta_path = os.path.join(tmpdir, "meta.pkl")
            with patch.object(vs_module, "INDEX_PATH", idx_path), patch.object(vs_module, "META_PATH", meta_path):
                store = vs_module.VectorStore(dim=4)
                self.assertFalse(store.exists())

                vectors = np.array(
                    [
                        [1.0, 0.0, 0.0, 0.0],
                        [0.0, 1.0, 0.0, 0.0],
                    ],
                    dtype=np.float32,
                )
                metas = [
                    {"type": "text", "title": "Safety Rules", "text": "Always wear PPE.", "page": 12},
                    {"type": "text", "title": "Oil Change", "text": "Drain hydraulic oil.", "page": 25},
                ]
                store.add(vectors, metas)
                store.save()
                self.assertTrue(store.exists())

                reloaded = vs_module.VectorStore(dim=4)
                reloaded.load()
                results = reloaded.search(np.array([[0.95, 0.05, 0.0, 0.0]], dtype=np.float32), k=1)
                self.assertEqual(len(results), 1)
                self.assertEqual(results[0]["title"], "Safety Rules")

    def test_chunk_overlap_and_toc_filtering(self):
        toc_chunk = {"text": "Chapter 1 ........ 12", "title": "Contents ...... 1"}
        self.assertTrue(is_toc_entry(toc_chunk))

        buffer = [
            {"text": "Lower boom before leaving cab.", "y0": 100, "y1": 115},
            {"text": "Engage park brake and remove ignition key.", "y0": 120, "y1": 135},
        ]
        images = [{"id": "img1.png", "y_position": 125, "height": 40}, {"id": "far.png", "y_position": 600, "height": 50}]
        nearby = find_nearby_images(100, 135, images, threshold=150)
        self.assertEqual(nearby, ["img1.png"])

        chunk = build_chunk("SAFETY", None, "Cab Exit", 46, buffer, nearby, "OMT312630.pdf")
        self.assertIsNotNone(chunk)
        self.assertEqual(chunk["images"], ["img1.png"])

        overlap = extract_overlap(buffer, overlap_size=45)
        self.assertTrue(len(overlap) >= 1)

    def test_merge_overlapping_contexts_and_safety_detection(self):
        shared = "Always lower the boom to the ground and engage the parking brake before exiting."
        c1 = {"text": f"Pre-exit steps: {shared}"}
        c2 = {"text": f"{shared} Remove the key from the ignition switch."}
        merged = merge_overlapping_contexts([c1, c2])
        self.assertEqual(len(merged), 2)
        self.assertTrue(merged[1].get("is_continuation"))
        self.assertIn("Remove the key", merged[1]["text"])
        self.assertTrue(is_safety_section("WARNING: High pressure hydraulic fluid hazard."))


class TestRagQueryAndGroqIntegration(unittest.TestCase):
    def test_query_rag_prioritizes_exact_title_and_returns_images(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            idx_path = os.path.join(tmpdir, "index.faiss")
            meta_path = os.path.join(tmpdir, "meta.pkl")
            with patch.object(vs_module, "INDEX_PATH", idx_path), patch.object(vs_module, "META_PATH", meta_path):
                store = vs_module.VectorStore(dim=4)
                vectors = np.array(
                    [
                        [0.8, 0.2, 0.0, 0.0],
                        [0.9, 0.1, 0.0, 0.0],
                    ],
                    dtype=np.float32,
                )
                metas = [
                    {
                        "type": "text",
                        "pdf_name": "OMT312630.pdf",
                        "section": "GENERAL",
                        "subsection": None,
                        "title": "Unrelated topic",
                        "page": 10,
                        "text": "General maintenance overview text for machine.",
                        "images": ["img_other.png"],
                    },
                    {
                        "type": "text",
                        "pdf_name": "OMT312630.pdf",
                        "section": "SAFETY",
                        "subsection": None,
                        "title": "Safety precautions",
                        "page": 46,
                        "text": "WARNING: Keep safety devices working and wear seatbelt.",
                        "images": ["img_safety.png"],
                    },
                ]
                store.add(vectors, metas)
                store.save()

                with patch("app.query.embed_query", return_value=np.array([[0.85, 0.15, 0.0, 0.0]], dtype=np.float32)), \
                     patch("app.query.get_relevant_images", return_value=["img_safety.png"]):
                    res = query_rag("safety precautions")

                self.assertNotIn("error", res)
                self.assertEqual(res["source_pdf"], "OMT312630.pdf")
                self.assertEqual(res["context"][0]["title"], "Safety precautions")
                self.assertEqual(res["context"][0]["context_type"], "safety")
                self.assertEqual(res["images"], ["img_safety.png"])

    def test_groq_generate_answer_success(self):
        mock_resp = MagicMock()
        mock_resp.raise_for_status.return_value = None
        mock_resp.json.return_value = {
            "choices": [{"message": {"content": "## Safety\n- Wear seatbelt"}}]
        }

        with patch("app.llm.requests.post", return_value=mock_resp) as post_mock:
            out = generate_answer(
                [{"section": "SAFETY", "subsection": None, "title": "Seatbelt", "page": 46, "text": "Wear seatbelt."}],
                "Should I wear a seatbelt?",
                api_key="gsk_test_key",
                model="qwen/qwen3.8-27b",
            )

        self.assertIn("Wear seatbelt", out)
        called_url = post_mock.call_args.args[0]
        self.assertEqual(called_url, "https://api.groq.com/openai/v1/chat/completions")
        self.assertIsNotNone(get_groq_api_key("gsk_test_key"))


if __name__ == "__main__":
    unittest.main()
