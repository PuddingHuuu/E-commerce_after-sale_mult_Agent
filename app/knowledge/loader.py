# -*- coding: utf-8 -*-
"""加载 knowledge_base 下的 Markdown 条款。

当前只加载到内存并做精确/关键词检索；后续向量检索应在此之上替换 retriever，
不要改变本模块的数据结构。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.knowledge.models import CompensationRule, PolicyDoc, ProductDoc, ScriptDoc

KNOWLEDGE_ROOT = Path(__file__).resolve().parents[2] / "knowledge_base"

_FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)
_H2_RE = re.compile(r"^## (.+?)\s*$", re.MULTILINE)
_H3_RE = re.compile(r"^### (.+?)\s*$", re.MULTILINE)
_META_LINE_RE = re.compile(r"^- ([A-Za-z_]+):\s*(.*)$", re.MULTILINE)
_TEMPLATE_RE = re.compile(r"\*\*模板\*\*\s*\n+```(?:text)?\s*\n(.*?)```", re.DOTALL)
_YAML_BLOCK_RE = re.compile(r"```yaml\s*\n(.*?)```", re.DOTALL)


def _split_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    match = _FRONTMATTER_RE.match(text)
    if not match:
        return {}, text
    data = yaml.safe_load(match.group(1)) or {}
    return (data if isinstance(data, dict) else {}), text[match.end():]


def _split_sections(text: str, pattern: re.Pattern[str]) -> list[tuple[str, str]]:
    matches = list(pattern.finditer(text))
    sections: list[tuple[str, str]] = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        sections.append((match.group(1).strip(), text[match.end():end]))
    return sections


def _parse_meta(body: str) -> dict[str, str]:
    return {match.group(1).strip(): match.group(2).strip() for match in _META_LINE_RE.finditer(body)}


def _load_policies(root: Path) -> list[PolicyDoc]:
    docs: list[PolicyDoc] = []
    for path in sorted((root / "policies").glob("*.md")):
        _, body = _split_frontmatter(path.read_text(encoding="utf-8"))
        for title, section in _split_sections(body, _H2_RE):
            meta = _parse_meta(section)
            policy_ref = meta.get("policy_ref")
            if not policy_ref:
                continue
            docs.append(
                PolicyDoc(
                    policy_ref=policy_ref,
                    title=title,
                    body=section.strip(),
                    path=path.relative_to(root).as_posix(),
                    metadata=meta,
                )
            )
    return docs


def _load_scripts(root: Path) -> list[ScriptDoc]:
    docs: list[ScriptDoc] = []
    for path in sorted((root / "scripts").glob("*.md")):
        _, body = _split_frontmatter(path.read_text(encoding="utf-8"))
        for title, section in _split_sections(body, _H2_RE):
            meta = _parse_meta(section)
            script_id = meta.get("script_id")
            if not script_id:
                continue
            template_match = _TEMPLATE_RE.search(section)
            template = template_match.group(1).strip() if template_match else ""
            docs.append(
                ScriptDoc(
                    script_id=script_id,
                    title=title,
                    scene=meta.get("scene", ""),
                    template=template,
                    body=section.strip(),
                    path=path.relative_to(root).as_posix(),
                    metadata=meta,
                )
            )
    return docs


def _load_compensation(root: Path) -> list[CompensationRule]:
    docs: list[CompensationRule] = []
    for path in sorted((root / "compensation").glob("*.md")):
        text = path.read_text(encoding="utf-8")
        for block in _YAML_BLOCK_RE.findall(text):
            data = yaml.safe_load(block)
            if not isinstance(data, dict) or not data.get("rule_id"):
                continue
            docs.append(
                CompensationRule(
                    rule_id=str(data["rule_id"]),
                    scene=str(data.get("scene", "")),
                    status=str(data.get("status", "active")),
                    data=data,
                    path=path.relative_to(root).as_posix(),
                )
            )
    return docs


def _load_product_docs(root: Path) -> list[ProductDoc]:
    docs: list[ProductDoc] = []
    for path in sorted((root / "products").glob("*.md")):
        if path.name == "README.md":
            continue
        _, body = _split_frontmatter(path.read_text(encoding="utf-8"))
        for title, section in _split_sections(body, _H3_RE):
            meta = _parse_meta(section)
            product_id = meta.get("product_id")
            if not product_id:
                continue
            try:
                pid = int(product_id)
            except ValueError:
                continue
            docs.append(
                ProductDoc(
                    product_id=pid,
                    title=title,
                    body=section.strip(),
                    path=path.relative_to(root).as_posix(),
                    metadata=meta,
                )
            )
    return docs


@dataclass
class KnowledgeData:
    policies: list[PolicyDoc] = field(default_factory=list)
    scripts: list[ScriptDoc] = field(default_factory=list)
    compensation: list[CompensationRule] = field(default_factory=list)
    product_docs: list[ProductDoc] = field(default_factory=list)

    @property
    def policy_index(self) -> dict[str, PolicyDoc]:
        return {doc.policy_ref: doc for doc in self.policies}

    @property
    def product_index(self) -> dict[int, list[ProductDoc]]:
        index: dict[int, list[ProductDoc]] = {}
        for doc in self.product_docs:
            index.setdefault(doc.product_id, []).append(doc)
        return index


@lru_cache(maxsize=1)
def load_knowledge(root: str | None = None) -> KnowledgeData:
    base = Path(root) if root else KNOWLEDGE_ROOT
    return KnowledgeData(
        policies=_load_policies(base),
        scripts=_load_scripts(base),
        compensation=_load_compensation(base),
        product_docs=_load_product_docs(base),
    )


def clear_knowledge_cache() -> None:
    load_knowledge.cache_clear()


__all__ = ["KNOWLEDGE_ROOT", "KnowledgeData", "load_knowledge", "clear_knowledge_cache"]
