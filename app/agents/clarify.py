# -*- coding: utf-8 -*-
"""澄清（待补充信息）回复统一渲染。

所有 clarify 分支都使用同一套明确指引：说明需要补充哪些信息，并指向页面
下方的“补充信息”表单，避免 LLM 自由发挥时只给模糊回复。
"""
from __future__ import annotations

from typing import Any

DEFAULT_NEEDED_INFO = "商品/订单遇到的问题、发生时间，以及期望的处理方式"
CLARIFY_SCRIPT_ID = "SCR-COM-CLARIFY-001"
CLARIFY_FORM_HINT = (
    "请在页面下方「补充信息」中填写说明并点击「提交补充信息」，系统会继续为您处理。"
)
FALLBACK_TEMPLATE = (
    "为了更准确地帮您处理，请在页面下方「补充信息」中补充说明：{needed_info}。"
    "填写后点击「提交补充信息」，系统会继续为您处理。"
)


def normalize_needed_info(value: Any) -> str:
    text = str(value or "").strip()
    if text in {"", "需补充信息", "需补充换货规格"}:
        return DEFAULT_NEEDED_INFO
    return text.rstrip("。；;，,？? ")


def build_clarify_reply(needed_info: Any, template: str | None = None) -> str:
    info = normalize_needed_info(needed_info)
    tpl = str(template or "").strip()
    if "{needed_info}" not in tpl:
        tpl = FALLBACK_TEMPLATE
    reply = tpl.replace("{needed_info}", info).strip()
    if "补充信息" not in reply or "提交" not in reply:
        reply = f"{reply.rstrip('。')}。{CLARIFY_FORM_HINT}"
    return reply


def build_clarification_payload(
    decision: dict[str, Any] | None,
    classification: dict[str, Any] | None = None,
) -> dict[str, Any]:
    decision = decision or {}
    classification = classification or {}
    return {
        "needed_info": normalize_needed_info(decision.get("reason")),
        "source": str(classification.get("ticket_type_source") or "rules"),
    }


__all__ = [
    "CLARIFY_FORM_HINT",
    "CLARIFY_SCRIPT_ID",
    "DEFAULT_NEEDED_INFO",
    "FALLBACK_TEMPLATE",
    "build_clarification_payload",
    "build_clarify_reply",
    "normalize_needed_info",
]
