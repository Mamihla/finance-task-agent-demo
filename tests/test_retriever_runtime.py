from __future__ import annotations

import unittest
from unittest.mock import patch

import rag.retriever as retriever


class RetrieverRuntimeTests(unittest.TestCase):
    def tearDown(self) -> None:
        retriever._LOADED_EMBEDDING_MODELS.clear()
        retriever._EMBEDDING_MODEL_CACHE.clear()

    def test_runtime_load_prefers_local_files_only_by_default(self) -> None:
        captured = {}

        def fake_sentence_transformer(model_name, local_files_only=False):
            captured["model_name"] = model_name
            captured["local_files_only"] = local_files_only
            return object()

        with patch("rag.retriever.SentenceTransformer", side_effect=fake_sentence_transformer):
            retriever.load_embedding_model("fake-model")

        self.assertEqual(captured["model_name"], "fake-model")
        self.assertTrue(captured["local_files_only"])
        self.assertTrue(retriever.is_embedding_model_loaded("fake-model"))

    def test_explicit_non_local_load_is_allowed_for_warmup(self) -> None:
        captured = {}

        def fake_sentence_transformer(model_name, local_files_only=False):
            captured["model_name"] = model_name
            captured["local_files_only"] = local_files_only
            return object()

        with patch("rag.retriever.SentenceTransformer", side_effect=fake_sentence_transformer):
            retriever.load_embedding_model("fake-model", local_files_only=False)

        self.assertEqual(captured["model_name"], "fake-model")
        self.assertFalse(captured["local_files_only"])


if __name__ == "__main__":
    unittest.main()
