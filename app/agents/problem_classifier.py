# -*- coding: utf-8 -*-
"""问题类型分类 Agent。

职责边界：只回答「用户遇到的是哪一类问题」，不回答「该怎么处理」。
  - 优先调用 DeepSeek（temperature=0，保证同一输入结果一致）
  - 模型不可用或返回异常时退回关键词规则
  - 两者都会给出 confidence 和 need_human，交给上层做策略判断
"""
from __future__ import annotations

import time
from typing import Any

from app.core.config import settings

PROBLEM_TYPES = (
    "质量问题",
    "发错货",
    "退换货申请",
    "物流未收到",
    "订单履约",
    "发票与凭证",
    "其他",
)

# 模型输出的动作 -> 内部诉求代码
ACTION_MAP: dict[str, str] = {
    "催发货": "催",
    "改地址": "改",
    "取消": "取消",
    "换货": "换",
    "补发": "换",
    "退货": "退",
    "退款": "退",
    "维修": "修",
    "开票": "开票",
    "澄清": "澄清",
    "拒绝": "拒绝",
}

# 关键词规则：模型不可用时的兜底
KEYWORDS: dict[str, tuple[str, ...]] = {
    "质量问题": ("碎", "裂", "破", "坏", "划痕", "刮花", "掉色", "异味", "漏水", "故障",
                "开不了机", "不工作", "充不进电", "没声音", "瑕疵", "开线", "不保温",
                "保修", "维修", "送修", "返厂", "上门修", "修一下", "保修期", "还能修", "怎么修", "维修点"),
    "发错货": ("发错", "错发", "发成", "不对版", "不是我买", "少发", "漏发",
              "尺码发错", "颜色发错", "型号不对"),
    "退换货申请": ("不想要", "退货", "退款", "换货", "七天无理由", "无理由", "不合适",
                "不喜欢", "买错", "换一个", "退掉"),
    "订单履约": ("催发货", "还没发", "没发货", "什么时候发", "什么时候能发", "快点发", "加急发",
                "改地址", "地址写错", "地址填错", "改一下地址", "换地址", "改收货",
                "改规格", "换个颜色", "换个尺码", "改型号",
                "取消订单", "取消吧", "不想要了取消", "拦截"),
    "物流未收到": ("物流", "快递", "没收到", "未收到", "签收", "中转站", "丢件",
                 "停滞", "没动", "派送", "运单", "包裹"),
    "发票与凭证": ("发票", "开票", "专票", "税号", "抬头", "报销", "电子票"),
}

HUMAN_DAMAGE_HINTS = (
    "是我摔", "自己摔", "我不小心", "不小心", "人为", "我弄坏", "掉地上",
    "我摔", "摔坏", "我弄坏", "自己弄",
)
HUMAN_DAMAGE_NEGATIONS = (
    "不是我摔", "我没摔", "不是我弄", "不是我撞", "自然损坏",
    "自己坏了", "收到就", "拆开就", "本来就是坏",
)
SEVERE_HINTS = ("碎", "裂开", "断裂", "断了", "开不了机", "无法使用", "完全不能用")
MINOR_HINTS = ("划痕", "刮花", "口子", "瑕疵", "掉漆", "不影响用", "轻微")


def _detect_human_damage(text: str) -> bool | None:
    """判断是否疑似人为损坏。先看否定说法，避免"不是我摔的"被误判。"""
    if any(w in text for w in HUMAN_DAMAGE_NEGATIONS):
        return False
    if any(w in text for w in HUMAN_DAMAGE_HINTS):
        return True
    return None


def _pick_severity(text: str) -> str | None:
    if any(w in text for w in SEVERE_HINTS):
        return "严重"
    if any(w in text for w in MINOR_HINTS):
        return "轻微"
    return None


def _classify_by_rules(text: str) -> dict[str, Any]:
    if any(w in text for w in ("转人工", "人工客服", "不要ai", "不要 AI")):
        return {
            "problem_type": "其他",
            "confidence": 0.4,
            "human_damage": None,
            "damage_severity": _pick_severity(text),
            "target_spec": None,
            "need_human": True,
            "reason": "用户主动要求转人工",
            "source": "rules",
            "duration_ms": 0,
            "model": "keyword-rules",
        }

    scores = {name: sum(1 for w in words if w in text) for name, words in KEYWORDS.items()}
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    top, top_score = ranked[0]
    second = ranked[1][1] if len(ranked) > 1 else 0

    # 明确的履约动作（取消订单/改地址/催发货）优先，别被"不想要"这类词抢走
    if scores.get("订单履约", 0) > 0 and top != "订单履约" and scores["订单履约"] >= top_score:
        top, top_score = "订单履约", scores["订单履约"]
        second = max((v for k, v in scores.items() if k != "订单履约"), default=0)

    if top_score == 0:
        return {
            "problem_type": "其他",
            "confidence": 0.35,
            "human_damage": None,
            "damage_severity": _pick_severity(text),
            "target_spec": None,
            "need_human": True,
            "reason": "关键词未命中任何问题类型",
            "source": "rules",
            "duration_ms": 0,
            "model": "keyword-rules",
        }

    confidence = min(0.95, 0.62 + top_score * 0.1)
    ambiguous = second > 0 and abs(top_score - second) <= 0
    if ambiguous:
        confidence = min(confidence, 0.55)

    return {
        "problem_type": top,
        "confidence": round(confidence, 2),
        "human_damage": _detect_human_damage(text),
        "damage_severity": _pick_severity(text),
        "target_spec": None,
        "need_human": confidence < settings.ai_confidence_threshold,
        "reason": "多个问题类型同时命中" if ambiguous else "",
        "source": "rules",
        "duration_ms": 0,
        "model": "keyword-rules",
    }


def _classify_by_llm(text: str) -> dict[str, Any] | None:
    """用 OpenAI 兼容接口（DeepSeek）做分类。失败返回 None，由调用方退回规则。"""
    from app.agents.llm_client import llm_client

    if not llm_client.available:
        return None

    system_prompt = (
        "你是电商售后工单分类器。只输出 JSON，不要解释，不要 Markdown。\n\n"
        "## 第一步：判订单阶段，决定大类归属\n"
        "A 还没发货：对发货环节的诉求 → 归「订单履约」\n"
        "B 已发货在途：物流相关 → 归「物流未收到」\n"
        "C 已签收/已完成：售后问题 → 归质量、发错货、退换货、发票\n"
        "若用户描述与订单阶段矛盾（例如说已经收到，但订单显示未发货），按用户描述归类，并把 confidence 调低。\n\n"
        "## 第二步：problem_type 七选一\n"
        "质量问题：商品本身有问题或运输中受损，也包括询问或要求维修、保修、送修、返厂\n"
        "发错货：收到的与订单不一致（规格、颜色、型号、数量、少发漏发、收到别人的包裹）\n"
        "退换货申请：商品没毛病，就是不想要、尺码不合适、不喜欢、七天无理由\n"
        "物流未收到：已发货但没送到（停滞、超时、丢件、错投、显示签收却没收到）\n"
        "订单履约：货还没发时对发货环节的诉求（催发货、改地址、改规格、取消订单）\n"
        "发票与凭证：开发票、补开、重开、改抬头、要开票凭证\n"
        "其他：无理诉求、纯情绪、闲聊、乱码、要求转人工\n\n"
        "## 第三步：action 九选一（用户到底想让我们做什么）\n"
        "催发货 / 改地址 / 取消 / 换货 / 退货 / 退款 / 维修 / 开票 / 咨询 / 澄清 / 拒绝 / 无\n"
        "用户没说清要干什么时填「无」，不要替他假设。\n"
        "注意：「还能保修吗」「怎么修」「去哪修」这类询问保修/维修的说法，action 填「维修」；"
        "只是问流程、问进度、问政策那类，action 填「咨询」。\n"
        "订单还没发货时，问「什么时候能发」「怎么还没发」属于催促，action 填「催发货」，不要填「咨询」。\n"
        "乱码、闲聊、与售后无关、内容太少看不出诉求 → 填「澄清」。\n"
        "无理诉求、索要他人信息、超额索赔、要求违规操作 → 填「拒绝」。\n\n"
        "## 常见说法对照（按这些说法归类，不要按字面直觉）\n"
        "订单履约：还没发货、怎么还不发、什么时候发、什么时候能发、什么时候能发出来、催一下、快点、加急、赶紧发、"
        "改地址、改成XX、地址写错、地址填错、换收货人、换个地址、改规格、换个颜色、不要了取消、拦截\n"
        "物流未收到：物流不动、卡住、三天没更新、一直不更新、显示签收没收到、快递柜没有、"
        "丢件、送错、送到别的小区、被退回、快递联系不上、没收到货、到现在还没收到、还没送到\n"
        "质量问题：碎了、裂了、开胶、掉色、异味、漏水、不工作、充不进电、没声音、"
        "用两天就坏、屏幕坏、漏液、发霉、变质、有异物、保修、维修、送修、返厂\n"
        "发错货：发错、发少了、少发、漏发、发成别的、不是我买的、数量不对、颜色不对、尺码发错、型号不对\n"
        "退换货申请：不想要、不喜欢、不合适、尺码大了/小了、七天无理由、换一个、退掉、用不上、买错了、"
        "以旧换新、想换个新的\n"
        "发票与凭证：开发票、开票、专票、补开、重开、抬头、税号、报销、开票信息、"
        "发票金额怎么开、能不能开高一点、发票开错了\n"
        "其他：闲聊、乱码、要求转人工、纯骂人、问天气、问与售后无关的事\n\n"
        "## 关键边界\n"
        "- 用了一段时间才坏的，仍然算「质量问题」，不要因为用久了就改判；维修不是问题类型\n"
        "- 用户自己选错尺码或颜色，算「退换货申请」，不是「发错货」\n"
        "- 定制商品印错字、做错图案、尺寸做错 —— 属于「质量问题」（制作缺陷），不是「发错货」；"
        "「发错货」指的是发成了另一个 SKU，或数量、规格、颜色与订单不符\n"
        "- 口味主观（难喝、太甜、太苦、不合口味、不喜欢）→ 退换货申请；"
        "变质、异味、发酸发霉、异物 → 质量问题\n"
        "- 特殊类目（食品、内衣、定制、虚拟）只是不喜欢时，仍然归「退换货申请」，不要自行判定合规\n"
        "- 语气冲、带脏字、感叹号多，不改变类别\n"
        "- 用户说「没收到货」「还没到」但没说是否已发货 → 归「物流未收到」；"
        "只有明确说「还没发货」「没发出」「一直不发货」才归「订单履约」\n"
        "- 与发票有关的一切诉求都归「发票与凭证」，包括要求开高金额、改抬头、虚开这类违规诉求；"
        "违规通过 action=拒绝 表达，不要把类别改成「其他」\n"
        "- 一条消息有多个诉求时：problem_type 取最主要的一个，action 取最明确的一个\n"
        "- 否定表达要识别：「不是我摔的」「我没弄坏」→ human_damage 填 false\n"
        "- 用户说「拦截包裹」「别发了」「不想等了」→ 一律算「订单履约」+ action 取消，"
        "即使包裹已经在途，拦截也属于发货环节的操作\n"
        "- 不要自己推算天数、金额或是否符合政策，那是规则层的职责；你只判类别和动作\n"
        "- 确实无法判断类别时，confidence 给 0.3~0.5，不要硬猜\n\n"
        "## 目标规格 target_spec\n"
        "仅当用户要换货、换颜色、换尺码或换型号时，从用户原话中提取他希望换成的具体规格短语"
        "（如「云白色」「M 码」「标准版米白」），去掉“想换成”“麻烦”等无关词。\n"
        "用户只说“换个颜色”“换一个”但没有说明具体颜色/尺码/型号时，target_spec 填 null，不要猜。\n"
        "其它诉求（退货、退款、改地址、维修等）一律填 null。\n\n"
        "## 输出\n"
        '{"problem_type":"类别","action":"动作","confidence":0到1,"human_damage":true/false/null,'
        '"severity":"严重/轻微/null","target_spec":"目标规格或null","reason":"一句话理由"}'
    )

    started = time.perf_counter()
    # 分类任务用温度 0，保证同一句话每次结果一致
    # 模型偶尔会返回非法 JSON，重试一次再交给上层兜底
    last_exc: Exception | None = None
    result = None
    for attempt in range(2):
        try:
            result = llm_client.chat_json(system_prompt, f"工单文本：{text}", temperature=0.0)
            break
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if attempt == 1:
                raise
    if result is None and last_exc is not None:
        raise last_exc
    data = result.data

    problem_type = str(data.get("problem_type", "")).strip()
    if problem_type not in PROBLEM_TYPES:
        return None

    confidence = float(data.get("confidence", 0) or 0)
    confidence = max(0.0, min(1.0, confidence))
    human_damage = data.get("human_damage")
    if human_damage is not None:
        human_damage = bool(human_damage)

    action_raw = str(data.get("action") or "").strip()
    action = ACTION_MAP.get(action_raw)

    return {
        "problem_type": problem_type,
        "action": action,
        "confidence": round(confidence, 4),
        "human_damage": human_damage,
        "damage_severity": data.get("severity") if data.get("severity") in ("严重", "轻微") else _pick_severity(text),
        "target_spec": str(data.get("target_spec") or "").strip() or None,
        "need_human": confidence < settings.ai_confidence_threshold,
        "reason": str(data.get("reason") or ""),
        "source": "llm",
        "duration_ms": int((time.perf_counter() - started) * 1000),
        "model": result.model,
    }


def classify_problem(description: str, expected_resolution: str | None = None) -> dict[str, Any]:
    """返回问题类型判定结果。优先级：DeepSeek → 关键词规则，永远不抛异常。"""
    text = f"{description} {expected_resolution or ''}".strip()

    try:
        result = _classify_by_llm(text)
        if result is not None:
            return result
    except Exception as exc:
        fallback = _classify_by_rules(text)
        fallback["reason"] = f"LLM 调用失败，已退回规则：{type(exc).__name__}"
        return fallback

    return _classify_by_rules(text)


__all__ = ["classify_problem", "PROBLEM_TYPES"]
