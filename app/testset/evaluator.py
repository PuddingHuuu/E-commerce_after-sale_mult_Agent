"""测试集评测：对固定的 66 条用例跑「分类器 → 规则表」，输出逐条结果与汇总。

不建工单、不写数据库，纯函数级评测；可重复运行、互不影响。
"""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from app.agents.problem_classifier import classify_problem
from app.core.taxonomy import normalize_action
from app.order_ops.policy import OrderFacts, decide

CASES_PATH = Path(__file__).with_name("cases.json")

MAX_WORKERS = 4


def list_cases() -> list[dict[str, Any]]:
    """返回测试集原始用例列表。"""
    return json.loads(CASES_PATH.read_text(encoding="utf-8"))


def _phase_facts(case: dict[str, Any], now: datetime) -> OrderFacts:
    """按用例里的订单阶段构造订单事实（内存对象，不查库）。"""
    phase = case.get("phase", "未发货")
    category = case.get("category") or "普通"
    kw: dict[str, Any] = {
        "payment_status": "paid",
        "order_status": "pending_shipment",
        "shipping_status": "unshipped",
        "received_at": None,
        "shipped_at": None,
        "updated_at": now - timedelta(days=1),
        "paid_amount": 299.0,
        "product_names": [category],
        "category_hint": category,
        "now": now,
    }
    if phase == "未付款":
        kw.update(payment_status="unpaid", order_status="pending_payment")
    elif phase == "在途":
        kw.update(order_status="shipped", shipping_status="shipped",
                  shipped_at=now - timedelta(days=2))
    elif phase == "签收3天":
        kw.update(order_status="received", shipping_status="delivered",
                  received_at=now - timedelta(days=3), shipped_at=now - timedelta(days=5))
    elif phase == "签收10天":
        kw.update(order_status="received", shipping_status="delivered",
                  received_at=now - timedelta(days=10), shipped_at=now - timedelta(days=12))
    elif phase == "签收40天":
        kw.update(order_status="completed", shipping_status="delivered",
                  received_at=now - timedelta(days=40), shipped_at=now - timedelta(days=42))
    return OrderFacts(**kw)


def _run_one(case: dict[str, Any], now: datetime) -> dict[str, Any]:
    started = time.perf_counter()
    item: dict[str, Any] = {
        "id": case.get("id"),
        "text": case.get("text"),
        "phase": case.get("phase"),
        "category": case.get("category"),
        "source": case.get("source"),
        "expected_problem_type": case.get("problem_type"),
        "expected_action": case.get("action"),
    }
    try:
        problem = classify_problem(case["text"])
        action = normalize_action(problem.get("action"))
        decision = decide(problem.get("problem_type") or "其他", _phase_facts(case, now), action)
        item.update({
            "pred_problem_type": problem.get("problem_type"),
            "pred_action": action,
            "confidence": problem.get("confidence"),
            "ticket_type": decision.ticket_type,
            "need_human": decision.need_human,
            "policy_ref": decision.policy_ref,
            "reason": decision.reason,
            "problem_ok": problem.get("problem_type") == case.get("problem_type"),
            "action_ok": action == case.get("action"),
            "error": None,
        })
    except Exception as exc:  # noqa: BLE001
        item.update({
            "pred_problem_type": None,
            "pred_action": None,
            "confidence": None,
            "ticket_type": None,
            "need_human": None,
            "policy_ref": None,
            "reason": None,
            "problem_ok": False,
            "action_ok": False,
            "error": f"{type(exc).__name__}: {exc}",
        })
    item["duration_ms"] = int((time.perf_counter() - started) * 1000)
    return item


def _summary(items: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(items)
    problem_ok = sum(1 for i in items if i.get("problem_ok"))
    action_ok = sum(1 for i in items if i.get("action_ok"))
    need_human = sum(1 for i in items if i.get("need_human"))
    type_counts: dict[str, int] = {}
    for i in items:
        key = str(i.get("ticket_type") or "error")
        type_counts[key] = type_counts.get(key, 0) + 1
    return {
        "total": total,
        "problem_ok": problem_ok,
        "problem_accuracy": round(problem_ok / total, 4) if total else 0.0,
        "action_ok": action_ok,
        "action_accuracy": round(action_ok / total, 4) if total else 0.0,
        "need_human": need_human,
        "ticket_type_counts": type_counts,
        "error_count": sum(1 for i in items if i.get("error")),
    }


def run_testset() -> dict[str, Any]:
    """跑全部用例，返回逐条结果与汇总。"""
    cases = list_cases()
    now = datetime.now()
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        items = list(pool.map(lambda c: _run_one(c, now), cases))
    return {
        "summary": _summary(items),
        "items": items,
        "duration_ms": int((time.perf_counter() - started) * 1000),
        "generated_at": now.strftime("%Y-%m-%d %H:%M:%S"),
    }
