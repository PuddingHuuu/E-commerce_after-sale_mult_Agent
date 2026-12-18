#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""知识库检索准确率评测。

用法：
    python scripts/eval_knowledge_retrieval.py
    python scripts/eval_knowledge_retrieval.py --baseline-hash
    python scripts/eval_knowledge_retrieval.py --backend chroma
    python scripts/eval_knowledge_retrieval.py --backend json

判定标准：**按 policy_ref / script_id 精确命中**。
Top-K 里出现期望的条款编号才算命中，比"关键词出现"严格得多，
能真实反映检索质量，也不受文案改写影响。
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.knowledge.chunking import build_chunks  # noqa: E402
from app.knowledge.embeddings import HashingEmbedder, get_embedder  # noqa: E402
from app.knowledge.vector_store import VectorIndex  # noqa: E402

# (用户原话, 期望命中的条款编号集合)
CASES: list[tuple[str, set[str]]] = [
    ("耳机有杂音，用了一个星期", {"15天质量问题换货", "保修规则"}),
    ("东西我不想要了，能退吗", {"7天无理由", "超过7天无理由"}),
    ("快递三天没更新了，是不是丢了", {"物流停滞", "物流跟进"}),
    ("收到的杯子碎了", {"破损·严重"}),
    ("发票开错了，要重开", {"发票规则"}),
    ("尺码不合适，想换大一码", {"7天无理由", "SCR-RET-EXCHANGE-001"}),
    ("少发了一件，只收到一个", {"发错货→优先补发", "发错货→退货退款"}),
    ("还没发货，我要退款", {"未发货退款", "货已发出"}),
    ("超过七天了还能退吗", {"超过7天无理由", "7天无理由"}),
    ("还在保修期内，东西坏了", {"保修规则", "15天质量问题换货"}),
    ("我还没付款，不想要了", {"未付款取消"}),
    ("能不能快点发货", {"催发货"}),
]

DOC_TYPES = ("policy", "script", "compensation")


def _refs_of(hit) -> set[str]:
    meta = hit.chunk.meta
    return {value for value in (meta.get("policy_ref"), meta.get("script_id")) if value}


def evaluate(index, embedder, label: str) -> None:
    print(f"\n===== {label} =====")
    hit1 = hit3 = 0
    for query, expected in CASES:
        hits = index.search_text(embedder, query, top_k=3, doc_types=DOC_TYPES)
        refs = [_refs_of(hit) for hit in hits]

        top1 = bool(refs) and bool(refs[0] & expected)
        any3 = any(ref & expected for ref in refs)
        hit1 += int(top1)
        hit3 += int(any3)

        mark = "✅" if top1 else ("🟡" if any3 else "❌")
        top_ref = next(iter(refs[0]), "-") if refs else "-"
        print(f"{mark} {query[:18]:20s} → {top_ref[:22]}")

    total = len(CASES)
    print(
        f"\n{label}\n  hit@1 = {hit1}/{total} ({hit1 / total:.0%})"
        f"   hit@3 = {hit3}/{total} ({hit3 / total:.0%})"
    )


def _build_chroma(embedder, chunks):
    from app.knowledge.chroma_store import ChromaIndex

    tmp_dir = Path(__file__).resolve().parent / ".tmp_eval_chroma"
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir, ignore_errors=True)
    try:
        return ChromaIndex.build(embedder, chunks, persist_dir=tmp_dir), tmp_dir
    except Exception:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend", choices=("json", "chroma"), default="json")
    parser.add_argument("--baseline-hash", action="store_true")
    args = parser.parse_args()

    chunks = build_chunks()
    print(f"知识库：{len(chunks)} 个 chunk，评测集 {len(CASES)} 条，backend={args.backend}")

    embedder = HashingEmbedder() if args.baseline_hash else get_embedder()
    label = "离线哈希（基线）" if args.baseline_hash else f"当前配置（{embedder.name}）"

    if args.backend == "chroma":
        index, temp_dir = _build_chroma(embedder, chunks)
        try:
            evaluate(index, embedder, label + " · Chroma")
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)
    else:
        evaluate(VectorIndex.build(embedder, chunks), embedder, label)


if __name__ == "__main__":
    main()
