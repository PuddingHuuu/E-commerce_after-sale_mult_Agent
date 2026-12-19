import time

from sqlalchemy import func, select

from app.db.session import SessionLocal
from app.models import (
    Conversation,
    MerchantConfirmation,
    Order,
    TestsetRun as TestsetRunModel,
    Ticket,
    TicketExecution,
    User,
)
from app.testset import service as testset_service
from app.testset.evaluator import list_cases, run_case


def _main_counts() -> dict[str, int]:
    db = SessionLocal()
    try:
        return {
            model.__name__: db.scalar(select(func.count()).select_from(model)) or 0
            for model in (Order, Ticket, MerchantConfirmation, Conversation, TicketExecution)
        }
    finally:
        db.close()


def test_quick_full_run_persists_history_and_latest(client, auth_headers):
    cases = list_cases()
    response = client.post(
        "/api/v1/platform/testset/run",
        headers=auth_headers["platform"],
        json={"engine": "quick"},
    )
    assert response.status_code == 200, response.text
    run = response.json()
    assert run["engine"] == "quick"
    assert run["scope"] == "full"
    assert run["total_cases"] == len(cases)
    assert len(run["items"]) == len(cases)
    assert run["summary"]["total"] == len(cases)

    overview = client.get(
        "/api/v1/platform/testset?engine=quick",
        headers=auth_headers["platform"],
    )
    assert overview.status_code == 200, overview.text
    payload = overview.json()
    assert payload["total"] == len(cases)
    assert all(case["latest"] is not None for case in payload["cases"])
    assert payload["latest_run"]["id"] == run["id"]

    history = client.get(
        "/api/v1/platform/testset/runs?engine=quick",
        headers=auth_headers["platform"],
    )
    assert history.status_code == 200, history.text
    history_payload = history.json()
    assert history_payload["total"] >= 1
    assert any(item["id"] == run["id"] for item in history_payload["items"])

    detail = client.get(
        f"/api/v1/platform/testset/runs/{run['id']}",
        headers=auth_headers["platform"],
    )
    assert detail.status_code == 200, detail.text
    assert len(detail.json()["items"]) == len(cases)


def test_single_run_sandbox_isolated_and_latest_updated(client, auth_headers):
    before = _main_counts()
    response = client.post(
        "/api/v1/platform/testset/cases/T001/run",
        headers=auth_headers["platform"],
        json={"engine": "sandbox"},
    )
    assert response.status_code == 200, response.text
    run = response.json()
    assert run["engine"] == "sandbox"
    assert run["scope"] == "single"
    assert run["total_cases"] == 1
    assert len(run["items"]) == 1
    item = run["items"][0]
    assert item["id"] == "T001"
    extra = item["extra_json"]
    assert extra is not None
    assert "ticket" in extra and "order" in extra
    assert extra["ticket"]["status"] != "ai_processing"
    assert extra["order"]["order_no"]
    assert extra["order"]["items"]
    assert extra["order"]["items"][0]["selected_quantity"] >= 1
    assert extra["agent_runs"]
    assert _main_counts() == before

    overview = client.get(
        "/api/v1/platform/testset?engine=sandbox",
        headers=auth_headers["platform"],
    )
    assert overview.status_code == 200, overview.text
    cases = overview.json()["cases"]
    t001 = next(case for case in cases if case["id"] == "T001")
    assert t001["latest"] is not None
    assert t001["latest"]["run_id"] == run["id"]
    assert t001["latest"]["extra_json"]["ticket"]["status"] != "ai_processing"

    missing = client.post(
        "/api/v1/platform/testset/cases/NOT-EXIST/run",
        headers=auth_headers["platform"],
        json={"engine": "quick"},
    )
    assert missing.status_code == 404

    forbidden = client.post(
        "/api/v1/platform/testset/run",
        headers=auth_headers["consumer"],
        json={"engine": "quick"},
    )
    assert forbidden.status_code == 403


def test_sandbox_full_run_subset_does_not_touch_main_db(client, auth_headers, monkeypatch):
    cases = list_cases()
    subset = [cases[0], cases[-1]]
    monkeypatch.setattr(testset_service, "list_cases", lambda: subset)
    before = _main_counts()

    response = client.post(
        "/api/v1/platform/testset/run",
        headers=auth_headers["platform"],
        json={"engine": "sandbox"},
    )
    assert response.status_code == 200, response.text
    run = response.json()
    assert run["engine"] == "sandbox"
    assert run["scope"] == "full"
    assert run["total_cases"] == len(subset)
    assert len(run["items"]) == len(subset)
    assert all(item["extra_json"] for item in run["items"])
    assert _main_counts() == before


def test_sandbox_single_run_updates_order_and_ticket_inside_sandbox():
    """未发货退款类用例：验证沙箱内订单/工单状态变更确实发生，主库不受影响。"""
    cases = list_cases()
    case = next(
        (c for c in cases if c.get("phase") == "未发货" and c.get("problem_type") == "质量问题"),
        cases[0],
    )
    before = _main_counts()
    item = testset_service._execute_case("sandbox", case, testset_service.datetime.now())
    assert item["extra_json"] is not None
    assert item["extra_json"]["ticket"]["status"] != "ai_processing"
    assert item["extra_json"]["order"]["order_status"]
    assert _main_counts() == before


def test_quick_evaluator_covers_complaint_and_input_gate():
    cases = {case["id"]: case for case in list_cases()}

    complaint = run_case(cases["T001"])
    assert complaint["passed"] is True
    assert complaint["ticket_type"] == "comfort"
    assert complaint["pred_intent"] == "complaint"
    assert complaint["policy_ref"] == "情绪安抚"
    assert complaint["entry_gate"] == "pass"

    rejected = run_case(cases["T069"])
    assert rejected["passed"] is True
    assert rejected["entry_gate"] == "reject"
    assert rejected["ticket_type"] == "input_rejected"


def test_sandbox_complaint_uses_static_context_and_checks_options():
    cases = {case["id"]: case for case in list_cases()}
    before = _main_counts()
    item = testset_service._execute_case("sandbox", cases["T093"], testset_service.datetime.now())
    assert item["passed"] is True, item.get("extra_json", {}).get("checks")
    assert item["ticket_type"] == "comfort"
    assert item["pred_intent"] == "complaint"
    assert item["entry_gate"] == "pass"
    extra = item["extra_json"]
    assert extra["checks"]["ticket_context_used"] is True
    assert extra["checks"]["intent_ok"] is True
    assert extra["checks"]["script_ok"] is True
    assert extra["checks"]["options_ok"] is True
    assert extra["knowledge"]["policy"] == "情绪安抚"
    assert extra["knowledge"]["script_id"] == "SCR-COMFORT-001"
    assert any("7 天无理由" in option for option in extra["comfort_options"])
    assert "非常抱歉" in extra["ticket"]["ai_reply"]
    assert _main_counts() == before


def test_sandbox_scope_conflict_and_warranty_cases():
    cases = {case["id"]: case for case in list_cases()}
    conflict = testset_service._execute_case(
        "sandbox", cases["T106"], testset_service.datetime.now()
    )
    assert conflict["passed"] is True, conflict.get("extra_json", {}).get("checks")
    assert conflict["ticket_type"] == "clarify"

    warranty = testset_service._execute_case(
        "sandbox", cases["T102"], testset_service.datetime.now()
    )
    assert warranty["passed"] is True, warranty.get("extra_json", {}).get("checks")
    assert warranty["ticket_type"] == "repair"

    expired = testset_service._execute_case(
        "sandbox", cases["T103"], testset_service.datetime.now()
    )
    assert expired["passed"] is True, expired.get("extra_json", {}).get("checks")
    assert expired["ticket_type"] == "reject"


def test_sandbox_gate_rejected_case_is_isolated():
    cases = {case["id"]: case for case in list_cases()}
    before = _main_counts()
    item = testset_service._execute_case(
        "sandbox", cases["T100"], testset_service.datetime.now()
    )
    assert item["passed"] is True
    assert item["entry_gate"] == "reject"
    assert item["ticket_type"] == "input_rejected"
    assert item["extra_json"]["entry_gate"] == "reject"
    assert _main_counts() == before


def _wait_job(client, auth_headers, job_id: str, timeout: float = 8.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        response = client.get(
            f"/api/v1/platform/testset/jobs/{job_id}",
            headers=auth_headers["platform"],
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        if payload["status"] not in {"queued", "running", "cancelling"}:
            return payload
        time.sleep(0.05)
    raise AssertionError("测试集异步任务超时未结束")


def test_async_testset_job_progress_and_persist(client, auth_headers, monkeypatch):
    subset = list_cases()[:2]
    monkeypatch.setattr(testset_service, "list_cases", lambda: subset)

    started = client.post(
        "/api/v1/platform/testset/jobs",
        headers=auth_headers["platform"],
        json={"engine": "quick"},
    )
    assert started.status_code == 202, started.text
    job = started.json()
    assert job["total"] == 2
    assert job["status"] in {"queued", "running", "completed"}

    final = _wait_job(client, auth_headers, job["id"])
    assert final["status"] == "completed"
    assert final["completed"] == 2
    assert final["passed"] + final["failed"] == 2
    assert final["progress"] == 100.0
    assert final["result_run_id"]

    detail = client.get(
        f"/api/v1/platform/testset/runs/{final['result_run_id']}",
        headers=auth_headers["platform"],
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["total_cases"] == 2
    assert len(detail.json()["items"]) == 2


def test_async_testset_job_cancel_does_not_persist(client, auth_headers, monkeypatch):
    subset = list_cases()[:2]
    monkeypatch.setattr(testset_service, "list_cases", lambda: subset)

    def slow_execute(engine, case, now):
        time.sleep(0.5)
        return {"id": case["id"], "passed": True, "ticket_type": "other"}

    monkeypatch.setattr(testset_service, "_execute_case", slow_execute)
    db = SessionLocal()
    try:
        before = db.scalar(select(func.count()).select_from(TestsetRunModel)) or 0
    finally:
        db.close()

    started = client.post(
        "/api/v1/platform/testset/jobs",
        headers=auth_headers["platform"],
        json={"engine": "quick"},
    )
    assert started.status_code == 202, started.text
    job_id = started.json()["id"]
    cancelled = client.post(
        f"/api/v1/platform/testset/jobs/{job_id}/cancel",
        headers=auth_headers["platform"],
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] in {"cancelling", "cancelled"}

    final = _wait_job(client, auth_headers, job_id)
    assert final["status"] == "cancelled"
    assert final["result_run_id"] is None
    db = SessionLocal()
    try:
        after = db.scalar(select(func.count()).select_from(TestsetRunModel)) or 0
    finally:
        db.close()
    assert after == before


def test_async_testset_job_permission_and_missing(client, auth_headers):
    forbidden = client.post(
        "/api/v1/platform/testset/jobs",
        headers=auth_headers["consumer"],
        json={"engine": "quick"},
    )
    assert forbidden.status_code == 403
    missing = client.get(
        "/api/v1/platform/testset/jobs/not-exist",
        headers=auth_headers["platform"],
    )
    assert missing.status_code == 404
