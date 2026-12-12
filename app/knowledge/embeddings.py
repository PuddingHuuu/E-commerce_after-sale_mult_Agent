# -*- coding: utf-8 -*-
"""向量化（embedding）适配层。

设计目标：**换模型不用改业务代码**。

提供两种实现：
1. ``HashingEmbedder``：纯标准库、离线、确定性的字级 n-gram 哈希向量。
   不是真正的语义模型，但能吃掉"用词相近"的召回，用来跑通链路和做测试。
2. ``OpenAICompatEmbedder``：任何 OpenAI 兼容的 embeddings 接口
   （阿里百炼 text-embedding-v3、智谱 embedding-3、OpenAI 等）。

通过环境变量切换，不需要改代码：

    EMBEDDING_PROVIDER=hash | openai
    EMBEDDING_API_KEY=sk-xxx
    EMBEDDING_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
    EMBEDDING_MODEL=text-embedding-v3

未配置 Key 时自动退回 hash，保证没有网络也能启动。
"""

from __future__ import annotations

import hashlib
import math
import os
import re
from pathlib import Path
from typing import Protocol, Sequence

HASH_DIM = 512
_NORMALIZE_RE = re.compile(r"[\s\W_]+", re.UNICODE)


class Embedder(Protocol):
    name: str
    dim: int

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        ...

    def embed_query(self, text: str) -> list[float]:
        ...


def _l2_normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(value * value for value in vector))
    if norm == 0:
        return vector
    return [value / norm for value in vector]


class HashingEmbedder:
    """字级 2/3-gram 哈希向量。

    中文没有空格，按字符切 n-gram 比按词切更适合本项目的中文条款文本。
    哈希冲突用 512 维缓解，够 100 来个 chunk 用。
    """

    name = "hash-ngram"
    dim = HASH_DIM

    def _grams(self, text: str) -> list[str]:
        cleaned = _NORMALIZE_RE.sub("", text.lower())
        grams: list[str] = []
        for size in (2, 3):
            grams.extend(
                cleaned[i : i + size] for i in range(max(0, len(cleaned) - size + 1))
            )
        return grams

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self.embed_query(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        vector = [0.0] * self.dim
        grams = self._grams(text)
        if not grams:
            return vector
        for gram in grams:
            digest = hashlib.blake2b(gram.encode("utf-8"), digest_size=8).digest()
            bucket = int.from_bytes(digest, "big") % self.dim
            vector[bucket] += 1.0
        return _l2_normalize(vector)


class OpenAICompatEmbedder:
    """调用任何 OpenAI 兼容的 /embeddings 接口。"""

    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str | None = None,
        batch_size: int = 16,
        timeout: float = 30.0,
    ) -> None:
        try:
            from openai import OpenAI
        except ImportError as exc:  # pragma: no cover - 依赖缺失时给出清晰提示
            raise RuntimeError(
                "未安装 openai，无法使用远程 embedding。请执行 uv sync，"
                "或设置 EMBEDDING_PROVIDER=hash 使用离线模式。"
            ) from exc

        self.name = f"openai-compat:{model}"
        self.model = model
        self.batch_size = batch_size
        self._client = OpenAI(api_key=api_key, base_url=base_url, timeout=timeout)
        # 维度在第一次调用时确定
        self.dim = 0

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self.batch_size):
            batch = list(texts[start : start + self.batch_size])
            response = self._client.embeddings.create(model=self.model, input=batch)
            ordered = sorted(response.data, key=lambda item: item.index)
            for item in ordered:
                vector = list(item.embedding)
                if not self.dim:
                    self.dim = len(vector)
                vectors.append(_l2_normalize(vector))
        return vectors

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]


def _load_dotenv_once() -> None:
    """把项目根目录的 .env 读进环境变量。

    pydantic-settings 只会把 .env 灌进 Settings 对象，不会写进 os.environ，
    而这里是用 os.getenv 读配置的，所以必须自己加载一次。
    显式传路径，避免 find_dotenv 依赖调用栈（从标准输入运行时会被断言拦住）。
    """
    try:
        from dotenv import load_dotenv
    except ImportError:  # 依赖没装时静默跳过，仍可用真实环境变量
        return
    env_path = Path(__file__).resolve().parents[2] / ".env"
    load_dotenv(dotenv_path=env_path if env_path.exists() else None)


def get_embedder() -> Embedder:
    """按环境变量选 embedder；没配 Key 就用离线哈希。"""
    _load_dotenv_once()
    provider = os.getenv("EMBEDDING_PROVIDER", "").strip().lower()
    api_key = os.getenv("EMBEDDING_API_KEY", "").strip()

    if provider == "openai" or (not provider and api_key):
        if not api_key:
            raise RuntimeError("EMBEDDING_PROVIDER=openai 但没有配置 EMBEDDING_API_KEY")
        return OpenAICompatEmbedder(
            api_key=api_key,
            model=os.getenv("EMBEDDING_MODEL", "text-embedding-v3"),
            base_url=os.getenv("EMBEDDING_BASE_URL") or None,
        )
    return HashingEmbedder()


__all__ = ["Embedder", "HashingEmbedder", "OpenAICompatEmbedder", "get_embedder"]
