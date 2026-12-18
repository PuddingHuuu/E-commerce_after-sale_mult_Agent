# -*- coding: utf-8 -*-
"""情绪安抚回复（纯情绪 / 投诉无具体售后诉求）。

结构固定为：情绪安抚 → 商品/商家/客服等正面说明 → 条件化可选操作 → 转人工出口。
话术来自知识库 ``SCR-COMFORT-*`` 片段，可选操作由实时订单事实确定性生成，
不走 LLM 自由发挥，避免虚假宣传或无条件承诺。
"""
from __future__ import annotations

from typing import Any

from app.order_ops.policy import OrderFacts, build_facts_from_snapshot, decide

COMFORT_POLICY_REF = "情绪安抚"
COMFORT_SCRIPT_ID = "SCR-COMFORT-001"

COMFORT_OPEN_IDS = {
    "angry": "SCR-COMFORT-OPEN-ANGRY-001",
    "anxious": "SCR-COMFORT-OPEN-ANXIOUS-001",
    "calm": "SCR-COMFORT-OPEN-CALM-001",
}
COMFORT_REASSURE_IDS = {
    "service": "SCR-COMFORT-REASSURE-SERVICE-001",
    "merchant": "SCR-COMFORT-REASSURE-MERCHANT-001",
    "product": "SCR-COMFORT-REASSURE-PRODUCT-001",
    "logistics": "SCR-COMFORT-REASSURE-LOGISTICS-001",
    "general": "SCR-COMFORT-REASSURE-GENERAL-001",
}
COMFORT_CLOSE_ID = "SCR-COMFORT-CLOSE-001"

FALLBACK_SKELETON = "{empathy}\n\n{reassure}\n\n您也可以考虑以下处理方式：\n{options}\n\n{closing}"
FALLBACK_OPEN = {
    "angry": "非常抱歉给您带来了不好的体验，您的感受我们非常重视，也感谢您愿意把问题反馈给我们。",
    "anxious": "让您久等了，非常抱歉。您的着急我们非常理解，也感谢您及时反馈。",
    "calm": "感谢您的反馈，给您带来不便非常抱歉，您的感受我们很重视。",
}
FALLBACK_REASSURE = {
    "service": "平台客服会按照售后规则认真核实您反馈的问题，也会持续改进服务体验。",
    "merchant": "该订单商家是平台入驻商家，需遵守平台规则并配合平台处理售后，平台也会持续跟进，保障您的售后权益。",
    "product": "您购买的「{product_name}」是平台在售商品，商品规格与售后说明可以在订单和商品页查看，我们会按平台售后规则认真为您核实。",
    "logistics": "包裹物流状态会同步更新在订单中，平台会按照物流规则协助核实；如出现停滞或异常，我们会持续跟进处理。",
    "general": "平台一直重视每一位用户的购物体验，您的订单和商品信息都可以在订单详情中核对，我们也会按平台售后规则认真处理您的反馈。",
}
FALLBACK_CLOSE = (
    "您可以结合订单实际情况选择合适的方式；如果还需要其他帮助，"
    "也可以直接说明具体情况，我们会继续为您跟进。"
)


def detect_complaint_target(text: str) -> str:
    value = text or ""
    if any(word in value for word in ("商家", "卖家", "店铺", "老板", "店员")):
        return "merchant"
    if any(word in value for word in ("客服", "人工", "平台", "服务")):
        return "service"
    if any(word in value for word in ("物流", "快递", "配送", "送货", "包裹")):
        return "logistics"
    if any(word in value for word in ("商品", "东西", "产品", "货", "包装", "质量")):
        return "product"
    return "general"


def build_comfort_options(
    snapshot: dict[str, Any] | None,
    products: list[dict[str, Any]] | None = None,
) -> list[str]:
    """按实时订单事实生成条件化可选操作，不承诺实际不符合条件的政策。"""
    options: list[str] = []
    if snapshot:
        facts: OrderFacts = build_facts_from_snapshot(snapshot, products=products or [])
        shipping = facts.shipping_status
        if facts.payment_status == "unpaid" or facts.order_status == "pending_payment":
            options.append("取消未付款订单：订单尚未付款，可以直接取消，不会产生扣款。")
        elif facts.order_status == "cancelled":
            options.append("订单当前处于取消状态：如还有其他问题，可以说明具体情况，我们会继续为您核实。")
        elif facts.order_status == "refunding" or facts.payment_status == "refunding":
            options.append("等待退款处理：当前订单正在退款处理中，可留意订单进度或联系人工客服了解详情。")
        elif shipping == "unshipped":
            options.append("取消订单并退款：订单尚未发货，可以直接申请取消并原路退款。")
        elif shipping == "shipped":
            options.append("物流拦截或签收后处理：在途订单可先尝试申请物流拦截，签收后也可按规则申请退换。")
        elif shipping == "delivered":
            no_reason = decide("退换货申请", facts, "退")
            if no_reason.ticket_type == "return_refund" and no_reason.policy_ref == "7天无理由":
                options.append("申请 7 天无理由退货退款：符合签收 7 天内、商品完好、非特殊类目的条件。")
            days = facts.days_since_sign
            if days is not None and days <= 15:
                options.append("质量问题退换货：如商品存在质量问题，可在签收 15 天内说明情况并申请退换。")
            elif facts.in_warranty:
                options.append("保修维修：商品仍在保修期内，如出现故障可申请维修。")
    if not options:
        options.append("说明具体情况：您可以直接补充遇到的问题或希望的处理方式，我们会按订单实际情况核实。")
    options.append("转人工客服：如果以上方式仍不能解决您的问题，可以选择转人工继续沟通。")
    return options


def _template(comfort_scripts: dict[str, Any], script_id: str, fallback: str) -> str:
    script = (comfort_scripts or {}).get(script_id) or {}
    template = str(script.get("template") or "").strip()
    return template or fallback


def _fill(template: str, variables: dict[str, Any]) -> str:
    rendered = template
    for key, value in variables.items():
        rendered = rendered.replace("{" + key + "}", str(value))
    return rendered.strip()


def build_comfort_reply(
    *,
    description: str,
    snapshot: dict[str, Any] | None,
    products: list[dict[str, Any]] | None,
    emotion: str,
    knowledge: dict[str, Any] | None,
) -> dict[str, Any]:
    knowledge = knowledge or {}
    comfort_scripts = knowledge.get("comfort_scripts") or {}
    product_list = products or []
    first_product = next(
        (product for product in product_list if isinstance(product, dict)),
        {},
    )
    product_name = str(first_product.get("name") or "")
    if not product_name:
        items = (snapshot or {}).get("items") or []
        if items:
            product_name = str(items[0].get("product_name") or "")
    if not product_name:
        product_name = "您购买的商品"
    category = str(first_product.get("category") or "普通")
    variables = {
        "product_name": product_name,
        "category": category,
    }
    emotion_key = emotion if emotion in COMFORT_OPEN_IDS else "calm"
    target = detect_complaint_target(description)
    empathy_template = _template(
        comfort_scripts,
        COMFORT_OPEN_IDS[emotion_key],
        FALLBACK_OPEN[emotion_key],
    )
    reassure_template = _template(
        comfort_scripts,
        COMFORT_REASSURE_IDS[target],
        FALLBACK_REASSURE[target],
    )
    closing_template = _template(
        comfort_scripts,
        COMFORT_CLOSE_ID,
        FALLBACK_CLOSE,
    )
    options = build_comfort_options(snapshot, product_list)
    options_text = "\n".join(
        f"{index}. {option}" for index, option in enumerate(options, start=1)
    )
    skeleton = _template(
        comfort_scripts,
        COMFORT_SCRIPT_ID,
        FALLBACK_SKELETON,
    )
    if "{empathy}" not in skeleton:
        skeleton = FALLBACK_SKELETON
    reply = _fill(
        skeleton,
        {
            **variables,
            "empathy": _fill(empathy_template, variables),
            "reassure": _fill(reassure_template, variables),
            "options": options_text,
            "closing": _fill(closing_template, variables),
        },
    )
    return {
        "reply": reply,
        "options": options,
        "target": target,
        "script_ids": [
            COMFORT_SCRIPT_ID,
            COMFORT_OPEN_IDS[emotion_key],
            COMFORT_REASSURE_IDS[target],
            COMFORT_CLOSE_ID,
        ],
    }


__all__ = [
    "COMFORT_CLOSE_ID",
    "COMFORT_OPEN_IDS",
    "COMFORT_POLICY_REF",
    "COMFORT_REASSURE_IDS",
    "COMFORT_SCRIPT_ID",
    "build_comfort_options",
    "build_comfort_reply",
    "detect_complaint_target",
]
