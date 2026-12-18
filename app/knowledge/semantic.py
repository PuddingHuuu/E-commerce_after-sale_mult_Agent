# -*- coding: utf-8 -*-
"""知识库语义召回（ChromaDB + 千问 Embedding）。

只返回候选引用（chunk_id / ref_id / score / metadata / text），调用方必须回到
`retriever.py` 按 ID 取权威全文/模板。任何配置缺失或调用失败都返回空列表，不阻塞主流程。

自检：
    python -m app.knowledge.semantic "东西坏了想换一个"
"""
from __future__ import annotations

import logging
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Callable

from app.core.config import settings
from app.knowledge.embeddings import embedding_client
from app.knowledge.vector_store import get_chroma_client

logger = logging.getLogger(__name__)


@dataclass
class SemanticHit:
    chunk_id: str
    doc_type: str
    ref_id: str
    score: float
    metadata: dict[str, Any] = field(default_factory=dict)
    text: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "doc_type": self.doc_type,
            "ref_id": self.ref_id,
            "score": round(self.score, 4),
            "metadata": self.metadata,
            "text": self.text,
        }


def _collection_ready():
    """返回可用的 Chroma collection；未配置/索引缺失/模型不匹配时返回 None。"""
    if not settings.chroma_enabled or not embedding_client.available:
        return None
    try:
        collection = get_chroma_client().get_collection(name=settings.chroma_collection)
    except Exception as exc:  # noqa: BLE001
        logger.warning("语义召回跳过：向量集合不可用（%s）", exc)
        return None
    meta = collection.metadata or {}
    model = str(meta.get("embedding_model") or "")
    dim = str(meta.get("embedding_dim") or "")
    if model != settings.embedding_model or dim != str(int(settings.embedding_dim)):
        logger.warning(
            "语义召回跳过：索引模型/维度不匹配（索引 %s/%s，配置 %s/%s），请重建索引",
            model or "?",
            dim or "?",
            settings.embedding_model,
            settings.embedding_dim,
        )
        return None
    return collection


def _query(
    query: str,
    *,
    where: dict[str, Any],
    top_k: int,
    ref_key: str,
    post_filter: Callable[[dict[str, Any]], bool] | None = None,
) -> list[SemanticHit]:
    text = str(query or "").strip()
    if not text:
        return []
    collection = _collection_ready()
    if collection is None:
        return []
    try:
        vector = embedding_client.embed_query(text)
        result = collection.query(
            query_embeddings=[vector],
            n_results=max(top_k * 3, top_k),
            where=where,
            include=["metadatas", "documents", "distances"],
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("语义召回失败：%s: %s", type(exc).__name__, exc)
        return []

    ids = ((result.get("ids") or [[]])[0]) or []
    metadatas = ((result.get("metadatas") or [[]])[0]) or []
    documents = ((result.get("documents") or [[]])[0]) or []
    distances = ((result.get("distances") or [[]])[0]) or []

    hits: list[SemanticHit] = []
    for index, chunk_id in enumerate(ids):
        metadata = dict(metadatas[index] or {}) if index < len(metadatas) else {}
        distance = distances[index] if index < len(distances) else None
        score = 1.0 - float(distance) if distance is not None else 0.0
        if score < float(settings.semantic_min_score):
            continue
        if post_filter is not None and not post_filter(metadata):
            continue
        ref_id = str(metadata.get(ref_key) or metadata.get("ref_id") or chunk_id)
        text_value = str(documents[index] or "") if index < len(documents) else ""
        hits.append(
            SemanticHit(
                chunk_id=str(chunk_id),
                doc_type=str(metadata.get("doc_type") or ""),
                ref_id=ref_id,
                score=score,
                metadata=metadata,
                text=text_value,
            )
        )
        if len(hits) >= top_k:
            break
    return hits


def _meta_contains(raw: Any, wanted: str | None) -> bool:
    if not wanted:
        return True
    value = str(raw or "")
    if not value or "全部" in value:
        return True
    return wanted in value


def _scene_match(raw: Any, wanted: str | None) -> bool:
    if not wanted:
        return True
    value = str(raw or "").strip()
    if not value or value.lower() in {"any", "none"} or value == "通用":
        return True
    return wanted == value or wanted in value


def _policy_ref_match(raw: Any, wanted: str | None) -> bool:
    if not wanted:
        return True
    value = str(raw or "").strip()
    if not value:
        return True
    parts = {part.strip() for part in value.split("/") if part.strip()}
    return wanted in parts or wanted in value


def _gate_compatible(meta: dict[str, Any], gate_verdict: str | None) -> bool:
    script_gate = str(meta.get("gate_verdict") or "").strip()
    if gate_verdict:
        if script_gate and script_gate not in {gate_verdict, "any", "通用"}:
            return False
    else:
        if script_gate and script_gate not in {"any", "通用"}:
            return False
    # 安抚片段只用于确定性安抚拼装，不参与普通话术兜底
    if str(meta.get("comfort_role") or "").strip():
        return False
    return True


def _resolution_compatible(meta: dict[str, Any], resolution: str | None) -> bool:
    if not resolution:
        return True
    script_resolution = str(meta.get("resolution") or "").strip()
    if not script_resolution:
        return True
    return script_resolution == resolution


def search_policies(
    query: str,
    *,
    problem_type: str | None = None,
    ticket_type: str | None = None,
    top_k: int | None = None,
) -> list[SemanticHit]:
    limit = int(top_k or settings.semantic_top_k)

    def post_filter(meta: dict[str, Any]) -> bool:
        return _meta_contains(meta.get("problem_types"), problem_type) and _meta_contains(
            meta.get("ticket_types"), ticket_type
        )

    return _query(
        query,
        where={"doc_type": "policy"},
        top_k=limit,
        ref_key="policy_ref",
        post_filter=post_filter,
    )


def search_scripts(
    query: str,
    *,
    problem_type: str | None = None,
    ticket_type: str | None = None,
    gate_verdict: str | None = None,
    policy_ref: str | None = None,
    resolution: str | None = None,
    top_k: int | None = None,
) -> list[SemanticHit]:
    limit = int(top_k or settings.semantic_top_k)

    def post_filter(meta: dict[str, Any]) -> bool:
        if not _gate_compatible(meta, gate_verdict):
            return False
        if not _resolution_compatible(meta, resolution):
            return False
        if not _policy_ref_match(meta.get("policy_ref"), policy_ref):
            return False
        # 门禁话术的问题类型/工单类型通常写通用，严格过滤会误杀，仅在无门禁结论时校验
        if not gate_verdict:
            if not _scene_match(meta.get("problem_type"), problem_type):
                return False
            if not _scene_match(meta.get("ticket_type"), ticket_type):
                return False
        return True

    return _query(
        query,
        where={"doc_type": "script"},
        top_k=limit,
        ref_key="script_id",
        post_filter=post_filter,
    )


def search_products(
    query: str,
    *,
    category: str | None = None,
    top_k: int | None = None,
) -> list[SemanticHit]:
    limit = int(top_k or settings.semantic_top_k)

    def post_filter(meta: dict[str, Any]) -> bool:
        if category and str(meta.get("category") or "") != category:
            return False
        return True

    return _query(
        query,
        where={"doc_type": "product"},
        top_k=limit,
        ref_key="product_id",
        post_filter=post_filter,
    )


def _compact_text(text: str, limit: int) -> str:
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1].rstrip() + "…"


def format_policy_context(
    hits: list[SemanticHit],
    *,
    max_chars: int = 1200,
    per_hit_chars: int = 300,
) -> str:
    lines: list[str] = []
    total = 0
    for hit in hits:
        ref = str(hit.metadata.get("policy_ref") or hit.ref_id)
        line = f"- [{ref}] {_compact_text(hit.text, per_hit_chars)}"
        if lines and total + len(line) > max_chars:
            break
        lines.append(line)
        total += len(line)
    return "\n".join(lines)


__all__ = [
    "SemanticHit",
    "search_policies",
    "search_scripts",
    "search_products",
    "format_policy_context",
]


if __name__ == "__main__":
    query_text = " ".join(sys.argv[1:]) or "东西坏了想换一个"
    print("policies:")
    for item in search_policies(query_text, top_k=5):
        print(" ", item.as_dict())
    print("scripts:")
    for item in search_scripts(query_text, top_k=5):
        print(" ", item.as_dict())
    print("products:")
    for item in search_products(query_text, top_k=5):
        print(" ", item.as_dict())
