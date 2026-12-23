from __future__ import annotations

import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from api import main
from core.config import settings


def test_paraphrase_retrieves_the_right_source():
    try:
        import llama_index.embeddings.huggingface  # noqa: F401
    except ModuleNotFoundError as exc:
        if exc.name not in {"llama_index.embeddings", "llama_index.embeddings.huggingface"}:
            raise
        raise unittest.SkipTest("requires the embeddings extra") from exc
    headers = {"x-api-key": settings.arda_api_key}
    with (
        patch.object(settings, "use_mock_llm", True),
        patch.object(settings, "use_mock_embedder", False),
        patch.object(main, "redis_reachable", return_value=False),
        TestClient(main.create_app(), headers=headers) as client,
    ):
        for doc, passage in (
            ("transport", "Automobiles need gasoline."),
            ("garden", "Roses thrive in fertile soil."),
            ("baking", "Sourdough rises overnight."),
        ):
            result = client.post("/memory/ingest", json={"doc_id": doc, "text": passage})
            assert result.json()["status"] == "completed"
        result = client.post("/memory/query", json={"message": "Which fuel powers cars?", "top_k": 1})
        assert result.json()["result"]["sources"][0]["metadata"]["doc_id"] == "transport"


if __name__ == "__main__":
    test_paraphrase_retrieves_the_right_source()
