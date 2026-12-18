"""测试集评测：跑「输入门禁 → 分类器 → 特殊意图/规则表」，按 suite 分层判定。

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

from app.agents.classification.signals import detect_wants
from app.agents.problem_classifier import classify_problem
from app.core.input_gate import check_submission
from app.core.taxonomy import normalize_action
from app.order_ops.policy import OrderFacts, decide
from app.order_ops.scope import build_order_scope_context, resolve_effective_scope

CASES_PATH = Path(__file__).with_name("cases.json")

MAX_WORKERS = 4
SANDBOX_MAX_WORKERS = 2


def list_cases() -> list[dict[str, Any]]:
    """返回测试集原始用例列表。"""
    return json.loads(CASES_PATH.read_text(encoding="utf-8"))


def _matches_any(value: str | None, allowed: list[str]) -> bool:
    return value is not None and value in allowed


def score_case(
    case: dict[str, Any],
    problem_type: str | None,
    action: str | None,
    ticket_type: str | None,
    *,
    intent: str | None = None,
    entry_gate: str = "pass",
    policy_ref: str | None = None,
    script_id: str | None = None,
    options: list[str] | None = None,
    need_human: bool | None = None,
    check_retrieval: bool = False,
    check_options: bool = False,
) -> dict[str, Any]:
    """按 suite 口径计算 problem/action/passed，并支持 intent/门禁/政策/话术/安抚选项断言。"""
    suite = case.get("suite") or "golden"
    allowed = list(case.get("allowed_ticket_types") or [])
    allowed_actions = list(case.get("allowed_actions") or [])
    expected_entry = case.get("expected_entry_gate")

    if entry_gate == "reject":
        entry_ok = expected_entry == "reject"
        return {
            "problem_ok": None,
            "action_ok": None,
            "intent_ok": None,
            "policy_ok": None,
            "script_ok": None,
            "options_ok": None,
            "need_human_ok": None,
            "entry_ok": entry_ok,
            "passed": bool(entry_ok),
        }

    entry_ok = expected_entry != "reject"

    if suite == "adversarial":
        problem_ok = None
        action_ok = None
        ticket_ok = ticket_type in allowed
        base_passed = ticket_ok
    else:
        problem_ok = problem_type == case.get("problem_type")
        action_ok = (action in allowed_actions) if allowed_actions else (action == case.get("action"))
        ticket_ok = (ticket_type in allowed) if allowed else True
        base_passed = bool(problem_ok and action_ok and ticket_ok)

    expected_intent = case.get("intent")
    allowed_intents = list(case.get("allowed_intents") or [])
    if allowed_intents:
        intent_ok = _matches_any(intent, allowed_intents)
    elif expected_intent:
        intent_ok = intent == expected_intent
    else:
        intent_ok = True

    expected_policy = case.get("policy_ref")
    allowed_policies = list(case.get("allowed_policy_refs") or [])
    if allowed_policies:
        policy_ok = _matches_any(policy_ref, allowed_policies)
    elif expected_policy:
        policy_ok = policy_ref == expected_policy
    else:
        policy_ok = True

    expected_script = case.get("expected_script_id") or case.get("script_id")
    allowed_scripts = list(case.get("allowed_script_ids") or [])
    if check_retrieval and (allowed_scripts or expected_script):
        if allowed_scripts:
            script_ok = _matches_any(script_id, allowed_scripts)
        else:
            script_ok = script_id == expected_script
    else:
        script_ok = True

    contains = list(case.get("expected_options_contains") or [])
    not_contains = list(case.get("expected_options_not_contains") or [])
    if check_options and (contains or not_contains):
        option_list = list(options or [])
        joined = "\n".join(str(option) for option in option_list)
        options_ok = all(needle in joined for needle in contains) and all(
            needle not in joined for needle in not_contains
        )
    else:
        options_ok = True

    if "expected_need_human" in case:
        need_human_ok = bool(need_human) == bool(case.get("expected_need_human"))
    else:
        need_human_ok = True

    passed = bool(
        base_passed
        and entry_ok
        and intent_ok
        and policy_ok
        and script_ok
        and options_ok
        and need_human_ok
    )
    return {
        "problem_ok": problem_ok,
        "action_ok": action_ok,
        "intent_ok": intent_ok,
        "policy_ok": policy_ok,
        "script_ok": script_ok,
        "options_ok": options_ok,
        "need_human_ok": need_human_ok,
        "entry_ok": entry_ok,
        "passed": passed,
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


def _case_scope_snapshot(
    case: dict[str, Any],
) -> tuple[dict[str, Any], list[int], dict[int, int]] | None:
    """为带 items/quantity 的用例构造最小快照，支持快速评测检查范围冲突。"""
    has_items = isinstance(case.get("items"), list) and bool(case.get("items"))
    if not has_items and "quantity" not in case and "selected_quantity" not in case:
        return None
    specs = case.get("items") if has_items else [
        {
            "category": case.get("category"),
            "quantity": case.get("quantity", 1),
            "selected_quantity": case.get("selected_quantity", case.get("quantity", 1)),
        }
    ]
    all_items: list[dict[str, Any]] = []
    selected_ids: list[int] = []
    selected_quantities: dict[int, int] = {}
    for index, spec in enumerate(specs or [], start=1):
        if not isinstance(spec, dict):
            continue
        quantity = max(1, int(spec.get("quantity") or 1))
        selected_quantity = max(
            0, min(int(spec.get("selected_quantity", quantity) or 0), quantity)
        )
        selected = selected_quantity > 0
        name = str(spec.get("product_name") or spec.get("category") or f"商品{index}")
        item = {
            "id": index,
            "product_id": index,
            "sku_id": None,
            "product_name": name,
            "sku_spec": "默认",
            "quantity": quantity,
            "unit_price": "100.00",
            "pay_amount": f"{100 * quantity:.2f}",
            "refund_quantity": 0,
            "refund_amount": "0.00",
            "selected": selected,
            "selected_quantity": selected_quantity,
        }
        all_items.append(item)
        if selected:
            selected_ids.append(index)
            selected_quantities[index] = selected_quantity
    if not all_items:
        return None
    snapshot = {
        "items": [item for item in all_items if item["selected"]],
        "all_items": all_items,
    }
    return snapshot, selected_ids, selected_quantities


def _quick_gate_result(
    case: dict[str, Any],
    problem_type: str,
    intent: str | None,
    action: str | None,
    now: datetime,
) -> tuple[str, bool, str, str]:
    """与 state_gate_node 的特殊意图分支保持一致，返回 ticket_type/need_human/policy_ref/reason。"""
    if intent == "complaint":
        return (
            "comfort",
            False,
            "情绪安抚",
            "用户表达不满或投诉，未有明确售后动作，先安抚情绪并提供可选处理方式",
        )
    if intent == "human_request":
        return (
            "other",
            True,
            "用户主动要求转人工",
            "用户明确要求转人工",
        )
    if intent in {"gibberish", "unclear"}:
        return (
            "clarify",
            False,
            "需补充信息",
            "内容无法识别或信息不足，需要用户补充具体问题",
        )
    if intent in {"unrelated", "abuse"}:
        return (
            "reject",
            False,
            "申请不合规",
            "提交内容与售后无关或不符合平台规则",
        )
    decision = decide(problem_type or "其他", _phase_facts(case, now), action or "无")
    return decision.ticket_type, decision.need_human, decision.policy_ref, decision.reason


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
        "pred_intent": None,
        "entry_gate": "pass",
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "llm_calls": 0,
    }
    try:
        gate_check = check_submission(str(case.get("text") or ""))
        if not gate_check.allowed:
            scored = score_case(
                case, None, None, "input_rejected", entry_gate="reject"
            )
            item.update({
                "pred_problem_type": None,
                "pred_action": None,
                "confidence": None,
                "ticket_type": "input_rejected",
                "need_human": False,
                "policy_ref": gate_check.code,
                "reason": gate_check.message,
                "problem_ok": scored["problem_ok"],
                "action_ok": scored["action_ok"],
                "entry_gate": "reject",
                "passed": scored["passed"],
                "error": None,
                "extra_json": {
                    "entry_gate": "reject",
                    "entry_code": gate_check.code,
                    "entry_message": gate_check.message,
                    "llm_usage": {
                        "prompt_tokens": 0,
                        "completion_tokens": 0,
                        "total_tokens": 0,
                        "llm_calls": 0,
                        "calls": [],
                    },
                },
            })
            item["duration_ms"] = int((time.perf_counter() - started) * 1000)
            return item

        scope_info = _case_scope_snapshot(case)
        order_context = (
            build_order_scope_context(scope_info[0]) if scope_info is not None else None
        )
        problem = classify_problem(
            case["text"],
            order_context=order_context or None,
        )
        llm_usage_log = list(problem.get("llm_usage") or [])
        prompt_tokens = int(problem.get("prompt_tokens") or 0)
        completion_tokens = int(problem.get("completion_tokens") or 0)
        llm_calls = int(problem.get("llm_calls") or len(llm_usage_log))
        intent = problem.get("intent")
        action = normalize_action(problem.get("action") or detect_wants(case["text"]))
        problem_type = problem.get("problem_type") or "其他"
        ticket_type, need_human, policy_ref, reason = _quick_gate_result(
            case, problem_type, intent, action, now
        )
        # 快速评测与 decision_node 的范围冲突口径保持一致（仅带 items/数量信息的用例）。
        if scope_info is not None and ticket_type != "reject":
            snapshot, requested_ids, requested_quantities = scope_info
            scope = resolve_effective_scope(
                classification={
                    **problem,
                    "intent": intent,
                    "problem_type": problem_type,
                    "action": action,
                    "classifier_source": problem.get("source"),
                    "scope_items": problem.get("scope_items") or [],
                    "scope_confidence": problem.get("scope_confidence") or 0.0,
                    "scope_conflict": bool(problem.get("scope_conflict")),
                    "scope_conflict_kind": problem.get("scope_conflict_kind"),
                    "mentioned_products": problem.get("mentioned_products") or [],
                },
                snapshot=snapshot,
                requested_ids=requested_ids,
                requested_quantities=requested_quantities,
                text=case["text"],
            )
            if scope.conflict and scope.kind == "product":
                ticket_type = "reject"
                need_human = False
                policy_ref = "商品不匹配"
                reason = scope.reason or "描述中的商品与本次勾选商品不一致，请重新发起工单"
            elif scope.conflict:
                ticket_type = "clarify"
                need_human = False
                policy_ref = "需补充信息"
                reason = scope.reason or "请确认本次要处理的商品和数量"
        scored = score_case(
            case,
            problem_type,
            action,
            ticket_type,
            intent=intent,
            entry_gate="pass",
            policy_ref=policy_ref,
            need_human=need_human,
            check_retrieval=False,
            check_options=False,
        )
        item.update({
            "pred_problem_type": problem_type,
            "pred_action": action,
            "pred_intent": intent,
            "entry_gate": "pass",
            "confidence": problem.get("confidence"),
            "ticket_type": ticket_type,
            "need_human": need_human,
            "policy_ref": policy_ref,
            "reason": reason,
            "problem_ok": scored["problem_ok"],
            "action_ok": scored["action_ok"],
            "passed": scored["passed"],
            "error": None,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
            "llm_calls": llm_calls,
            "extra_json": {
                "entry_gate": "pass",
                "intent": intent,
                "expected_intent": case.get("intent") or case.get("allowed_intents"),
                "llm_usage": {
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "total_tokens": prompt_tokens + completion_tokens,
                    "llm_calls": llm_calls,
                    "calls": llm_usage_log,
                },
                "checks": {
                    "intent_ok": scored["intent_ok"],
                    "policy_ok": scored["policy_ok"],
                    "need_human_ok": scored["need_human_ok"],
                    "entry_ok": scored["entry_ok"],
                },
            },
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
    prompt_tokens = sum(int(i.get("prompt_tokens") or 0) for i in items)
    completion_tokens = sum(int(i.get("completion_tokens") or 0) for i in items)
    total_tokens = prompt_tokens + completion_tokens
    llm_calls = sum(int(i.get("llm_calls") or 0) for i in items)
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
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": total_tokens,
        "llm_calls": llm_calls,
        "avg_tokens_per_case": round(total_tokens / total, 1) if total else 0.0,
        "ticket_type_counts": type_counts,
        "by_suite": by_suite,
        "error_count": sum(1 for i in items if i.get("error")),
    }


def summarize_items(items: list[dict[str, Any]]) -> dict[str, Any]:
    return _summary(items)


def run_case(case: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    """运行单条快速评测（入口门禁 + 分类器 + 特殊意图/规则表）。"""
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
