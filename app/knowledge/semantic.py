# -*- coding: utf-8 -*-
"""语义检索对外接口。

给 ``app/agents/retrieval/graph.py`` 用：精确检索查不到时，走这里兜底。

用法：

    from app.knowledge.semantic import semantic_search

    hits = semantic_search("耳机有杂音", doc_types=("policy", "script"), top_k=3)
    if hits:
        state["knowledge"]["policy_fuzzy"] = hits[0]["path"]

设计约束：
1. 索引缺失时不报错，返回空列表（降级到原有精确检索）；
2. 首次调用才加载索引和 embedder，避免拖慢启动；
3. embedder 由环境变量决定，切模型不需要改这里。
"""

from __future__ import annotations

import logging
import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Sequence

from app.knowledge.chroma_store import ChromaIndex
from app.knowledge.embeddings import Embedder, get_embedder
from app.knowledge.vector_store import DEFAULT_INDEX_PATH, VectorIndex

logger = logging.getLogger(__name__)

_ENV_LOADED = False


def _ensure_env() -> None:
    """确保 .env 已读入环境变量（只读一次）。"""
    global _ENV_LOADED
    if _ENV_LOADED:
        return
    try:
        from dotenv import load_dotenv
    except ImportError:
        _ENV_LOADED = True
        return
    env_path = Path(__file__).resolve().parents[2] / ".env"
    load_dotenv(dotenv_path=env_path if env_path.exists() else None)
    _ENV_LOADED = True


def is_enabled() -> bool:
    """语义兜底总开关，默认关闭。

    由环境变量 SEMANTIC_RETRIEVAL_ENABLED 控制，取值 true/1/yes/on 时开启。
    默认关闭是为了不影响现有精确检索的既有行为，出问题能一键停用。
    """
    _ensure_env()
    return os.getenv("SEMANTIC_RETRIEVAL_ENABLED", "false").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _backend() -> str:
    _ensure_env()
    return os.getenv("VECTOR_STORE_BACKEND", "chroma").strip().lower() or "chroma"


@lru_cache(maxsize=1)
def _load_chroma_index() -> ChromaIndex | None:
    try:
        return ChromaIndex.load()
    except Exception as exc:  # noqa: BLE001 - 缺依赖/缺索引都不应拖垮主流程
        logger.warning("加载 Chroma 向量索引失败，将尝试 JSON 回退：%s", exc)
        return None


@lru_cache(maxsize=1)
def _load_json_index() -> VectorIndex | None:
    _ensure_env()
    path = Path(os.getenv("KNOWLEDGE_INDEX_PATH") or DEFAULT_INDEX_PATH)
    if not path.exists():
        logger.info("知识库 JSON 向量索引不存在，语义检索降级关闭：%s", path)
        return None
    try:
        return VectorIndex.load(path)
    except Exception as exc:  # noqa: BLE001 - 索引损坏不应拖垮主流程
        logger.warning("加载 JSON 向量索引失败，降级关闭：%s", exc)
        return None


@lru_cache(maxsize=1)
def _load_index() -> ChromaIndex | VectorIndex | None:
    """按配置加载向量索引。

    默认使用 Chroma；若 Chroma 不可用（没装依赖/没建索引），再尝试旧的 JSON 索引，
    保证部署过程可以平滑过渡，且不影响没有向量索引的环境。
    """
    backend = _backend()
    if backend in {"chroma", "chromadb"}:
        index = _load_chroma_index()
        if index is not None:
            return index
        return _load_json_index()
    if backend in {"json", "file"}:
        return _load_json_index()
    logger.warning("未知 VECTOR_STORE_BACKEND=%s，退回 JSON 索引", backend)
    return _load_json_index()


@lru_cache(maxsize=1)
def _load_embedder() -> Embedder | None:
    try:
        return get_embedder()
    except Exception as exc:  # noqa: BLE001
        logger.warning("初始化 embedder 失败，语义检索降级关闭：%s", exc)
        return None


def reload_index() -> None:
    """索引重建后清缓存，供脚本和测试使用。"""
    _load_index.cache_clear()
    _load_chroma_index.cache_clear()
    _load_json_index.cache_clear()
    _load_embedder.cache_clear()


def is_available() -> bool:
    return _load_index() is not None and _load_embedder() is not None


def semantic_search(
    query: str,
    top_k: int = 3,
    doc_types: Sequence[str] | None = None,
    meta_filter: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """按语义检索知识库，返回可直接塞进 state 的字典列表。"""
    if not query or not query.strip():
        return []
    index = _load_index()
    embedder = _load_embedder()
    if index is None or embedder is None:
        return []

    # 索引和当前 embedder 不一致时（例如换了模型没重建），直接放弃，避免脏结果
    if index.embedder_name and index.embedder_name != embedder.name:
        logger.warning(
            "索引由 %s 构建，当前 embedder 是 %s，请重建索引", index.embedder_name, embedder.name
        )
        return []

    hits = index.search_text(
        embedder, query, top_k=top_k, doc_types=doc_types, meta_filter=meta_filter
    )
    return [hit.to_dict() for hit in hits]


__all__ = ["semantic_search", "is_available", "is_enabled", "reload_index"]
