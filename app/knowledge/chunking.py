# -*- coding: utf-8 -*-
"""知识库切片（chunking）。

把 knowledge_base/ 下的 markdown 切成可检索的最小单元：
    一个 H2 小节 = 一个 chunk

每个 chunk 带完整元数据（doc_type / policy_ref / script_id / rule_id ...），
这样检索结果能回链到具体条款，符合 knowledge_base/README.md 的约定。

只依赖标准库，不引入 pyyaml：
知识库的 frontmatter 和元数据都是扁平的 `key: value`，用逐行解析就够了。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

KB_ROOT = Path(__file__).resolve().parents[2] / "knowledge_base"

# 参与切片的目录；products/ 是类目文档，同样按 H2 切
SCAN_DIRS = ("policies", "scripts", "compensation", "products")

# 一个 chunk 的正文最长保留多少字符（太长的段落会稀释向量）
MAX_BODY_CHARS = 1200

_FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.S)
_SECTION_RE = re.compile(r"^##\s+(.+?)\s*$", re.M)
_BULLET_META_RE = re.compile(r"^-\s*([a-z_]+)\s*:\s*(.+?)\s*$", re.M)
_YAML_FENCE_RE = re.compile(r"```ya?ml\s*\n(.*?)```", re.S)


@dataclass
class Chunk:
    """一个可检索单元。"""

    chunk_id: str
    doc_type: str
    title: str
    text: str
    path: str
    domain: str = ""
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "doc_type": self.doc_type,
            "title": self.title,
            "text": self.text,
            "path": self.path,
            "domain": self.domain,
            "meta": self.meta,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Chunk":
        return cls(
            chunk_id=raw["chunk_id"],
            doc_type=raw["doc_type"],
            title=raw["title"],
            text=raw["text"],
            path=raw["path"],
            domain=raw.get("domain", ""),
            meta=raw.get("meta") or {},
        )


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """拆出 `--- ... ---` 之间的扁平键值对。"""
    match = _FRONTMATTER_RE.match(text)
    if not match:
        return {}, text
    meta: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" not in line or line.strip().startswith("#"):
            continue
        key, _, value = line.partition(":")
        meta[key.strip()] = value.strip().strip('"').strip("'")
    return meta, text[match.end():]


def extract_meta(section_body: str) -> dict[str, str]:
    """从正文里抠元数据，两种写法都支持：

    1. 政策/话术：开头的 `- key: value` 列表
    2. 赔付规则：```yaml 代码块
    """
    meta: dict[str, str] = {}
    for fence in _YAML_FENCE_RE.findall(section_body):
        for line in fence.splitlines():
            if ":" not in line or line.startswith((" ", "\t", "-", "#")):
                continue
            key, _, value = line.partition(":")
            key = key.strip()
            if key and key not in meta:
                meta[key] = value.strip()
    for key, value in _BULLET_META_RE.findall(section_body):
        meta.setdefault(key, value)
    return meta


def split_sections(body: str) -> list[tuple[str, str]]:
    """按 `## ` 切小节，返回 [(标题, 正文)]；第一个 H2 之前的内容丢弃。"""
    positions = [(m.start(), m.group(1)) for m in _SECTION_RE.finditer(body)]
    if not positions:
        return []
    sections: list[tuple[str, str]] = []
    for index, (start, title) in enumerate(positions):
        end = positions[index + 1][0] if index + 1 < len(positions) else len(body)
        content = body[start:end]
        # 去掉标题行本身
        content = content.split("\n", 1)[1] if "\n" in content else ""
        sections.append((title, content.strip()))
    return sections


def _clean(text: str) -> str:
    """压缩空行、去掉代码块围栏，避免把 markdown 符号喂给向量。"""
    text = re.sub(r"```[a-zA-Z]*", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def build_chunks(kb_root: Path | None = None) -> list[Chunk]:
    """扫描知识库，产出全部 chunk。"""
    root = kb_root or KB_ROOT
    chunks: list[Chunk] = []

    for dir_name in SCAN_DIRS:
        directory = root / dir_name
        if not directory.is_dir():
            continue
        for md_path in sorted(directory.rglob("*.md")):
            raw = md_path.read_text(encoding="utf-8")
            front, body = parse_frontmatter(raw)
            doc_type = front.get("doc_type") or dir_name.rstrip("s")
            domain = front.get("domain", "")
            rel_path = md_path.relative_to(root).as_posix()

            for title, content in split_sections(body):
                if not content.strip():
                    continue
                meta = extract_meta(content)
                # 正文 = 标题 + 干净内容；标题进向量能显著提升召回
                text = _clean(f"{title}\n{content}")[:MAX_BODY_CHARS]
                chunk_id = f"{rel_path}#{title}"
                chunks.append(
                    Chunk(
                        chunk_id=chunk_id,
                        doc_type=doc_type,
                        title=title,
                        text=text,
                        path=f"knowledge_base/{rel_path}",
                        domain=meta.get("domain") or domain,
                        meta=meta,
                    )
                )
    return chunks


def chunk_stats(chunks: Iterable[Chunk]) -> dict[str, int]:
    stats: dict[str, int] = {}
    for chunk in chunks:
        stats[chunk.doc_type] = stats.get(chunk.doc_type, 0) + 1
    return stats
