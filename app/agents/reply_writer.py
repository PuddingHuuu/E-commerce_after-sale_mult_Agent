# -*- coding: utf-8 -*-
"""回复生成 Agent。

职责边界：只负责把「已经定好的处置结论」写成客服话术，不改变结论。
  - 有 LLM_API_KEY 时调用模型
  - 没有或失败时用模板兜底，保证流程不断
"""
from __future__ import annotations

import time
from typing import Any

from app.agents.clarify import (
    CLARIFY_SCRIPT_ID,
    build_clarify_reply,
)
from app.agents.llm_client import llm_client
from app.core.constants import TICKET_TYPE_LABELS

SYSTEM_PROMPT = """你是电商平台的售后客服，正在给买家写一条回复。

硬性要求：
1. 结论已经定好，你只能按给定结论表述，不得改变处置方式、金额、时限和运费归属。
2. 不得承诺结论之外的任何补偿，不得暗示可以破例。
3. 结构自然：先回应情绪 → 再说明核实到的订单事实 → 最后说明处理方案与后续安排。像真人客服打字，用自然口语，可以结合用户原话里的具体问题回应，不要机械套用模板句式，也不要复述政策条文。
4. 本平台没有即时对话输入框，用户无法“回复确认”。禁止出现“请确认”“是否确认”“回复后为您操作”这类需要用户回话的表述。只有系统会直接执行的取消订单类处置可以用完成时（如“已为您取消订单”）；其他处置仍处于方案确认、人工审核或商家确认阶段，只能说明将如何处理，禁止声称已经退款、退货、换货、维修、已通知仓库、已联系承运商，禁止使用“已为您登记”“已为您安排”等完成时表述，也不得编造结论之外的金额、时限或补偿。
5. 语气亲切自然但不谄媚，控制在 180 字以内，可以写成 1~2 句自然段，不要分点罗列。
6. 如果结论是拒绝，要用“很抱歉”“按平台规则”这类说法，并给出可行的替代方案。
7. 根据用户情绪调整开头和语气：愤怒时先共情致歉、不辩解；焦急时先安抚等待情绪并给明确时限；平静时简洁直接。

只输出 JSON：{"reply": "回复正文"}
"""

STYLE_HINTS = {
    "angry": "用户比较生气：先真诚共情致歉、不辩解，再说明处理方案。",
    "anxious": "用户着急等待：先回应等待感受，再给出明确处理时限。",
    "calm": "用户情绪平稳：简洁直接说明核实事实和方案，语气自然。",
}

FREIGHT_TEXT = {
    "merchant": "运费由我们承担",
    "buyer": "退回运费需要您承担",
    "insurance": "您有运费险，退回运费可由运费险赔付",
    "none": "",
}

OPENERS = {
    "angry": "非常抱歉给您带来了不好的体验，",
    "anxious": "让您久等了，非常抱歉，",
    "calm": "",
}


def _facts_line(facts: dict[str, Any]) -> str:
    parts: list[str] = []
    days = facts.get("days_since_sign")
    if days is not None:
        parts.append(f"签收第 {days} 天")
    products = facts.get("product_names") or []
    if products:
        parts.append(f"商品是「{products[0]}」")
    if facts.get("category") and facts["category"] != "普通":
        parts.append(f"属于{facts['category']}类商品")
    return "，".join(parts)


def _template_reply(problem: dict[str, Any], facts: dict[str, Any], decision: dict[str, Any]) -> str:
    label = TICKET_TYPE_LABELS.get(decision["ticket_type"], "售后处理")
    freight = FREIGHT_TEXT.get(decision.get("freight_payer", "none"), "")
    facts_text = _facts_line(facts)
    sla = decision.get("sla_hours") or 48

    if decision["ticket_type"] == "reject":
        body = f"按平台售后规则，这种情况暂时无法受理（{decision.get('reason') or '不符合售后条件'}）。"
        if freight:
            body += f"{freight}。"
        body += "如果您愿意，我们也可以帮您转接人工客服进一步沟通。"
    elif decision["ticket_type"] == "clarify":
        body = build_clarify_reply(decision.get("reason"))
    elif decision["ticket_type"] == "cancel_order":
        body = (
            "已核实该订单尚未付款，尚未进入发货流程。"
            "已为您取消该订单，订单已关闭，不会产生任何扣款。"
        )
    elif decision["ticket_type"] == "invoice":
        body = "已收到您的开票申请，电子发票会在 24 小时内发送到您预留的邮箱。"
    elif decision["ticket_type"] == "urge_shipment":
        body = "已记录您的催发货请求，我们会尽快为您安排发货，请留意订单状态。"
    elif decision["ticket_type"] == "logistics":
        body = "已记录您的物流跟进请求，我们会持续关注包裹状态，有进展会同步到订单。"
    elif (
        decision["ticket_type"] == "refund_only"
        and facts.get("shipping_status") == "unshipped"
    ):
        body = "已核实订单尚未发货，您确认方案后系统将按方案退款；整单退款会同时取消订单。"
    elif decision["ticket_type"] == "order_modify":
        body = "已收到您的订单修改申请，我们正在核实处理。"
        body += f"预计 {sla} 小时内反馈结果，进度会同步在订单里。"
    else:
        body = f"已收到您的{label}申请，我们正在核实处理。"
        if freight:
            body += f"{freight}，"
        body += f"预计 {sla} 小时内反馈结果，进度会同步在订单里。"

    prefix = "已核实订单信息：" + facts_text + "。" if facts_text else ""
    return f"亲，您好！{prefix}{body} 感谢您的理解与支持。"


def write_reply(
    problem: dict[str, Any],
    facts: dict[str, Any],
    decision: dict[str, Any],
    emotion: str = "calm",
    knowledge: dict[str, Any] | None = None,
    description: str | None = None,
) -> dict[str, Any]:
    """返回 {"reply": str, "source": "llm"|"template", "model": str}。

    knowledge 只作为表达参考，不得改变 decision 的结论。
    """
    # 澄清：固定使用统一模板，明确说明需要补充什么以及在哪里提交，
    # 不让 LLM 因“禁止要求用户回话”的通用提示漏掉补充说明指引。
    if decision.get("ticket_type") == "clarify":
        scripts = (knowledge or {}).get("scripts") or []
        script = scripts[0] if scripts else {}
        template = str(script.get("template") or "").strip()
        if script and script.get("script_id") != CLARIFY_SCRIPT_ID and "{needed_info}" not in template:
            template = ""
        return {
            "reply": build_clarify_reply(decision.get("reason"), template),
            "source": "template",
            "model": "clarify-template",
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "llm_calls": 0,
            "llm_usage": [],
            "llm_error": None,
        }

    # 不予受理：直接给打回结论，不要咨询式对话
    if decision.get("ticket_type") == "reject":
        reason = decision.get("reason") or "申请原因不合规"
        if decision.get("policy_ref") == "商品不匹配":
            text = reason
            if "重新发起工单" not in text:
                text = (
                    f"{text.rstrip('。')}。"
                    "请重新发起工单并勾选需要处理的商品后再提交。"
                )
            return {
                "reply": text,
                "source": "template",
                "model": "template",
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "llm_calls": 0,
                "llm_usage": [],
                "llm_error": None,
            }
        if decision.get("policy_ref") in ("合规底线", "申请不合规"):
            text = "您的申请原因不合规，本次申请已打回。"
            if "他人" in reason or "隐私" in reason:
                text += "涉及他人个人信息的内容我们无法提供。"
        else:
            text = f"很抱歉，本次申请未通过审核（{reason}），申请已打回。"
        text += "如仍有疑问，可以联系人工客服进一步咨询。"
        return {
            "reply": text,
            "source": "template",
            "model": "template",
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "llm_calls": 0,
            "llm_usage": [],
            "llm_error": None,
        }

    policy_context = ""
    script_context = ""
    script_meta: dict[str, Any] = {}
    script_title = ""
    related_context = ""
    if knowledge:
        policy = knowledge.get("policy") or {}
        policy_context = str(policy.get("body") or "")[:800]
        scripts = knowledge.get("scripts") or []
        if scripts:
            script = scripts[0]
            script_meta = dict(script.get("metadata") or {})
            script_title = str(script.get("title") or "")
            script_context = str(script.get("template") or "")[:600]
        related_lines: list[str] = []
        for item in knowledge.get("related_scripts") or []:
            if not isinstance(item, dict):
                continue
            desc = str(item.get("scene_desc") or "").strip()
            tone = str(item.get("tone") or "").strip()
            title = str(item.get("title") or "").strip()
            if not (desc or tone or title):
                continue
            related_lines.append(
                f"- {title}：{desc}" + (f"（语气：{tone}）" if tone else "")
            )
        related_context = "\n".join(related_lines[:2])

    if llm_client.available:
        sla_hours = decision.get("sla_hours")
        sla_text = f"{sla_hours} 小时内" if sla_hours else "立即处理"
        ticket_type = decision.get("ticket_type")
        if ticket_type == "cancel_order":
            stage_hint = "该处置由系统直接执行，可以用完成时表述。"
        elif ticket_type == "order_modify":
            stage_hint = "该申请将由商家确认后再修改订单，禁止声称已经修改订单、已通知仓库或已完成换货。"
        elif ticket_type == "refund_only" and facts.get("shipping_status") == "unshipped":
            stage_hint = (
                "订单尚未发货。买家确认后系统会按方案直接退款；整单退款会同时取消订单。"
                "可以说明将退款，但禁止声称已经退款。"
            )
        elif ticket_type in {"invoice", "urge_shipment"}:
            stage_hint = (
                "信息类工单：说明已记录或会尽快处理，"
                "禁止声称已经通知仓库、已经发货或已经开具发票。"
            )
        else:
            stage_hint = "当前仅生成处理方案，禁止声称已经执行退款、退货、换货或维修。"
        user_prompt = (
            f"问题类型：{problem.get('problem_type')}\n"
            f"用户情绪：{emotion}（{STYLE_HINTS.get(emotion, STYLE_HINTS['calm'])}）\n"
        )
        if description:
            user_prompt += f"用户原话：{str(description).strip()[:200]}\n"
        user_prompt += (
            f"订单事实：{_facts_line(facts) or '无'}\n"
            f"处置结论：{TICKET_TYPE_LABELS.get(decision['ticket_type'], decision['ticket_type'])}\n"
            f"运费归属：{FREIGHT_TEXT.get(decision.get('freight_payer', 'none'), '不涉及')}\n"
            f"处理时限：{sla_text}\n"
            f"依据条款：{decision.get('policy_ref') or '售后政策'}\n"
            f"补充说明：{decision.get('reason') or '无'}\n"
            f"当前阶段：{stage_hint}不要要求用户回话确认。\n"
        )
        if policy_context:
            user_prompt += f"政策原文参考（不得改变结论）：{policy_context}\n"
        if script_context:
            style_parts = []
            if script_title:
                style_parts.append(f"场景：{script_title}")
            if script_meta.get("scene_desc"):
                style_parts.append(f"适用说明：{script_meta['scene_desc']}")
            if script_meta.get("tone"):
                style_parts.append(f"语气：{script_meta['tone']}")
            if style_parts:
                user_prompt += "话术风格要求：" + "；".join(style_parts) + "。参考思路自然表达，不要逐字照抄模板。\n"
            user_prompt += f"标准话术参考（可润色但不得改变结论）：{script_context}\n"
        if related_context:
            user_prompt += (
                "同类场景表达参考（只参考语气和表达方式，不得新增结论、金额或承诺）：\n"
                f"{related_context}\n"
            )
        started = time.perf_counter()
        llm_usage: list[dict[str, Any]] = []
        llm_error: str | None = None
        try:
            result = llm_client.chat_json(SYSTEM_PROMPT, user_prompt)
            prompt_tokens = getattr(result, "prompt_tokens", None)
            completion_tokens = getattr(result, "completion_tokens", None)
            model = getattr(result, "model", None) or "unknown"
            duration_ms = getattr(result, "duration_ms", None) or int(
                (time.perf_counter() - started) * 1000
            )
            llm_usage.append(
                {
                    "agent": "reply",
                    "attempt": 1,
                    "model": model,
                    "status": "success",
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "duration_ms": duration_ms,
                    "error": None,
                }
            )
            reply = str(result.data.get("reply") or "").strip()
            if reply:
                return {
                    "reply": reply,
                    "source": "llm",
                    "model": model,
                    "prompt_tokens": int(prompt_tokens or 0),
                    "completion_tokens": int(completion_tokens or 0),
                    "llm_calls": 1,
                    "llm_usage": llm_usage,
                    "llm_error": None,
                }
            llm_error = "模型返回空回复"
            llm_usage[-1].update({"status": "error", "error": llm_error})
        except Exception as exc:  # noqa: BLE001
            llm_error = f"{type(exc).__name__}: {exc}"[:300]
            llm_usage.append(
                {
                    "agent": "reply",
                    "attempt": 1,
                    "model": getattr(exc, "model", None) or "unknown",
                    "status": "error",
                    "prompt_tokens": getattr(exc, "prompt_tokens", None),
                    "completion_tokens": getattr(exc, "completion_tokens", None),
                    "duration_ms": getattr(exc, "duration_ms", None)
                    or int((time.perf_counter() - started) * 1000),
                    "error": llm_error,
                }
            )
        prompt_total = sum(int(entry.get("prompt_tokens") or 0) for entry in llm_usage)
        completion_total = sum(int(entry.get("completion_tokens") or 0) for entry in llm_usage)
        return {
            "reply": _template_reply(problem, facts, decision),
            "source": "template",
            "model": "template",
            "prompt_tokens": prompt_total,
            "completion_tokens": completion_total,
            "llm_calls": len(llm_usage),
            "llm_usage": llm_usage,
            "llm_error": llm_error,
        }

    return {
        "reply": _template_reply(problem, facts, decision),
        "source": "template",
        "model": "template",
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "llm_calls": 0,
        "llm_usage": [],
        "llm_error": None,
    }


__all__ = ["write_reply"]
