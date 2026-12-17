#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""构建知识库向量索引。

用法：
    python scripts/build_knowledge_index.py            # 只构建
    python scripts/build_knowledge_index.py --demo     # 构建 + 跑几条样例检索

为什么这里要绕过 app.knowledge 的包初始化：
    包 __init__ 会拉起 retriever → loader → 依赖 pyyaml / langgraph 等运行时依赖，
    而构建索引只需要 chunking / embeddings / vector_store 三个纯标准库模块。
    这样即使环境没装全（还没跑 uv sync），索引也能先建出来。
"""

from __future__ import annotations

import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# 用空壳模块占位，跳过 app/knowledge/__init__.py 里的重依赖链
_placeholder = types.ModuleType("app.knowledge")
_placeholder.__path__ = [str(ROOT / "app" / "knowledge")]
sys.modules["app.knowledge"] = _placeholder

from app.knowledge.chunking import build_chunks, chunk_stats  # noqa: E402
from app.knowledge.embeddings import get_embedder  # noqa: E402
from app.knowledge.vector_store import VectorIndex  # noqa: E402

DEMO_QUERIES = [
    ("耳机有杂音，用了还不到一周", ("policy", "script")),
    ("东西我不想要了，能退吗", ("policy", "script")),
    ("快递三天没更新了，是不是丢了", ("policy", "script")),
    ("收到的杯子碎了", ("policy", "compensation")),
    ("发票开错了，要重开", ("policy", "script")),
]


def build(demo: bool = False) -> VectorIndex:
    chunks = build_chunks()
    if not chunks:
        raise SystemExit("没有切到任何 chunk，检查 knowledge_base 目录")

    embedder = get_embedder()
    print(f"切片完成：{len(chunks)} 个 chunk")
    print(f"分类统计：{chunk_stats(chunks)}")

    index = VectorIndex.build(embedder, chunks)
    print(f"向量化：{embedder.name} (dim={index.dim})")
    path = index.save()
    print(f"索引已保存：{path}  大小 {path.stat().st_size / 1024:.1f} KB")

    if demo:
        print("\n—— 样例检索 ——")
        for query, types_ in DEMO_QUERIES:
            hits = index.search_text(embedder, query, top_k=3, doc_types=types_)
            print(f"\n查询：{query}")
            for rank, hit in enumerate(hits, 1):
                ref = hit.chunk.meta.get("policy_ref") or hit.chunk.meta.get("script_id") or "-"
                print(
                    f"  {rank}. [{hit.score:.3f}] {hit.chunk.doc_type:12s} "
                    f"{hit.chunk.title[:18]:20s} ref={ref}"
                )
    return index


if __name__ == "__main__":
    build(demo="--demo" in sys.argv)
