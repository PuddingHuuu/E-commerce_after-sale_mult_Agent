# -*- coding: utf-8 -*-
"""ChromaDB 连接封装。

远端 ChromaDB 通过 Tailscale 内网暴露（与 MySQL 相同方式），连接参数来自
`.env` 的 CHROMA_* 配置。直接运行本模块可做连通性自检：

    python -m app.knowledge.vector_store
"""
from __future__ import annotations

from functools import lru_cache
from typing import Any

import chromadb
from chromadb.api import ClientAPI

from app.core.config import settings


def _auth_headers() -> dict[str, str] | None:
    token = settings.chroma_token.strip()
    if not token:
        return None
    return {"Authorization": f"Bearer {token}"}


@lru_cache(maxsize=1)
def get_chroma_client() -> ClientAPI:
    """返回缓存的 ChromaDB HTTP 客户端；未启用时抛出 RuntimeError。"""
    if not settings.chroma_enabled:
        raise RuntimeError("ChromaDB 未启用，请在 .env 设置 CHROMA_ENABLED=true")
    return chromadb.HttpClient(
        host=settings.chroma_host,
        port=settings.chroma_port,
        ssl=settings.chroma_ssl,
        headers=_auth_headers(),
    )


def ping_chroma() -> dict[str, Any]:
    """检查远端 ChromaDB 是否可达，返回心跳与集合列表。"""
    client = get_chroma_client()
    return {
        "heartbeat": client.heartbeat(),
        "collections": [collection.name for collection in client.list_collections()],
    }


if __name__ == "__main__":
    print(ping_chroma())
