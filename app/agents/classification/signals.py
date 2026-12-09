# -*- coding: utf-8 -*-
"""轻量文本信号：用户诉求和情绪。分类 Agent 与旧流水线共用。"""
from __future__ import annotations

EMOTION_HINTS = {
    "angry": ("气死", "什么破", "垃圾", "投诉", "差评", "太差", "！"),
    "anxious": ("急", "明天", "赶紧", "尽快", "都几天"),
}


def detect_emotion(text: str) -> str:
    if any(word in text for word in EMOTION_HINTS["angry"]):
        return "angry"
    if any(word in text for word in EMOTION_HINTS["anxious"]):
        return "anxious"
    return "calm"


def detect_wants(text: str) -> str:
    if any(word in text for word in ("取消订单", "取消吧", "拦截", "不想要了帮我取消")):
        return "取消"
    if any(
        word in text
        for word in (
            "改地址", "地址写错", "地址填错", "改收货", "换地址", "更改地址",
            "修改地址", "改一下地址", "地址改", "改成", "改到", "更改",
            "改规格", "换个颜色", "换个尺码", "改型号",
        )
    ):
        return "改"
    if any(word in text for word in ("换", "换货", "换新", "换一个", "补发", "重新发")):
        return "换"
    if any(word in text for word in ("退货", "退款", "退钱", "退掉", "不想要")):
        return "退"
    if any(word in text for word in ("维修", "保修", "修一下", "送修", "返厂")):
        return "修"
    if any(word in text for word in ("赔", "补偿", "精神损失")):
        return "赔"
    if any(
        word in text
        for word in (
            "催", "快点", "快发", "赶紧发", "赶紧", "什么时候发",
            "什么时候能发", "还不发", "没发货",
        )
    ):
        return "催"
    if any(word in text for word in ("发票", "开票")):
        return "开票"
    return "未表态"


__all__ = ["EMOTION_HINTS", "detect_emotion", "detect_wants"]
