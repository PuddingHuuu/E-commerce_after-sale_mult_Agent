# -*- coding: utf-8 -*-
"""千问 Embedding 客户端（OpenAI 兼容 /embeddings 接口）。

直接运行可做连通性自检：

    python -m app.knowledge.embeddings "测试文本"
"""
from __future__ import annotations

import sys
from typing import Any

from app.core.config import settings


class EmbeddingError(RuntimeError):
    """Embedding 调用失败或返回维度不符。"""


class QwenEmbeddingClient:
    def __init__(self) -> None:
        self._client = None

    @property
    def available(self) -> bool:
        return bool(settings.embedding_enabled and settings.embedding_api_key.strip())

    @property
    def model(self) -> str:
        return settings.embedding_model

    @property
    def dimension(self) -> int:
        return int(settings.embedding_dim)

    def _get_client(self):
        if self._client is None:
            from openai import OpenAI

            self._client = OpenAI(
                api_key=settings.embedding_api_key,
                base_url=settings.embedding_base_url,
                timeout=settings.embedding_timeout_seconds,
                max_retries=settings.embedding_max_retries,
            )
        return self._client

    def _embed_batch(self, texts: list[str]) -> list[list[float]]:
        if not self.available:
            raise EmbeddingError(
                "Embedding 未启用：请在 .env 设置 EMBEDDING_ENABLED=true 和 EMBEDDING_API_KEY"
            )
        try:
            response = self._get_client().embeddings.create(
                model=settings.embedding_model,
                input=texts,
                dimensions=self.dimension,
                encoding_format="float",
            )
        except Exception as exc:  # noqa: BLE001
            raise EmbeddingError(f"Embedding 请求失败：{type(exc).__name__}: {exc}") from exc

        rows: list[Any] = list(response.data or [])
        rows.sort(key=lambda item: getattr(item, "index", 0))
        if len(rows) != len(texts):
            raise EmbeddingError(
                f"Embedding 返回条数不符：期望 {len(texts)}，实际 {len(rows)}"
            )
        vectors: list[list[float]] = []
        for row in rows:
            vector = [float(value) for value in (row.embedding or [])]
            if len(vector) != self.dimension:
                raise EmbeddingError(
                    f"Embedding 维度不符：期望 {self.dimension}，实际 {len(vector)}"
                )
            vectors.append(vector)
        return vectors

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        batch_size = max(1, int(settings.embedding_batch_size))
        vectors: list[list[float]] = []
        for start in range(0, len(texts), batch_size):
            vectors.extend(self._embed_batch(texts[start:start + batch_size]))
        return vectors

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]


embedding_client = QwenEmbeddingClient()

__all__ = ["EmbeddingError", "QwenEmbeddingClient", "embedding_client"]


if __name__ == "__main__":
    sample = " ".join(sys.argv[1:]) or "商品质量问题换货"
    if not embedding_client.available:
        print("Embedding 未启用：请在 .env 设置 EMBEDDING_ENABLED=true 和 EMBEDDING_API_KEY")
        raise SystemExit(1)
    vector = embedding_client.embed_query(sample)
    print(
        {
            "model": embedding_client.model,
            "dimension": len(vector),
            "preview": [round(value, 4) for value in vector[:5]],
        }
    )
