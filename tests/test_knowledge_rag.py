# -*- coding: utf-8 -*-
"""知识库向量检索（RAG）测试。

覆盖三块：
1. 切片：数量、类型、元数据能否正确抠出来
2. 索引：构建、持久化、按 doc_type 过滤
3. 对外接口：索引缺失时降级不报错

不依赖任何外部 API —— 用 HashingEmbedder 保证离线可跑、结果确定。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.knowledge.chunking import (
    Chunk,
    build_chunks,
    chunk_stats,
    extract_meta,
    parse_frontmatter,
    split_sections,
)
from app.knowledge.embeddings import HashingEmbedder, get_embedder
from app.knowledge.vector_store import VectorIndex


# ---------------- 切片 ----------------
def test_frontmatter_parsed():
    meta, body = parse_frontmatter("---\ndoc_type: policy\ndomain: 质量问题\n---\n\n## 标题\n内容")
    assert meta["doc_type"] == "policy"
    assert meta["domain"] == "质量问题"
    assert body.strip().startswith("## 标题")


def test_sections_split_by_h2():
    body = "前言\n## 第一节\n内容 A\n## 第二节\n内容 B"
    sections = split_sections(body)
    assert [title for title, _ in sections] == ["第一节", "第二节"]
    assert "内容 B" in sections[1][1]


def test_extract_meta_from_bullets_and_yaml():
    bullet_meta = extract_meta("- policy_ref: 7天无理由\n- ticket_types: return_refund")
    assert bullet_meta["policy_ref"] == "7天无理由"
    assert bullet_meta["ticket_types"] == "return_refund"

    yaml_meta = extract_meta("```yaml\nrule_id: COMP-QLTY-001\npolicy_ref: 破损·严重\n```")
    assert yaml_meta["rule_id"] == "COMP-QLTY-001"


@pytest.fixture(scope="module")
def chunks() -> list[Chunk]:
    return build_chunks()


@pytest.fixture()
def tmp_dir():
    """项目内的临时目录。

    不用 pytest 的 tmp_path：某些受限终端（CI 沙箱 / 受控环境）
    无法访问系统临时目录，会抛 PermissionError。
    """
    import shutil

    base = Path(__file__).resolve().parent / ".tmp_knowledge"
    base.mkdir(parents=True, exist_ok=True)
    try:
        yield base
    finally:
        shutil.rmtree(base, ignore_errors=True)


def test_chunks_built(chunks):
    assert len(chunks) >= 100, f"chunk 数量异常：{len(chunks)}"
    stats = chunk_stats(chunks)
    assert stats.get("policy", 0) > 10
    assert stats.get("script", 0) > 10
    assert stats.get("compensation", 0) > 0


def test_chunks_carry_ids_for_backlink(chunks):
    """检索结果必须能回链到具体条款（knowledge_base/README.md 的硬要求）。"""
    policy_chunks = [chunk for chunk in chunks if chunk.doc_type == "policy"]
    assert any(chunk.meta.get("policy_ref") for chunk in policy_chunks)

    script_chunks = [chunk for chunk in chunks if chunk.doc_type == "script"]
    assert any(chunk.meta.get("script_id") for chunk in script_chunks)

    for chunk in chunks:
        assert chunk.path.startswith("knowledge_base/")
        assert "#" in chunk.chunk_id


# ---------------- 向量化 ----------------
def test_hashing_embedder_is_deterministic():
    embedder = HashingEmbedder()
    first = embedder.embed_query("7天无理由退货")
    second = embedder.embed_query("7天无理由退货")
    assert first == second
    assert len(first) == embedder.dim
    assert any(value != 0 for value in first)


def test_hashing_embedder_prefers_similar_text():
    embedder = HashingEmbedder()
    query = embedder.embed_query("7天无理由退货")
    similar = embedder.embed_query("7天无理由退货，不影响二次销售")
    different = embedder.embed_query("发票开错了要重开")

    def cosine(a, b):
        return sum(x * y for x, y in zip(a, b))

    assert cosine(query, similar) > cosine(query, different)


# ---------------- 索引 ----------------
def test_index_build_and_filter(chunks):
    embedder = HashingEmbedder()
    index = VectorIndex.build(embedder, chunks)

    hits = index.search_text(embedder, "7天无理由", top_k=3, doc_types=("policy",))
    assert hits, "应当能检索到政策条款"
    assert all(hit.chunk.doc_type == "policy" for hit in hits)

    # 结果按分数降序
    scores = [hit.score for hit in hits]
    assert scores == sorted(scores, reverse=True)


def test_index_roundtrip(chunks, tmp_dir):
    embedder = HashingEmbedder()
    index = VectorIndex.build(embedder, chunks)
    target = tmp_dir / "index.json"
    index.save(target)
    assert target.exists()

    loaded = VectorIndex.load(target)
    assert len(loaded.chunks) == len(index.chunks)
    assert loaded.embedder_name == index.embedder_name

    hits = loaded.search_text(embedder, "发票", top_k=1)
    assert hits


def test_meta_filter(chunks):
    embedder = HashingEmbedder()
    index = VectorIndex.build(embedder, chunks)
    hits = index.search_text(
        embedder, "无理由", top_k=5, meta_filter={"policy_ref": "7天无理由"}
    )
    assert hits, "按 policy_ref 过滤应能命中"
    assert all(hit.chunk.meta.get("policy_ref") == "7天无理由" for hit in hits)


# ---------------- 对外接口 ----------------
def test_semantic_search_degrades_when_index_missing(monkeypatch, tmp_dir):
    """索引不存在时必须返回空列表，而不是抛异常拖垮主流程。"""
    from app.knowledge import semantic

    monkeypatch.setenv("VECTOR_STORE_BACKEND", "json")
    monkeypatch.setenv("KNOWLEDGE_INDEX_PATH", str(tmp_dir / "not_exists.json"))
    semantic.reload_index()
    try:
        assert semantic.is_available() is False
        assert semantic.semantic_search("随便问点什么") == []
    finally:
        semantic.reload_index()


def test_get_embedder_supports_offline_switch(monkeypatch):
    """EMBEDDING_PROVIDER=hash 时必须走离线实现。

    注意：不能依赖"没有 .env"，本地开发时 .env 通常是有 Key 的，
    所以这里显式指定 provider 来验证分支。
    """
    monkeypatch.setenv("EMBEDDING_PROVIDER", "hash")
    monkeypatch.delenv("EMBEDDING_API_KEY", raising=False)
    assert isinstance(get_embedder(), HashingEmbedder)
