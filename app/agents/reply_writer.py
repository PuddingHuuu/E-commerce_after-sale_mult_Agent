# -*- coding: utf-8 -*-
"""回复生成 Agent。

职责边界：只负责把「已经定好的处置结论」写成客服话术，不改变结论。
  - 有 LLM_API_KEY 时调用模型
  - 没有或失败时用模板兜底，保证流程不断
"""
from __future__ import annotations

from typing import Any

from app.agents.llm_client import llm_client
from app.core.constants import TICKET_TYPE_LABELS

SYSTEM_PROMPT = """你是电商平台的售后客服，正在给买家写一条回复。

硬性要求：
1. 结论已经定好，你只能按给定结论表述，不得改变处置方式、金额、时限和运费归属。
2. 不得承诺结论之外的任何补偿，不得暗示可以破例。
3. 结构：先安抚情绪 → 再说明核实到的订单事实 → 然后给出处理方案 → 最后说明确认方式。
4. 当前只是给用户的处理建议，尚未执行任何退款、取消、换货或维修。必须使用“可以为您……/建议为您……”的表述，并请用户确认；不得声称“已退款”“已取消订单”“已换货”“已维修”。
5. 语气亲切但不谄媚，控制在 150 字以内，不要分点罗列，像真人客服打字。
6. 如果结论是拒绝，要用“很抱歉”“按平台规则”这类说法，并给出可行的替代方案。

只输出 JSON：{"reply": "回复正文"}
"""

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
        body = (
            "为了更准确地为您处理，还需要您补充一下具体信息："
            "请描述商品/订单遇到的问题、发生时间，并尽量提供照片或视频。"
        )
    elif decision["ticket_type"] == "cancel_order":
        body = (
            "已核实该订单尚未付款，尚未进入发货流程。"
            "可以为您取消订单，确认后订单将关闭，不会产生任何扣款。是否确认取消？"
        )
    elif decision["ticket_type"] == "invoice":
        body = "可以为您登记开票申请，确认后电子发票会在 24 小时内发送到您预留的邮箱。"
    else:
        body = f"可以为您安排{label}，确认后我们会尽快处理。"
        if freight:
            body += f"{freight}，"
        body += f"预计 {sla} 小时内处理完成，进度会同步在订单里。"

    prefix = "已核实订单信息：" + facts_text + "。" if facts_text else ""
    return f"亲，您好！{prefix}{body} 感谢您的理解与支持。"


def write_reply(
    problem: dict[str, Any],
    facts: dict[str, Any],
    decision: dict[str, Any],
    emotion: str = "calm",
    knowledge: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """返回 {"reply": str, "source": "llm"|"template", "model": str}。

    knowledge 只作为表达参考，不得改变 decision 的结论。
    """
    # 不予受理：直接给打回结论，不要咨询式对话
    if decision.get("ticket_type") == "reject":
        reason = decision.get("reason") or "申请原因不合规"
        if decision.get("policy_ref") in ("合规底线", "申请不合规"):
            text = "您的申请原因不合规，本次申请已打回。"
            if "他人" in reason or "隐私" in reason:
                text += "涉及他人个人信息的内容我们无法提供。"
        else:
            text = f"很抱歉，本次申请未通过审核（{reason}），申请已打回。"
        text += "如仍有疑问，可以联系人工客服进一步咨询。"
        return {"reply": text, "source": "template", "model": "template"}

    policy_context = ""
    script_context = ""
    if knowledge:
        policy = knowledge.get("policy") or {}
        policy_context = str(policy.get("body") or "")[:800]
        scripts = knowledge.get("scripts") or []
        if scripts:
            script_context = str(scripts[0].get("template") or "")[:600]

    if llm_client.available:
        sla_hours = decision.get("sla_hours")
        sla_text = f"{sla_hours} 小时" if sla_hours else "确认后立即处理"
        user_prompt = (
            f"问题类型：{problem.get('problem_type')}\n"
            f"用户情绪：{emotion}\n"
            f"订单事实：{_facts_line(facts) or '无'}\n"
            f"处置结论：{TICKET_TYPE_LABELS.get(decision['ticket_type'], decision['ticket_type'])}\n"
            f"运费归属：{FREIGHT_TEXT.get(decision.get('freight_payer', 'none'), '不涉及')}\n"
            f"处理时限：{sla_text}\n"
            f"依据条款：{decision.get('policy_ref') or '售后政策'}\n"
            f"补充说明：{decision.get('reason') or '无'}\n"
            f"当前阶段：等待用户确认，尚未执行任何订单变更。请用建议/确认语气，禁止声称已执行。\n"
        )
        if policy_context:
            user_prompt += f"政策原文参考（不得改变结论）：{policy_context}\n"
        if script_context:
            user_prompt += f"标准话术参考（可润色但不得改变结论）：{script_context}\n"
        try:
            result = llm_client.chat_json(SYSTEM_PROMPT, user_prompt)
            reply = str(result.data.get("reply") or "").strip()
            if reply:
                return {"reply": reply, "source": "llm", "model": result.model}
        except Exception:
            pass

    return {
        "reply": _template_reply(problem, facts, decision),
        "source": "template",
        "model": "template",
    }


__all__ = ["write_reply"]
