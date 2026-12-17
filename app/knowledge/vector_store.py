# -*- coding: utf-8 -*-
"""向量索引：构建、持久化、检索。

与现有 ``app/knowledge/retriever.py`` 的关系是**互补**，不是替代：

    retriever.py   按 policy_ref / ticket_type / product_id 精确查  ← 保留
    vector_store   按语义相似度模糊查，作为兜底                    ← 新增

检索打分 = 0.75 × 向量余弦 + 0.25 × 字面重合度。
加字面分的理由：中文条款里「7天无理由」「运费」这类词，字面命中比向量更可靠，
纯向量反而会把"7天无理由"和"15天质量问题"混在一起。
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from app.knowledge.chunking import Chunk
from app.knowledge.embeddings import Embedder

INDEX_VERSION = 1
DEFAULT_INDEX_PATH = (
    Path(__file__).resolve().parents[2] / "knowledge_base" / ".index" / "vector_index.json"
)

_CLEAN_RE = re.compile(r"[\s\W_]+", re.UNICODE)


@dataclass
class SearchHit:
    chunk: Chunk
    score: float
    vector_score: float
    lexical_score: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk.chunk_id,
            "doc_type": self.chunk.doc_type,
            "title": self.chunk.title,
            "path": self.chunk.path,
            "score": round(self.score, 4),
            "vector_score": round(self.vector_score, 4),
            "lexical_score": round(self.lexical_score, 4),
            "policy_ref": self.chunk.meta.get("policy_ref"),
            "snippet": self.chunk.text[:160].replace("\n", " "),
            "text": self.chunk.text[:500].replace("\n", " "),
        }


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


def _bigrams(text: str) -> set[str]:
    cleaned = _CLEAN_RE.sub("", text.lower())
    return {cleaned[i : i + 2] for i in range(max(0, len(cleaned) - 1))}


def _lexical(query: str, text: str) -> float:
    """查询字 bigram 在文档中的覆盖率，0~1。"""
    query_grams = _bigrams(query)
    if not query_grams:
        return 0.0
    doc_grams = _bigrams(text)
    return len(query_grams & doc_grams) / len(query_grams)


class VectorIndex:
    """内存索引；chunk 数量在几百量级，不需要向量数据库。"""

    def __init__(
        self,
        chunks: list[Chunk],
        vectors: list[list[float]],
        embedder_name: str,
        dim: int,
    ) -> None:
        if len(chunks) != len(vectors):
            raise ValueError("chunks 与 vectors 数量不一致")
        self.chunks = chunks
        self.vectors = vectors
        self.embedder_name = embedder_name
        self.dim = dim

    # ---------- 构建 ----------
    @classmethod
    def build(cls, embedder: Embedder, chunks: list[Chunk]) -> "VectorIndex":
        vectors = embedder.embed_documents([chunk.text for chunk in chunks])
        return cls(chunks, vectors, embedder.name, len(vectors[0]) if vectors else 0)

    # ---------- 持久化 ----------
    def save(self, path: Path | None = None) -> Path:
        target = path or DEFAULT_INDEX_PATH
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": INDEX_VERSION,
            "embedder": self.embedder_name,
            "dim": self.dim,
            "chunks": [chunk.to_dict() for chunk in self.chunks],
            "vectors": self.vectors,
        }
        target.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return target

    @classmethod
    def load(cls, path: Path | None = None) -> "VectorIndex":
        target = path or DEFAULT_INDEX_PATH
        payload = json.loads(target.read_text(encoding="utf-8"))
        if payload.get("version") != INDEX_VERSION:
            raise ValueError(f"索引版本不匹配：{payload.get('version')} != {INDEX_VERSION}")
        return cls(
            chunks=[Chunk.from_dict(raw) for raw in payload["chunks"]],
            vectors=payload["vectors"],
            embedder_name=payload.get("embedder", ""),
            dim=payload.get("dim", 0),
        )

    # ---------- 检索 ----------
    def search(
        self,
        query_vector: Sequence[float],
        query_text: str = "",
        top_k: int = 5,
        doc_types: Sequence[str] | None = None,
        meta_filter: dict[str, str] | None = None,
        min_score: float = 0.0,
    ) -> list[SearchHit]:
        hits: list[SearchHit] = []
        for chunk, vector in zip(self.chunks, self.vectors):
            if doc_types and chunk.doc_type not in doc_types:
                continue
            if meta_filter and any(
                (chunk.meta.get(key) or "") != value for key, value in meta_filter.items()
            ):
                continue
            vector_score = _cosine(query_vector, vector)
            lexical_score = _lexical(query_text, chunk.text) if query_text else 0.0
            score = 0.75 * vector_score + 0.25 * lexical_score
            if score < min_score:
                continue
            hits.append(SearchHit(chunk, score, vector_score, lexical_score))
        hits.sort(key=lambda hit: hit.score, reverse=True)
        return hits[:top_k]

    def search_text(
        self,
        embedder: Embedder,
        query: str,
        top_k: int = 5,
        doc_types: Sequence[str] | None = None,
        meta_filter: dict[str, str] | None = None,
    ) -> list[SearchHit]:
        return self.search(
            embedder.embed_query(query),
            query_text=query,
            top_k=top_k,
            doc_types=doc_types,
            meta_filter=meta_filter,
        )


__all__ = ["SearchHit", "VectorIndex", "DEFAULT_INDEX_PATH"]
