# -*- coding: utf-8 -*-
"""生成 knowledge_base/catalog.json，保持机器可读索引与 Markdown 内容一致。

用法：
    python -m app.knowledge.catalog
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import yaml

from app.knowledge.loader import KNOWLEDGE_ROOT, load_knowledge

_FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)

CATALOG_VERSION = 1


def _read_frontmatter(path: Path) -> dict[str, Any]:
    match = _FRONTMATTER_RE.match(path.read_text(encoding="utf-8"))
    if not match:
        return {}
    data = yaml.safe_load(match.group(1)) or {}
    return data if isinstance(data, dict) else {}


def build_catalog(root: Path | None = None) -> dict[str, Any]:
    base = root or KNOWLEDGE_ROOT
    data = load_knowledge(str(base))
    documents: list[dict[str, Any]] = []

    for path in sorted((base / "policies").glob("*.md")):
        fm = _read_frontmatter(path)
        rel = path.relative_to(base).as_posix()
        documents.append(
            {
                "doc_type": fm.get("doc_type", "policy"),
                "path": rel,
                "domain": fm.get("domain", ""),
                "version": str(fm.get("version", "")),
                "effective_date": str(fm.get("effective_date", "")),
                "policy_refs": [doc.policy_ref for doc in data.policies if doc.path == rel],
            }
        )

    for path in sorted((base / "scripts").glob("*.md")):
        fm = _read_frontmatter(path)
        rel = path.relative_to(base).as_posix()
        scripts = [doc for doc in data.scripts if doc.path == rel]
        documents.append(
            {
                "doc_type": fm.get("doc_type", "script"),
                "path": rel,
                "domain": fm.get("domain", ""),
                "script_ids": [doc.script_id for doc in scripts],
                "scenes": [doc.scene for doc in scripts],
            }
        )

    for path in sorted((base / "compensation").glob("*.md")):
        fm = _read_frontmatter(path)
        rel = path.relative_to(base).as_posix()
        rules = [rule for rule in data.compensation if rule.path == rel]
        documents.append(
            {
                "doc_type": fm.get("doc_type", "compensation"),
                "path": rel,
                "domain": fm.get("domain", ""),
                "rule_ids": [rule.rule_id for rule in rules],
                "statuses": [rule.status for rule in rules],
            }
        )

    for path in sorted((base / "products").glob("*.md")):
        fm = _read_frontmatter(path)
        rel = path.relative_to(base).as_posix()
        product_ids = [doc.product_id for doc in data.product_docs if doc.path == rel]
        documents.append(
            {
                "doc_type": fm.get("doc_type", "product_docs"),
                "path": rel,
                "category": fm.get("category", ""),
                "product_ids": product_ids,
            }
        )

    return {
        "version": CATALOG_VERSION,
        "effective_date": "2026-12-18",
        "principles": {
            "order_data": "实时查询 order_ops，不进入知识库",
            "product_master": "以 products / product_skus 表为准",
            "exact_lookup": ["policy_ref", "script_id", "rule_id", "product_id"],
            "semantic_recall": ["policy_text", "script_scene", "product_doc"],
        },
        "stats": {
            "policy_refs": len({doc.policy_ref for doc in data.policies}),
            "script_ids": len(data.scripts),
            "compensation_rules": len(data.compensation),
            "products": len(data.product_docs),
        },
        "documents": documents,
    }


def write_catalog(root: Path | None = None) -> Path:
    base = root or KNOWLEDGE_ROOT
    target = base / "catalog.json"
    payload = build_catalog(base)
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return target


if __name__ == "__main__":
    written = write_catalog()
    print(f"已生成 {written}")
