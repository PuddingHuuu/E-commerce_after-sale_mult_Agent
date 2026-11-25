# -*- coding: utf-8 -*-
"""问题类型分类 Agent。

职责边界：只回答「用户遇到的是哪一类问题」，不回答「该怎么处理」。
  - 有 TYPESAFE_API_KEY 时调 Jev（Choice 题型，输出概率分布）
  - 没有 key 或调用失败时退回关键词规则
  - 两者都会给出 confidence 和 need_human，交给上层做策略判断

环境变量：
  TYPESAFE_API_KEY   Jev 的密钥（TypeSafe 控制台获取）
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from typing import Any

from app.core.config import settings

JEV_ENDPOINT = os.environ.get("JEV_BASE_URL", "https://jevmodel.org/v1/systemone")
JEV_MODEL = "jev-latest"
JEV_TIMEOUT = 8.0

PROBLEM_TYPES = (
    "质量问题",
    "发错货",
    "退换货申请",
    "维修/保修",
    "物流未收到",
    "发票与凭证",
    "其他",
)

# 每个选项的判例说明会一起发给 Jev，写得越清楚分得越准
CRITERIA: dict[str, str] = {
    "质量问题": "商品本身有问题或运输中受损：到手就碎、有划痕、功能故障、开不了机、用几天就坏。",
    "发错货": "收到的和订单不一致：规格、颜色、型号、数量对不上，或收到别人的包裹。",
    "退换货申请": "商品没毛病，用户就是不想要、尺码不合适、不喜欢，或正常申请七天无理由退换。",
    "维修/保修": "询问或要求维修、保修、送修、返厂、上门修，通常发生在使用一段时间之后。",
    "物流未收到": "已发货但没正常送到：停滞、超时、丢件、错投、显示签收却没收到。",
    "发票与凭证": "要求开发票、补开、重开、改抬头、要开票凭证。",
    "其他": "以上都不贴合：无理诉求、纯情绪、闲聊、乱码、要求转人工、催发货改地址。",
}

# 关键词规则：Jev 不可用时的兜底，也用来识别 Jev 明显判错的情况
KEYWORDS: dict[str, tuple[str, ...]] = {
    "质量问题": ("碎", "裂", "破", "坏", "划痕", "刮花", "掉色", "异味", "漏水", "故障",
                "开不了机", "不工作", "充不进电", "没声音", "瑕疵", "开线", "不保温"),
    "发错货": ("发错", "错发", "发成", "不对版", "不是我买", "少发", "漏发",
              "尺码发错", "颜色发错", "型号不对"),
    "退换货申请": ("不想要", "退货", "退款", "换货", "七天无理由", "无理由", "不合适",
                "不喜欢", "买错", "换一个", "退掉"),
    "维修/保修": ("保修", "维修", "送修", "返厂", "上门修", "修一下", "保修期",
                "还能修", "怎么修", "维修点"),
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


def _jev_key() -> str:
    """支持 JEV_API_KEY 和 TYPESAFE_API_KEY 两个变量名。"""
    return (os.environ.get("JEV_API_KEY") or os.environ.get("TYPESAFE_API_KEY") or "").strip()


def _jev_available() -> bool:
    return bool(_jev_key())


def _classify_by_jev(text: str) -> dict[str, Any] | None:
    key = _jev_key()
    if not key:
        return None

    payload = {
        "model": JEV_MODEL,
        "state": text,
        "questions": {
            "problem_type": {
                "type": "choice",
                "instructions": "这段售后描述的核心问题属于哪一类？只选一个最贴合的。",
                "criteria": CRITERIA,
            },
            "human_damage": {
                "type": "noul",
                "instructions": "用户是否暗示或承认商品损坏是由自己造成的？",
            },
            "wants_human": {
                "type": "noul",
                "instructions": "用户是否明确要求转人工、拒绝 AI 处理？",
            },
        },
    }
    started = time.perf_counter()
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        JEV_ENDPOINT,
        data=body,
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json; charset=utf-8",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=JEV_TIMEOUT) as response:
        data = json.loads(response.read().decode("utf-8"))
    answers = data.get("answers", {})
    intent = answers.get("problem_type") or {}
    choice = intent.get("choice")
    if choice not in PROBLEM_TYPES:
        return None

    confidence = float(intent.get("confidence") or 0.0)
    noul_hd = float((answers.get("human_damage") or {}).get("noul") or 0.0)
    human_damage = noul_hd >= 0.6 and not any(w in text for w in HUMAN_DAMAGE_NEGATIONS)
    wants_human = float((answers.get("wants_human") or {}).get("noul") or 0.0) >= 0.6

    return {
        "problem_type": choice,
        "confidence": round(confidence, 4),
        "probabilities": intent.get("probabilities", {}),
        "human_damage": human_damage if human_damage else None,
        "damage_severity": _pick_severity(text),
        "need_human": wants_human or confidence < settings.ai_confidence_threshold,
        "reason": "用户要求转人工" if wants_human else "",
        "source": "jev",
        "duration_ms": int((time.perf_counter() - started) * 1000),
        "model": data.get("model", JEV_MODEL),
    }


def _classify_by_rules(text: str) -> dict[str, Any]:
    if any(w in text for w in ("转人工", "人工客服", "不要ai", "不要 AI")):
        return {
            "problem_type": "其他",
            "confidence": 0.4,
            "human_damage": None,
            "damage_severity": _pick_severity(text),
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

    # 用户明确在问保修/维修时优先归到「维修/保修」，
    # 否则"碎了还能保修吗"会被"碎"这个关键词抢成质量问题
    if scores.get("维修/保修", 0) > 0 and top == "质量问题" and scores["维修/保修"] >= top_score:
        top, top_score = "维修/保修", scores["维修/保修"]
        second = max((v for k, v in scores.items() if k != "维修/保修"), default=0)

    if top_score == 0:
        return {
            "problem_type": "其他",
            "confidence": 0.35,
            "human_damage": None,
            "damage_severity": _pick_severity(text),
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
        "你是电商售后工单分类器。判断用户遇到的是哪一类问题，只输出 JSON。\n\n"
        "可选类别（只能选一个）：\n"
        "质量问题：商品本身有问题或运输中受损（到手就碎、划痕、功能故障、用几天就坏）\n"
        "发错货：收到的和订单不一致（规格、颜色、型号、数量不对，收到别人的包裹）\n"
        "退换货申请：商品没毛病，就是不想要、尺码不合适、不喜欢、七天无理由\n"
        "维修/保修：询问或要求维修、保修、送修、返厂，通常用完一段时间才出问题\n"
        "物流未收到：已发货但没送到（停滞、超时、丢件、错投、显示签收却没收到）\n"
        "发票与凭证：开发票、补开、重开、改抬头、要开票凭证\n"
        "其他：无理诉求、纯情绪、闲聊、乱码、要求转人工、催发货改地址\n\n"
        "判断要点：\n"
        "- 到手就坏的算质量问题；用着才坏的算质量或维修，看用户是要求换退还是修\n"
        "- 用户自己选错尺码不算发错货\n"
        "- 还没发货就催，算其他（订单操作），不算物流\n"
        "- 特殊类目（食品、内衣、定制、虚拟）如果只是不喜欢，仍算退换货申请，不要自行判定合规\n\n"
        "食品、饮品类的边界（重要）：\n"
        "- 说味道不对、发酸、发苦、发霉、有异味、变质、喝了不舒服、和以前买的不一样 —— "
        "这是对商品本身的质疑，判「质量问题」\n"
        "- 说太甜、太苦、不合口味、不喜欢这个味道、喝不惯 —— 这是主观偏好，判「退换货申请」\n"
        "- 两者都提到时，只要指向商品异常（变质、异味、味道不对），就判「质量问题」\n"
        "- 例：'咖啡很难喝，喝起来味道不对' -> 质量问题（味道不对是商品异常）\n"
        "- 例：'咖啡太苦了，我不喜欢这个口味' -> 退换货申请（主观偏好）\n"
        "- 例：'咖啡有股霉味，喝着发酸' -> 质量问题（变质）\n\n"
        '输出：{"problem_type":"类别","confidence":0.0到1.0,"human_damage":true/false/null,'
        '"severity":"严重/轻微/null","reason":"一句话理由"}'
    )

    started = time.perf_counter()
    result = llm_client.chat_json(system_prompt, f"工单文本：{text}")
    data = result.data

    problem_type = str(data.get("problem_type", "")).strip()
    if problem_type not in PROBLEM_TYPES:
        return None

    confidence = float(data.get("confidence", 0) or 0)
    confidence = max(0.0, min(1.0, confidence))
    human_damage = data.get("human_damage")
    if human_damage is not None:
        human_damage = bool(human_damage)

    return {
        "problem_type": problem_type,
        "confidence": round(confidence, 4),
        "human_damage": human_damage,
        "damage_severity": data.get("severity") if data.get("severity") in ("严重", "轻微") else _pick_severity(text),
        "need_human": confidence < settings.ai_confidence_threshold,
        "reason": str(data.get("reason") or ""),
        "source": "llm",
        "duration_ms": int((time.perf_counter() - started) * 1000),
        "model": result.model,
    }


def classify_problem(description: str, expected_resolution: str | None = None) -> dict[str, Any]:
    """返回问题类型判定结果。优先级：Jev → DeepSeek → 关键词规则，永远不抛异常。"""
    text = f"{description} {expected_resolution or ''}".strip()

    if _jev_available():
        try:
            result = _classify_by_jev(text)
            if result is not None:
                return result
        except Exception as exc:
            fallback = _classify_by_rules(text)
            fallback["reason"] = f"Jev 调用失败，已退回规则：{type(exc).__name__}"
            return fallback

    try:
        result = _classify_by_llm(text)
        if result is not None:
            return result
    except Exception as exc:
        fallback = _classify_by_rules(text)
        fallback["reason"] = f"LLM 调用失败，已退回规则：{type(exc).__name__}"
        return fallback

    return _classify_by_rules(text)


__all__ = ["classify_problem", "PROBLEM_TYPES", "CRITERIA"]
