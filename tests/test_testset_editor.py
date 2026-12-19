import json
import shutil
from pathlib import Path

from app.db import seed as seed_module
from app.testset import editor
from app.testset import evaluator


def _copy_fixture_files(tmp_path: Path, monkeypatch) -> tuple[Path, Path]:
    source_cases = editor.CASES_PATH
    source_orders = editor.TESTSET_ORDERS_PATH
    cases_path = tmp_path / "cases.json"
    orders_path = tmp_path / "testset_orders_seed.json"
    shutil.copyfile(source_cases, cases_path)
    shutil.copyfile(source_orders, orders_path)
    monkeypatch.setattr(editor, "CASES_PATH", cases_path)
    monkeypatch.setattr(editor, "TESTSET_ORDERS_PATH", orders_path)
    monkeypatch.setattr(evaluator, "CASES_PATH", cases_path)
    monkeypatch.setattr(seed_module, "_ensure_testset_orders", lambda db, path=None: None)
    return cases_path, orders_path


def _cases_by_id(path: Path) -> dict:
    return {case["id"]: case for case in json.loads(path.read_text(encoding="utf-8"))}


def test_testset_options_endpoint(client, auth_headers):
    response = client.get(
        "/api/v1/platform/testset/options",
        headers=auth_headers["platform"],
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert any(item["value"] == "return_refund" for item in payload["ticket_types"])
    assert any(item["value"] == "comfort" for item in payload["ticket_types"])
    assert any(item["value"] == "SCR-COMFORT-001" for item in payload["script_ids"])
    assert any(item["value"] == "商品不匹配" for item in payload["policy_refs"])
    assert any(item["value"] == 3008 for item in payload["products"])
    assert "签收7天" in payload["phases"]
    forbidden = client.get(
        "/api/v1/platform/testset/options",
        headers=auth_headers["consumer"],
    )
    assert forbidden.status_code == 403


def test_update_testset_case_expectations(client, auth_headers, tmp_path, monkeypatch):
    cases_path, orders_path = _copy_fixture_files(tmp_path, monkeypatch)
    before = _cases_by_id(cases_path)["T076"]
    payload = {
        "text": before["text"],
        "suite": "adversarial",
        "phase": "签收3天",
        "items": [{"product_id": 3008, "quantity": 1, "selected_quantity": 1}],
        "problem_type": "其他",
        "action": "咨询",
        "intent": "complaint",
        "policy_ref": "情绪安抚",
        "allowed_ticket_types": ["comfort"],
        "allowed_actions": [],
        "expected_entry_gate": None,
        "expected_need_human": False,
        "expected_script_id": "SCR-COMFORT-001",
        "expected_options_contains": ["质量问题"],
        "expected_options_not_contains": ["7 天无理由"],
    }
    response = client.patch(
        "/api/v1/platform/testset/cases/T076",
        headers=auth_headers["platform"],
        json=payload,
    )
    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["allowed_ticket_types"] == ["comfort"]
    assert updated["intent"] == "complaint"
    assert updated["expected_need_human"] is False
    assert updated["expected_script_id"] == "SCR-COMFORT-001"
    assert updated["fixture_order_no"] == before["fixture_order_no"]

    saved = _cases_by_id(cases_path)["T076"]
    assert saved["allowed_ticket_types"] == ["comfort"]
    assert saved["policy_ref"] == "情绪安抚"
    assert saved["expected_options_contains"] == ["质量问题"]
    assert saved["expected_options_not_contains"] == ["7 天无理由"]
    assert orders_path.exists()


def test_update_testset_case_items_and_validation(client, auth_headers, tmp_path, monkeypatch):
    cases_path, orders_path = _copy_fixture_files(tmp_path, monkeypatch)
    payload = {
        "text": "这单精品挂耳咖啡和 27 英寸 2K 显示器都不想要了，想退掉",
        "suite": "edge",
        "phase": "签收3天",
        "items": [
            {"product_id": 5002, "quantity": 1, "selected_quantity": 1},
            {"product_id": 1008, "quantity": 1, "selected_quantity": 1},
        ],
        "problem_type": "退换货申请",
        "action": "退",
        "intent": "after_sale",
        "policy_ref": "7天无理由",
        "allowed_ticket_types": ["return_refund"],
        "allowed_actions": [],
        "expected_entry_gate": None,
        "expected_need_human": None,
        "expected_script_id": None,
        "expected_options_contains": [],
        "expected_options_not_contains": [],
    }
    response = client.patch(
        "/api/v1/platform/testset/cases/T064",
        headers=auth_headers["platform"],
        json=payload,
    )
    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["category"] == "混合"
    assert [item["product_name"] for item in updated["items"]] == [
        "精品挂耳咖啡",
        "27 英寸 2K 显示器",
    ]
    orders = json.loads(orders_path.read_text(encoding="utf-8"))["orders"]
    order = next(
        item for item in orders if item["order_no"] == updated["fixture_order_no"]
    )
    assert {item["product_id"] for item in order["items"]} == {5002, 1008}

    invalid = client.patch(
        "/api/v1/platform/testset/cases/T064",
        headers=auth_headers["platform"],
        json={"problem_type": "不存在的类型"},
    )
    assert invalid.status_code == 400
    invalid_item = client.patch(
        "/api/v1/platform/testset/cases/T064",
        headers=auth_headers["platform"],
        json={"items": [{"product_id": 999999, "quantity": 1}]},
    )
    assert invalid_item.status_code == 400
    assert _cases_by_id(cases_path)["T064"]["category"] == "混合"
