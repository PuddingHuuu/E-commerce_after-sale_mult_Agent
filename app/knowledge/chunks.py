# -*- coding: utf-8 -*-
"""把知识库 Markdown 切成可向量化的 Chunk。

每个 Chunk 都带稳定业务 ID（policy:: / script:: / product:: / product_category::），
metadata 可直接写入 Chroma；chunk_id 是回权威层精确取全文的唯一凭据。
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from app.knowledge.loader import KNOWLEDGE_ROOT, KnowledgeData, load_knowledge

_FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)
_CATEGORY_SECTION_RE = re.compile(
    r"^## 类目售后说明\s*$(.*?)(?=^## |\Z)", re.DOTALL | re.MULTILINE
)


@dataclass(frozen=True)
class KnowledgeChunk:
    chunk_id: str
    doc_type: str
    ref_id: str
    text: str
    metadata: dict[str, Any] = field(default_factory=dict)
    content_hash: str = ""

    def chroma_metadata(self) -> dict[str, Any]:
        data = {
            key: value
            for key, value in self.metadata.items()
            if value is not None and value != ""
        }
        data["content_hash"] = self.content_hash
        return data


def _clean(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _hash_chunk(chunk_id: str, text: str, metadata: dict[str, Any]) -> str:
    payload = json.dumps(
        {"chunk_id": chunk_id, "text": text, "metadata": metadata},
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()

def _build_chunk(chunk_id: str, doc_type: str, ref_id: str, text: str, metadata: dict[str, Any]) -> KnowledgeChunk:
    digest = _hash_chunk(chunk_id, text, metadata)
    return KnowledgeChunk(
        chunk_id=chunk_id,
        doc_type=doc_type,
        ref_id=str(ref_id),
        text=text,
        metadata={"doc_type": doc_type, "ref_id": str(ref_id), **metadata},
        content_hash=digest,
    )


def _policy_chunks(data: KnowledgeData) -> list[KnowledgeChunk]:
    chunks: list[KnowledgeChunk] = []
    for doc in data.policies:
        meta = doc.metadata
        text = "\n".join(
            part
            for part in (
                f"政策条款：{doc.policy_ref}",
                f"标题：{doc.title}",
                f"问题类型：{meta.get('problem_types') or '全部'}",
                f"适用工单：{meta.get('ticket_types') or ''}",
                doc.body.strip(),
            )
            if part
        )
        metadata = {
            "policy_ref": doc.policy_ref,
            "problem_types": str(meta.get("problem_types") or ""),
            "ticket_types": str(meta.get("ticket_types") or ""),
            "path": doc.path,
        }
        chunks.append(
            _build_chunk(f"policy::{doc.policy_ref}", "policy", doc.policy_ref, text, metadata)
        )
    return chunks


def _script_chunks(data: KnowledgeData) -> list[KnowledgeChunk]:
    chunks: list[KnowledgeChunk] = []
    for script in data.scripts:
        meta = script.metadata
        scene_parts = [part.strip() for part in script.scene.split("/")]
        scene_desc = _clean(meta.get("scene_desc"))
        user_phrases = _clean(meta.get("user_phrases"))
        tone = _clean(meta.get("tone"))
        text_lines = [
            f"话术场景：{script.title}",
            f"场景：{script.scene}",
        ]
        if scene_desc:
            text_lines.append(f"适用场景：{scene_desc}")
        if user_phrases:
            text_lines.append(f"用户常见说法：{user_phrases}")
        if tone:
            text_lines.append(f"语气：{tone}")
        metadata: dict[str, Any] = {
            "script_id": script.script_id,
            "scene": script.scene,
            "problem_type": scene_parts[0] if len(scene_parts) > 0 else "",
            "ticket_type": scene_parts[1] if len(scene_parts) > 1 else "",
            "stage": scene_parts[2] if len(scene_parts) > 2 else "",
            "policy_ref": _clean(meta.get("policy_ref")),
            "gate_verdict": _clean(meta.get("gate_verdict")),
            "resolution": _clean(meta.get("resolution")),
            "comfort_role": _clean(meta.get("comfort_role")),
            "path": script.path,
        }
        chunks.append(
            _build_chunk(
                f"script::{script.script_id}",
                "script",
                script.script_id,
                "\n".join(text_lines),
                metadata,
            )
        )
    return chunks


def _product_chunks(data: KnowledgeData) -> list[KnowledgeChunk]:
    chunks: list[KnowledgeChunk] = []
    for doc in data.product_docs:
        metadata = {
            "product_id": int(doc.product_id),
            "category": _clean(doc.metadata.get("category")),
            "path": doc.path,
        }
        text = f"商品：{doc.title}\n{doc.body.strip()}"
        chunks.append(
            _build_chunk(f"product::{doc.product_id}", "product", str(doc.product_id), text, metadata)
        )
    return chunks


def _product_category_chunks(root: Path) -> list[KnowledgeChunk]:
    chunks: list[KnowledgeChunk] = []
    for path in sorted((root / "products").glob("*.md")):
        if path.name == "README.md":
            continue
        text = path.read_text(encoding="utf-8")
        match = _FRONTMATTER_RE.match(text)
        front = yaml.safe_load(match.group(1)) if match else {}
        if not isinstance(front, dict):
            front = {}
        category = _clean(front.get("category"))
        if not category:
            continue
        body = text[match.end():] if match else text
        section = _CATEGORY_SECTION_RE.search(body)
        if not section:
            continue
        note = section.group(1).strip()
        rel = path.relative_to(root).as_posix()
        metadata = {"category": category, "path": rel}
        chunks.append(
            _build_chunk(
                f"product_category::{category}",
                "product_category",
                category,
                f"类目：{category}\n售后说明：\n{note}",
                metadata,
            )
        )
    return chunks


def build_chunks(
    data: KnowledgeData | None = None,
    *,
    root: Path | None = None,
) -> list[KnowledgeChunk]:
    base = root or KNOWLEDGE_ROOT
    knowledge = data or load_knowledge(str(base) if root else None)
    chunks: list[KnowledgeChunk] = []
    chunks.extend(_policy_chunks(knowledge))
    chunks.extend(_script_chunks(knowledge))
    chunks.extend(_product_chunks(knowledge))
    chunks.extend(_product_category_chunks(base))
    return chunks


__all__ = ["KnowledgeChunk", "build_chunks"]
