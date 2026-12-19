# -*- coding: utf-8 -*-
"""测试集用例编辑：下拉选项、字段校验、cases.json 持久化与测试订单同步。"""
from __future__ import annotations

import copy
import json
import os
import re
import threading
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.agents.problem_classifier import INTENTS
from app.core.constants import PROBLEM_TYPE_LABELS, TICKET_TYPE_LABELS
from app.core.taxonomy import (
    PROBLEM_TYPE_VALUES,
    TICKET_TYPE_VALUES,
    USER_ACTION_VALUES,
)
from app.knowledge import get_retriever
from app.models import Product
from app.testset import fixture_orders

ROOT = Path(__file__).resolve().parents[2]
CASES_PATH = ROOT / "app" / "testset" / "cases.json"
TESTSET_ORDERS_PATH = ROOT / "database" / "testset_orders_seed.json"

SUITES = [
    {"value": "golden", "label": "黄金集"},
    {"value": "edge", "label": "边缘情况"},
    {"value": "adversarial", "label": "对抗样本"},
    {"value": "known_issue", "label": "已知故障"},
]
SUITE_VALUES = {item["value"] for item in SUITES}
STANDARD_PHASES = [
    "未付款",
    "未发货",
    "在途",
    "签收3天",
    "签收7天",
    "签收8天",
    "签收10天",
    "签收15天",
    "签收16天",
    "签收40天",
    "签收400天",
]
ACTION_LABELS = {
    "催": "催发货",
    "改": "改信息",
    "取消": "取消订单",
    "换": "换货",
    "退": "退货/退款",
    "修": "维修",
    "开票": "开票",
    "咨询": "咨询",
    "澄清": "澄清",
    "拒绝": "拒绝",
    "无": "无诉求",
}
OPTION_SUGGESTIONS = ["7 天无理由", "转人工客服", "质量问题", "取消订单并退款"]

_lock = threading.Lock()


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def load_cases() -> list[dict[str, Any]]:
    return json.loads(CASES_PATH.read_text(encoding="utf-8"))


def _product_map(db: Session) -> dict[int, dict[str, Any]]:
    products = db.scalars(
        select(Product).options(selectinload(Product.skus)).order_by(Product.id)
    ).all()
    return {
        product.id: {
            "id": product.id,
            "name": product.name,
            "category": product.category,
            "skus": [
                {
                    "sku_id": sku.sku_id,
                    "spec": sku.spec,
                    "price": str(sku.price),
                }
                for sku in (product.skus or [])
            ],
        }
        for product in products
    }


def get_options(db: Session) -> dict[str, Any]:
    retriever = get_retriever()
    data = retriever.data
    product_map = _product_map(db)
    cases = load_cases()
    phases = list(
        dict.fromkeys(
            [*STANDARD_PHASES, *[str(case.get("phase") or "") for case in cases]]
        )
    )
    phases = [phase for phase in phases if phase]
    script_options = [
        {
            "value": script.script_id,
            "label": f"{script.script_id} · {script.title or ''}".strip(" ·"),
        }
        for script in data.scripts
    ]
    policy_refs = sorted({doc.policy_ref for doc in data.policies})
    suggestions = list(OPTION_SUGGESTIONS)
    for case in cases:
        for key in ("expected_options_contains", "expected_options_not_contains"):
            for value in case.get(key) or []:
                text = str(value or "").strip()
                if text and text not in suggestions:
                    suggestions.append(text)
    return {
        "suites": SUITES,
        "phases": phases,
        "categories": ["数码", "服饰", "食品", "混合"],
        "problem_types": [
            {"value": value, "label": PROBLEM_TYPE_LABELS.get(value, value)}
            for value in sorted(PROBLEM_TYPE_VALUES)
        ],
        "actions": [
            {"value": value, "label": ACTION_LABELS.get(value, value)}
            for value in sorted(USER_ACTION_VALUES)
        ],
        "intents": [
            {"value": value, "label": value}
            for value in INTENTS
        ],
        "ticket_types": [
            {"value": value, "label": TICKET_TYPE_LABELS.get(value, value)}
            for value in sorted(TICKET_TYPE_VALUES)
        ],
        "policy_refs": [{"value": value, "label": value} for value in policy_refs],
        "script_ids": script_options,
        "entry_gates": [
            {"value": "", "label": "不校验"},
            {"value": "reject", "label": "入口拦截（422）"},
        ],
        "need_human_options": [
            {"value": "", "label": "不校验"},
            {"value": "true", "label": "是"},
            {"value": "false", "label": "否"},
        ],
        "products": [
            {
                "value": product["id"],
                "label": f"{product['name']}（{product['category']}）",
                "name": product["name"],
                "category": product["category"],
                "skus": product["skus"],
            }
            for product in product_map.values()
        ],
        "option_suggestions": suggestions,
    }


def _validate_phase(phase: str) -> None:
    if phase in STANDARD_PHASES or re.fullmatch(r"签收\d+天", phase):
        return
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=f"不支持的订单阶段：{phase}",
    )


def _normalize_items(
    raw_items: list[dict[str, Any]],
    product_map: dict[int, dict[str, Any]],
) -> list[dict[str, Any]]:
    if not raw_items:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="订单商品 items 不能为空",
        )
    items: list[dict[str, Any]] = []
    for raw in raw_items:
        product_id = int(raw.get("product_id") or 0)
        product = product_map.get(product_id)
        if product is None or not product["skus"]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"商品不存在或没有可选 SKU：{product_id}",
            )
        quantity = int(raw.get("quantity") or 1)
        selected = raw.get("selected_quantity")
        selected = quantity if selected is None else int(selected)
        if quantity < 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="商品数量必须大于 0",
            )
        if selected < 0 or selected > quantity:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="勾选数量必须在 0 和购买数量之间",
            )
        items.append(
            {
                "product_id": product_id,
                "product_name": product["name"],
                "category": product["category"],
                "sku_id": product["skus"][0]["sku_id"],
                "quantity": quantity,
                "selected_quantity": selected,
            }
        )
    return items


def _validate_choice(value: Any, allowed: set[str], field: str) -> None:
    if value is None:
        return
    if str(value) not in allowed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{field} 不支持的值：{value}",
        )


def _validate_list(values: Any, allowed: set[str], field: str) -> list[str]:
    if not isinstance(values, list):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{field} 必须是数组",
        )
    result: list[str] = []
    for value in values:
        text = str(value or "").strip()
        if not text:
            continue
        if text not in allowed:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"{field} 不支持的值：{text}",
            )
        if text not in result:
            result.append(text)
    return result


def _normalize_text_list(values: Any, field: str) -> list[str]:
    if not isinstance(values, list):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{field} 必须是数组",
        )
    result: list[str] = []
    for value in values:
        text = str(value or "").strip()
        if text and text not in result:
            result.append(text)
    return result


def update_case(
    db: Session,
    case_id: str,
    updates: dict[str, Any],
) -> dict[str, Any]:
    retriever = get_retriever()
    data = retriever.data
    policy_refs = {doc.policy_ref for doc in data.policies}
    script_ids = {script.script_id for script in data.scripts}

    with _lock:
        cases = load_cases()
        index = next(
            (idx for idx, case in enumerate(cases) if str(case.get("id")) == str(case_id)),
            None,
        )
        if index is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="测试用例不存在",
            )
        old_cases = copy.deepcopy(cases)
        case = cases[index]
        product_map = _product_map(db)

        if "text" in updates:
            text = str(updates.get("text") or "").strip()
            if not text:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="问题描述不能为空",
                )
            case["text"] = text[:2000]
        if "suite" in updates:
            suite = str(updates.get("suite") or "").strip()
            _validate_choice(suite, SUITE_VALUES, "suite")
            case["suite"] = suite
        if "phase" in updates:
            phase = str(updates.get("phase") or "").strip()
            _validate_phase(phase)
            case["phase"] = phase
        if "items" in updates:
            items = _normalize_items(list(updates.get("items") or []), product_map)
            case["items"] = items
            categories = {item["category"] for item in items}
            case["category"] = next(iter(categories)) if len(categories) == 1 else "混合"

        for field, allowed in (
            ("problem_type", PROBLEM_TYPE_VALUES),
            ("action", USER_ACTION_VALUES),
            ("intent", set(INTENTS)),
            ("policy_ref", policy_refs),
            ("expected_script_id", script_ids),
        ):
            if field not in updates:
                continue
            value = updates.get(field)
            if value is None or str(value).strip() == "":
                if field in {"problem_type", "action"}:
                    case[field] = None
                else:
                    case.pop(field, None)
                continue
            text = str(value).strip()
            _validate_choice(text, allowed, field)
            case[field] = text

        if "allowed_ticket_types" in updates:
            case["allowed_ticket_types"] = _validate_list(
                updates.get("allowed_ticket_types"),
                set(TICKET_TYPE_VALUES),
                "allowed_ticket_types",
            )
        if "allowed_actions" in updates:
            case["allowed_actions"] = _validate_list(
                updates.get("allowed_actions"),
                set(USER_ACTION_VALUES),
                "allowed_actions",
            )
        if "expected_entry_gate" in updates:
            value = updates.get("expected_entry_gate")
            if value is None or str(value).strip() == "":
                case.pop("expected_entry_gate", None)
            else:
                text = str(value).strip()
                if text != "reject":
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="expected_entry_gate 仅支持 reject 或不校验",
                    )
                case["expected_entry_gate"] = text
        if "expected_need_human" in updates:
            value = updates.get("expected_need_human")
            if value is None:
                case.pop("expected_need_human", None)
            elif isinstance(value, bool):
                case["expected_need_human"] = value
            else:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="expected_need_human 必须是布尔值或 null",
                )
        for field in ("expected_options_contains", "expected_options_not_contains"):
            if field not in updates:
                continue
            values = _normalize_text_list(updates.get(field), field)
            if values:
                case[field] = values
            else:
                case.pop(field, None)

        # 重建/同步专用测试订单映射
        try:
            existing_payload = json.loads(
                TESTSET_ORDERS_PATH.read_text(encoding="utf-8")
            )
        except FileNotFoundError:
            existing_payload = {"orders": []}
        old_orders = list(existing_payload.get("orders") or [])
        new_orders = fixture_orders.ensure_fixture_orders(
            cases,
            product_map,
            old_cases=old_cases,
            existing_orders=old_orders,
        )
        _atomic_write(
            CASES_PATH,
            json.dumps(cases, ensure_ascii=False, indent=2) + "\n",
        )
        orders_changed = old_orders != new_orders
        if orders_changed:
            _atomic_write(
                TESTSET_ORDERS_PATH,
                json.dumps({"orders": new_orders}, ensure_ascii=False, indent=2) + "\n",
            )
            from app.db.seed import _ensure_testset_orders

            _ensure_testset_orders(db, path=TESTSET_ORDERS_PATH)
            db.commit()
        return copy.deepcopy(case)


__all__ = ["get_options", "update_case", "load_cases", "CASES_PATH", "TESTSET_ORDERS_PATH"]
