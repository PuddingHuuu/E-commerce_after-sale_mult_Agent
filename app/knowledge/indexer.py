# -*- coding: utf-8 -*-
"""知识库向量索引构建器。

用法：
    python -m app.knowledge.index              # 增量更新
    python -m app.knowledge.index --rebuild    # 删库重建
    python -m app.knowledge.index --dry-run    # 只打印切块统计，不调用 embedding/Chroma
"""
from __future__ import annotations

import argparse
import logging
from typing import Any

from app.core.config import settings
from app.knowledge.chunks import KnowledgeChunk, build_chunks
from app.knowledge.embeddings import EmbeddingError, embedding_client
from app.knowledge.vector_store import get_chroma_client

logger = logging.getLogger(__name__)

INDEX_SCHEMA_VERSION = "1"
_UPSERT_GROUP_SIZE = 32


def collection_metadata() -> dict[str, Any]:
    return {
        "hnsw:space": "cosine",
        "embedding_model": settings.embedding_model,
        "embedding_dim": int(settings.embedding_dim),
        "schema_version": INDEX_SCHEMA_VERSION,
    }


def _metadata_matches(metadata: dict[str, Any] | None) -> bool:
    meta = metadata or {}
    return (
        str(meta.get("embedding_model") or "") == settings.embedding_model
        and str(meta.get("embedding_dim") or "") == str(int(settings.embedding_dim))
        and str(meta.get("schema_version") or "") == INDEX_SCHEMA_VERSION
    )


def get_collection(*, rebuild: bool = False):
    client = get_chroma_client()
    name = settings.chroma_collection
    if rebuild:
        try:
            client.delete_collection(name)
        except Exception:  # noqa: BLE001 - 集合可能本就不存在
            pass
        return client.create_collection(name=name, metadata=collection_metadata())
    try:
        return client.get_or_create_collection(name=name, metadata=collection_metadata())
    except Exception:
        return client.get_collection(name=name)


def _chunk_summary(chunks: list[KnowledgeChunk]) -> dict[str, int]:
    summary: dict[str, int] = {}
    for chunk in chunks:
        summary[chunk.doc_type] = summary.get(chunk.doc_type, 0) + 1
    return summary


def rebuild_index(
    *,
    rebuild: bool = False,
    dry_run: bool = False,
    chunks: list[KnowledgeChunk] | None = None,
) -> dict[str, Any]:
    chunk_list = chunks if chunks is not None else build_chunks()
    report: dict[str, Any] = {
        "chunks": len(chunk_list),
        "by_type": _chunk_summary(chunk_list),
        "model": settings.embedding_model,
        "dim": int(settings.embedding_dim),
        "collection": settings.chroma_collection,
        "added": 0,
        "updated": 0,
        "deleted": 0,
        "skipped": 0,
    }
    if dry_run:
        return report
    if not embedding_client.available:
        raise EmbeddingError(
            "Embedding 未启用：请在 .env 设置 EMBEDDING_ENABLED=true 和 EMBEDDING_API_KEY"
        )

    collection = get_collection(rebuild=rebuild)
    existing = collection.get(include=["metadatas"])
    existing_ids = list(existing.get("ids") or [])
    existing_metas = list(existing.get("metadatas") or [])
    existing_hash = {
        chunk_id: str((meta or {}).get("content_hash") or "")
        for chunk_id, meta in zip(existing_ids, existing_metas)
    }
    model_changed = not rebuild and not _metadata_matches(collection.metadata)
    if model_changed:
        logger.warning("向量索引模型/维度与当前配置不一致，将全量重建 collection")
        try:
            collection.modify(metadata=collection_metadata())
        except Exception as exc:  # noqa: BLE001
            logger.warning("更新 collection metadata 失败：%s", exc)

    current_ids = {chunk.chunk_id for chunk in chunk_list}
    to_delete = [chunk_id for chunk_id in existing_ids if chunk_id not in current_ids]

    to_add: list[KnowledgeChunk] = []
    to_update: list[KnowledgeChunk] = []
    skipped = 0
    for chunk in chunk_list:
        if chunk.chunk_id not in existing_hash:
            to_add.append(chunk)
        elif model_changed or existing_hash[chunk.chunk_id] != chunk.content_hash:
            to_update.append(chunk)
        else:
            skipped += 1

    pending = to_add + to_update
    for start in range(0, len(pending), _UPSERT_GROUP_SIZE):
        group = pending[start:start + _UPSERT_GROUP_SIZE]
        embeddings = embedding_client.embed_documents([chunk.text for chunk in group])
        collection.upsert(
            ids=[chunk.chunk_id for chunk in group],
            embeddings=embeddings,
            documents=[chunk.text for chunk in group],
            metadatas=[chunk.chroma_metadata() for chunk in group],
        )

    if to_delete:
        collection.delete(ids=to_delete)

    report.update(
        {
            "added": len(to_add),
            "updated": len(to_update),
            "deleted": len(to_delete),
            "skipped": skipped,
        }
    )
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="构建知识库 Chroma 向量索引")
    parser.add_argument("--rebuild", action="store_true", help="删除现有 collection 后全量重建")
    parser.add_argument("--dry-run", action="store_true", help="只输出切块统计，不写入向量库")
    args = parser.parse_args(argv)

    try:
        report = rebuild_index(rebuild=args.rebuild, dry_run=args.dry_run)
    except Exception as exc:  # noqa: BLE001
        print(f"索引构建失败：{type(exc).__name__}: {exc}")
        return 1

    print(f"Embedding: {report['model']} ({report['dim']}d)")
    print(f"Chunks: {report['by_type']} (total {report['chunks']})")
    if args.dry_run:
        print("dry-run：未写入向量库")
        return 0
    print(
        f"Chroma collection {report['collection']}: "
        f"added={report['added']} updated={report['updated']} "
        f"deleted={report['deleted']} skipped={report['skipped']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

__all__ = [
    "INDEX_SCHEMA_VERSION",
    "collection_metadata",
    "get_collection",
    "rebuild_index",
    "main",
]
