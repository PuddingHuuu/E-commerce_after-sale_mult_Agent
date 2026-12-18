"""测试集评测：跑「分类器 → 规则表」，按 suite 分层判定。

四层结构：
  golden       黄金集：语义清晰、唯一答案，回归基线
  edge         边缘情况：天数/类目/阶段的临界点
  adversarial  对抗样本：乱码/提示注入/违规诉求，按"可接受结果集合"判定
  known_issue  已知故障：历史真实 bug 的回归用例

不建工单、不写数据库，纯函数级评测；可重复运行、互不影响。
"""
from __future__ import annotations

import json
import re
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
SANDBOX_MAX_WORKERS = 2


def list_cases() -> list[dict[str, Any]]:
    """返回测试集原始用例列表。"""
    return json.loads(CASES_PATH.read_text(encoding="utf-8"))


def score_case(
    case: dict[str, Any],
    problem_type: str | None,
    action: str | None,
    ticket_type: str | None,
) -> dict[str, Any]:
    """按 suite 口径计算 problem_ok / action_ok / passed。"""
    suite = case.get("suite") or "golden"
    allowed = list(case.get("allowed_ticket_types") or [])
    allowed_actions = list(case.get("allowed_actions") or [])
    if suite == "adversarial":
        return {
            "problem_ok": None,
            "action_ok": None,
            "passed": ticket_type in allowed,
        }
    problem_ok = problem_type == case.get("problem_type")
    action_ok = (action in allowed_actions) if allowed_actions else (action == case.get("action"))
    ticket_ok = (ticket_type in allowed) if allowed else True
    return {
        "problem_ok": problem_ok,
        "action_ok": action_ok,
        "passed": bool(problem_ok and action_ok and ticket_ok),
    }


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
    elif phase == "未发货":
        pass
    elif phase == "在途":
        kw.update(order_status="shipped", shipping_status="shipped",
                  shipped_at=now - timedelta(days=2))
    elif phase.startswith("签收"):
        match = re.match(r"签收(\d+)天", phase)
        days = int(match.group(1)) if match else 3
        status = "completed" if days > 15 else "received"
        kw.update(order_status=status, shipping_status="delivered",
                  received_at=now - timedelta(days=days),
                  shipped_at=now - timedelta(days=days + 2))
    return OrderFacts(**kw)


def _run_one(case: dict[str, Any], now: datetime) -> dict[str, Any]:
    started = time.perf_counter()
    suite = case.get("suite") or "golden"
    allowed = list(case.get("allowed_ticket_types") or [])
    allowed_actions = list(case.get("allowed_actions") or [])
    item: dict[str, Any] = {
        "id": case.get("id"),
        "suite": suite,
        "issue_ref": case.get("issue_ref"),
        "text": case.get("text"),
        "phase": case.get("phase"),
        "category": case.get("category"),
        "source": case.get("source"),
        "expected_problem_type": case.get("problem_type"),
        "expected_action": case.get("action"),
        "allowed_ticket_types": allowed,
        "allowed_actions": allowed_actions,
    }
    try:
        problem = classify_problem(case["text"])
        action = normalize_action(problem.get("action"))
        decision = decide(problem.get("problem_type") or "其他", _phase_facts(case, now), action)
        ticket_type = decision.ticket_type
        scored = score_case(case, problem.get("problem_type"), action, ticket_type)
        item.update({
            "pred_problem_type": problem.get("problem_type"),
            "pred_action": action,
            "confidence": problem.get("confidence"),
            "ticket_type": ticket_type,
            "need_human": decision.need_human,
            "policy_ref": decision.policy_ref,
            "reason": decision.reason,
            "problem_ok": scored["problem_ok"],
            "action_ok": scored["action_ok"],
            "passed": scored["passed"],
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
            "problem_ok": None,
            "action_ok": None,
            "passed": False,
            "error": f"{type(exc).__name__}: {exc}",
        })
    item["duration_ms"] = int((time.perf_counter() - started) * 1000)
    return item


def _summary(items: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(items)
    passed = sum(1 for i in items if i.get("passed"))
    # 只有非对抗样本参与"问题类型/动作"命中率统计
    judged = [i for i in items if i.get("problem_ok") is not None]
    problem_ok = sum(1 for i in judged if i.get("problem_ok"))
    action_ok = sum(1 for i in judged if i.get("action_ok"))
    need_human = sum(1 for i in items if i.get("need_human"))
    type_counts: dict[str, int] = {}
    for i in items:
        key = str(i.get("ticket_type") or "error")
        type_counts[key] = type_counts.get(key, 0) + 1

    by_suite: dict[str, dict[str, Any]] = {}
    for i in items:
        s = str(i.get("suite") or "golden")
        row = by_suite.setdefault(s, {"total": 0, "passed": 0})
        row["total"] += 1
        if i.get("passed"):
            row["passed"] += 1
    for row in by_suite.values():
        row["pass_rate"] = round(row["passed"] / row["total"], 4) if row["total"] else 0.0

    return {
        "total": total,
        "passed": passed,
        "pass_rate": round(passed / total, 4) if total else 0.0,
        "problem_ok": problem_ok,
        "problem_accuracy": round(problem_ok / len(judged), 4) if judged else 0.0,
        "judged": len(judged),
        "action_ok": action_ok,
        "action_accuracy": round(action_ok / len(judged), 4) if judged else 0.0,
        "need_human": need_human,
        "ticket_type_counts": type_counts,
        "by_suite": by_suite,
        "error_count": sum(1 for i in items if i.get("error")),
    }


def summarize_items(items: list[dict[str, Any]]) -> dict[str, Any]:
    return _summary(items)


def run_case(case: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    """运行单条快速评测（分类器 + 规则表）。"""
    return _run_one(case, now or datetime.now())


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
