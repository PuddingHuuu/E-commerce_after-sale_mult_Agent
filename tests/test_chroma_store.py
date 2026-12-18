# -*- coding: utf-8 -*-
"""ChromaDB 适配器测试。

不依赖真实 chromadb 的纯逻辑测试永远运行；真实 Chroma 集成测试在安装
chromadb 后自动执行（未安装时 skip）。
"""

from __future__ import annotations

import pytest

from pathlib import Path

from app.knowledge.chunking import Chunk
from app.knowledge.chroma_store import (
    _chunk_from_metadata,
    _sanitize_metadata,
    _where_clause,
)


def _chunk() -> Chunk:
    return Chunk(
        chunk_id="policies/10-quality.md#15天质量问题换货",
        doc_type="policy",
        title="15天质量问题换货",
        text="测试文本",
        path="knowledge_base/policies/10-quality.md",
        domain="质量问题",
        meta={"policy_ref": "15天质量问题换货", "ticket_types": "exchange"},
    )


def test_sanitize_metadata_keeps_scalar_and_flat_fields():
    metadata = _sanitize_metadata(_chunk())
    assert metadata["chunk_id"] == "policies/10-quality.md#15天质量问题换货"
    assert metadata["doc_type"] == "policy"
    assert metadata["policy_ref"] == "15天质量问题换货"
    assert isinstance(metadata["meta_json"], str)


def test_chunk_roundtrip_from_metadata():
    metadata = _sanitize_metadata(_chunk())
    chunk = _chunk_from_metadata(metadata, "测试文本")
    assert chunk.chunk_id == "policies/10-quality.md#15天质量问题换货"
    assert chunk.doc_type == "policy"
    assert chunk.meta["policy_ref"] == "15天质量问题换货"


def test_where_clause_combines_conditions():
    where = _where_clause(("policy", "script"), {"policy_ref": "7天无理由"})
    assert where is not None
    assert "$and" in where
    assert {"doc_type": {"$in": ["policy", "script"]}} in where["$and"]
    assert {"policy_ref": "7天无理由"} in where["$and"]
    assert _where_clause(None, None) is None


def test_chroma_build_and_search():
    pytest.importorskip("chromadb")
    import shutil

    from app.knowledge.embeddings import HashingEmbedder
    from app.knowledge.chroma_store import ChromaIndex

    base = Path(__file__).resolve().parent / ".tmp_chroma"
    base.mkdir(parents=True, exist_ok=True)
    try:
        chunks = [_chunk()]
        embedder = HashingEmbedder()
        index = ChromaIndex.build(embedder, chunks, persist_dir=base)
        assert index.dim == embedder.dim

        loaded = ChromaIndex.load(persist_dir=base)
        hits = loaded.search_text(embedder, "质量换货", top_k=1, doc_types=("policy",))
        assert hits
        assert hits[0].chunk.chunk_id == chunks[0].chunk_id
    finally:
        shutil.rmtree(base, ignore_errors=True)
