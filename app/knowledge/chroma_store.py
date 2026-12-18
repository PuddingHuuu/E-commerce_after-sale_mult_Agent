# -*- coding: utf-8 -*-
"""ChromaDB 向量存储适配器。

与 ``vector_store.VectorIndex`` 暴露相同的最小接口（build / load / search_text），
因此 ``semantic.py`` 和检索节点不需要关心底层是 JSON 文件还是 Chroma。

设计约束：
1. 只在新开关开启时才被使用；未安装 chromadb 或索引不存在时由上层降级；
2. 复用现有 embedder，不让 Chroma 自己下载/计算 embedding；
3. 文档、向量、元数据一起持久化到 ``knowledge_base/.index/chroma/``；
4. 检索结果重建为 ``SearchHit``，保持 upper layer 的字段和混合打分方式一致。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Sequence

from app.knowledge.chunking import Chunk
from app.knowledge.embeddings import Embedder
from app.knowledge.vector_store import SearchHit, _lexical

DEFAULT_CHROMA_DIR = (
    Path(__file__).resolve().parents[2] / "knowledge_base" / ".index" / "chroma"
)
DEFAULT_COLLECTION = "knowledge_chunks"
META_FILENAME = "index_meta.json"
INDEX_VERSION = 1


def _chroma_dir(override: str | Path | None = None) -> Path:
    if override is not None:
        return Path(override)
    return Path(os.getenv("KNOWLEDGE_CHROMA_PATH") or DEFAULT_CHROMA_DIR)


def _collection_name() -> str:
    return os.getenv("KNOWLEDGE_CHROMA_COLLECTION") or DEFAULT_COLLECTION


def _sanitize_metadata(chunk: Chunk) -> dict[str, Any]:
    """Chroma 只接受标量元数据，把嵌套值转成 JSON 字符串。"""
    metadata: dict[str, Any] = {
        "chunk_id": chunk.chunk_id,
        "doc_type": chunk.doc_type,
        "title": chunk.title,
        "path": chunk.path,
        "domain": chunk.domain,
        "meta_json": json.dumps(chunk.meta, ensure_ascii=False),
    }
    for key, value in chunk.meta.items():
        if value is None or key in metadata:
            continue
        if isinstance(value, (str, int, float, bool)):
            metadata[key] = value
        else:
            metadata[key] = json.dumps(value, ensure_ascii=False)
    return metadata


def _chunk_from_metadata(metadata: dict[str, Any], text: str) -> Chunk:
    raw_meta = metadata.get("meta_json") or "{}"
    try:
        meta = json.loads(raw_meta)
        if not isinstance(meta, dict):
            meta = {}
    except (TypeError, ValueError):
        meta = {}
    return Chunk(
        chunk_id=str(metadata.get("chunk_id") or ""),
        doc_type=str(metadata.get("doc_type") or ""),
        title=str(metadata.get("title") or ""),
        text=text or "",
        path=str(metadata.get("path") or ""),
        domain=str(metadata.get("domain") or ""),
        meta=meta,
    )


def _where_clause(
    doc_types: Sequence[str] | None,
    meta_filter: dict[str, str] | None,
) -> dict[str, Any] | None:
    conditions: list[dict[str, Any]] = []
    if doc_types:
        conditions.append({"doc_type": {"$in": list(doc_types)}})
    for key, value in (meta_filter or {}).items():
        if value is not None:
            conditions.append({key: value})
    if not conditions:
        return None
    if len(conditions) == 1:
        return conditions[0]
    return {"$and": conditions}


class ChromaIndex:
    """ChromaDB 持久化索引，接口与 VectorIndex 对齐。"""

    def __init__(
        self,
        collection: Any,
        embedder_name: str,
        dim: int,
        persist_dir: Path,
    ) -> None:
        self.collection = collection
        self.embedder_name = embedder_name
        self.dim = dim
        self.persist_dir = persist_dir

    @staticmethod
    def _client(persist_dir: Path) -> Any:
        import chromadb

        persist_dir.mkdir(parents=True, exist_ok=True)
        return chromadb.PersistentClient(path=str(persist_dir))

    @classmethod
    def build(
        cls,
        embedder: Embedder,
        chunks: list[Chunk],
        persist_dir: str | Path | None = None,
    ) -> "ChromaIndex":
        target = _chroma_dir(persist_dir)
        name = _collection_name()
        try:
            import chromadb  # noqa: F401
        except ImportError as exc:  # pragma: no cover - 依赖缺失时由调用方处理
            raise RuntimeError(
                "未安装 chromadb，请执行 uv sync；或使用 --backend json"
            ) from exc

        client = cls._client(target)
        try:
            client.delete_collection(name=name)
        except Exception:
            pass
        collection = client.get_or_create_collection(
            name=name,
            metadata={"hnsw:space": "cosine"},
        )

        vectors = embedder.embed_documents([chunk.text for chunk in chunks])
        dim = len(vectors[0]) if vectors else 0
        batch_size = 100
        for start in range(0, len(chunks), batch_size):
            batch_chunks = chunks[start : start + batch_size]
            collection.add(
                ids=[chunk.chunk_id for chunk in batch_chunks],
                embeddings=vectors[start : start + batch_size],
                documents=[chunk.text for chunk in batch_chunks],
                metadatas=[_sanitize_metadata(chunk) for chunk in batch_chunks],
            )

        meta = {
            "version": INDEX_VERSION,
            "embedder": embedder.name,
            "dim": dim,
            "collection": name,
            "count": len(chunks),
        }
        (target / META_FILENAME).write_text(
            json.dumps(meta, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return cls(collection=collection, embedder_name=embedder.name, dim=dim, persist_dir=target)

    @classmethod
    def load(cls, persist_dir: str | Path | None = None) -> "ChromaIndex":
        target = _chroma_dir(persist_dir)
        meta_path = target / META_FILENAME
        if not meta_path.exists():
            raise FileNotFoundError(f"Chroma 索引不存在：{target}")
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if meta.get("version") != INDEX_VERSION:
            raise ValueError(f"Chroma 索引版本不匹配：{meta.get('version')}")

        import chromadb

        client = chromadb.PersistentClient(path=str(target))
        collection = client.get_collection(name=meta.get("collection") or _collection_name())
        return cls(
            collection=collection,
            embedder_name=str(meta.get("embedder") or ""),
            dim=int(meta.get("dim") or 0),
            persist_dir=target,
        )

    def search_text(
        self,
        embedder: Embedder,
        query: str,
        top_k: int = 5,
        doc_types: Sequence[str] | None = None,
        meta_filter: dict[str, str] | None = None,
    ) -> list[SearchHit]:
        if not query or not query.strip():
            return []
        count = int(self.collection.count())
        if count <= 0:
            return []

        query_vector = embedder.embed_query(query)
        n_results = min(max(top_k * 5, top_k), count)
        where = _where_clause(doc_types, meta_filter)
        include = ["documents", "metadatas", "distances"]
        try:
            results = self.collection.query(
                query_embeddings=[query_vector],
                n_results=n_results,
                where=where,
                include=include,
            )
        except Exception:
            # 某些 Chroma 版本对 $and/$in 或元数据过滤兼容性不同，降级为不过滤查询
            results = self.collection.query(
                query_embeddings=[query_vector],
                n_results=n_results,
                include=include,
            )

        ids = (results.get("ids") or [[]])[0]
        documents = (results.get("documents") or [[]])[0]
        metadatas = (results.get("metadatas") or [[]])[0]
        distances = (results.get("distances") or [[]])[0]

        hits: list[SearchHit] = []
        for cid, text, metadata, distance in zip(ids, documents, metadatas, distances):
            metadata = metadata or {}
            if not metadata.get("chunk_id"):
                metadata = {**metadata, "chunk_id": cid}
            chunk = _chunk_from_metadata(metadata, text or "")
            if doc_types and chunk.doc_type not in doc_types:
                continue
            if meta_filter and any(
                (chunk.meta.get(key) or "") != value for key, value in meta_filter.items()
            ):
                continue
            vector_score = max(0.0, 1.0 - float(distance if distance is not None else 1.0))
            lexical_score = _lexical(query, chunk.text)
            score = 0.75 * vector_score + 0.25 * lexical_score
            hits.append(SearchHit(chunk, score, vector_score, lexical_score))

        hits.sort(key=lambda hit: hit.score, reverse=True)
        return hits[:top_k]


__all__ = ["ChromaIndex", "DEFAULT_CHROMA_DIR", "DEFAULT_COLLECTION"]
