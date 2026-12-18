from sqlalchemy import func, select

from app.db.session import SessionLocal
from app.models import (
    Conversation,
    MerchantConfirmation,
    Order,
    Ticket,
    TicketExecution,
    User,
)
from app.testset import service as testset_service
from app.testset.evaluator import list_cases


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
