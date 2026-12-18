# -*- coding: utf-8 -*-
"""索引构建 CLI 入口（实现位于 app.knowledge.indexer）。

    python -m app.knowledge.index [--rebuild] [--dry-run]
"""
from __future__ import annotations

from app.knowledge.indexer import (
    INDEX_SCHEMA_VERSION,
    collection_metadata,
    get_collection,
    main,
    rebuild_index,
)

if __name__ == "__main__":
    raise SystemExit(main())

__all__ = [
    "INDEX_SCHEMA_VERSION",
    "collection_metadata",
    "get_collection",
    "rebuild_index",
    "main",
]
