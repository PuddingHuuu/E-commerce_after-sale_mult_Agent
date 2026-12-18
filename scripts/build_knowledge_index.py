#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""构建知识库向量索引。

用法：
    python scripts/build_knowledge_index.py                 # 按 VECTOR_STORE_BACKEND 构建（默认 chroma）
    python scripts/build_knowledge_index.py --backend chroma
    python scripts/build_knowledge_index.py --backend json
    python scripts/build_knowledge_index.py --backend both --demo

为什么这里要绕过 app.knowledge 的包初始化：
    包 __init__ 会拉起 retriever → loader → 依赖 pyyaml / langgraph 等运行时依赖，
    而构建索引只需要 chunking / embeddings / vector_store / chroma_store 等轻量模块。
    这样即使环境没装全（还没跑 uv sync），JSON 索引也能先建出来。
"""

from __future__ import annotations

import argparse
import os
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
try:
    from dotenv import load_dotenv

    load_dotenv(dotenv_path=ROOT / ".env")
except ImportError:
    pass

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


def _demo(index, embedder):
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


def build(backend: str, demo: bool = False):
    chunks = build_chunks()
    if not chunks:
        raise SystemExit("没有切到任何 chunk，检查 knowledge_base 目录")

    embedder = get_embedder()
    print(f"切片完成：{len(chunks)} 个 chunk")
    print(f"分类统计：{chunk_stats(chunks)}")
    print(f"后端：{backend} ｜ embedder：{embedder.name}")

    indexes = {}
    if backend in {"chroma", "both"}:
        try:
            from app.knowledge.chroma_store import ChromaIndex
        except ImportError as exc:  # pragma: no cover
            raise SystemExit("未安装 chromadb，请先执行 uv sync；或使用 --backend json") from exc
        chroma_index = ChromaIndex.build(embedder, chunks)
        indexes["chroma"] = chroma_index
        print(
            f"Chroma 索引已保存：{chroma_index.persist_dir}  "
            f"collection={chroma_index.collection.name} dim={chroma_index.dim}"
        )

    if backend in {"json", "both"}:
        json_index = VectorIndex.build(embedder, chunks)
        path = json_index.save()
        indexes["json"] = json_index
        print(f"JSON 索引已保存：{path}  大小 {path.stat().st_size / 1024:.1f} KB  dim={json_index.dim}")

    if demo:
        # 默认用 Chroma（如果构建了），否则用 JSON
        index = indexes.get("chroma") or indexes.get("json")
        if index is not None:
            _demo(index, embedder)
    return indexes


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--backend",
        choices=("chroma", "json", "both"),
        default=os.getenv("VECTOR_STORE_BACKEND", "chroma").strip().lower() or "chroma",
        help="向量索引后端，默认读取 VECTOR_STORE_BACKEND，未配置时使用 chroma",
    )
    parser.add_argument("--demo", action="store_true", help="构建后跑几条样例检索")
    args = parser.parse_args()
    if args.backend not in {"chroma", "json", "both"}:
        parser.error("--backend 只能是 chroma / json / both")
    build(args.backend, demo=args.demo)


if __name__ == "__main__":
    main()
