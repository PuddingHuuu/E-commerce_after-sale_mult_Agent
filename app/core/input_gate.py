# -*- coding: utf-8 -*-
"""工单提交输入门禁（分类器之前的确定性校验）。

乱码检测逻辑统一从这里提供：建单与补充信息入口用它直接拦截明显无效输入，
分类器规则兜底复用同一个函数，避免两处维护不同规则。
"""
from __future__ import annotations

import re
from dataclasses import dataclass

GIBBERISH_KEYBOARD_PATTERNS = (
    "asdf",
    "qwer",
    "zxcv",
    "hjkl",
    "uiop",
    "123456",
)

_CLARIFY_PREFIX_RE = re.compile(r"用户补充[（(]\d+[）)]：")
_WHITESPACE_RE = re.compile(r"\s+")
_MEANINGFUL_RE = re.compile(r"[一-鿿A-Za-z0-9]")
_CHINESE_RE = re.compile(r"[一-鿿]")

EMPTY_MESSAGE = "请至少用 2 个字描述您遇到的售后问题"
GIBBERISH_MESSAGE = (
    "提交内容似乎包含乱码或无效字符，请重新填写具体售后问题，"
    "例如商品问题、发生时间和期望处理方式"
)

COMPLAINT_HINTS = (
    "投诉",
    "态度",
    "太差",
    "不满意",
    "不太满意",
    "差评",
    "气死",
    "什么破",
    "破玩意",
    "垃圾",
    "敷衍",
    "冷漠",
    "不理人",
    "没人管",
    "推脱",
    "甩锅",
    "恶心",
    "失望",
    "无语",
    "生气",
    "恼火",
    "坑人",
    "骗人",
    "骗子",
    "太烂",
    "什么服务",
    "什么态度",
    "不负责",
    "傻逼",
    "傻b",
    "煞笔",
    "妈的",
    "他妈",
    "tmd",
    "草泥马",
    "cnm",
    "废物",
    "滚蛋",
    "混蛋",
    "王八蛋",
    "有病",
    "神经病",
    "受不了",
    "服了",
    "道歉",
)


@dataclass(frozen=True)
class SubmissionCheck:
    allowed: bool
    code: str | None = None
    message: str | None = None


def looks_like_gibberish(text: str) -> bool:
    """规则层的明显乱码检测：只拦明显无意义文本，普通短句交给分类器继续处理。"""
    cleaned = _CLARIFY_PREFIX_RE.sub(" ", text or "")
    compact = _WHITESPACE_RE.sub("", cleaned)
    if not compact:
        return True
    meaningful = _MEANINGFUL_RE.findall(compact)
    if not meaningful:
        return True
    if len(meaningful) / len(compact) < 0.5:
        return True
    if len(compact) >= 4 and len(set(compact)) / len(compact) <= 0.35:
        return True
    lowered = compact.lower()
    if (
        len(compact) >= 4
        and not _CHINESE_RE.search(compact)
        and any(pattern in lowered for pattern in GIBBERISH_KEYBOARD_PATTERNS)
    ):
        return True
    return False


def looks_like_complaint(text: str) -> bool:
    """是否包含不满/投诉/辱骂信号（用于放行纯情绪输入，不当作乱码拦截）。"""
    lowered = str(text or "").lower()
    return any(hint.lower() in lowered for hint in COMPLAINT_HINTS)


def check_submission(
    description: str | None,
    expected_resolution: str | None = None,
) -> SubmissionCheck:
    """校验建单/补充信息文本；不通过时返回可供买家直接理解的提示。"""
    text = str(description or "").strip()
    if len(_WHITESPACE_RE.sub("", text)) < 2:
        return SubmissionCheck(allowed=False, code="empty", message=EMPTY_MESSAGE)
    combined = f"{text} {str(expected_resolution or '').strip()}".strip()
    if looks_like_gibberish(combined) and not looks_like_complaint(text):
        return SubmissionCheck(allowed=False, code="gibberish", message=GIBBERISH_MESSAGE)
    return SubmissionCheck(allowed=True)


__all__ = [
    "COMPLAINT_HINTS",
    "EMPTY_MESSAGE",
    "GIBBERISH_KEYBOARD_PATTERNS",
    "GIBBERISH_MESSAGE",
    "SubmissionCheck",
    "check_submission",
    "looks_like_complaint",
    "looks_like_gibberish",
]
