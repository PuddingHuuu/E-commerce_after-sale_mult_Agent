from datetime import datetime
from types import SimpleNamespace

from sqlalchemy import create_engine, inspect, select, text

from app.agents import llm_client as llm_module
from app.agents import reply_writer
from app.agents.llm_client import LLMResponseError
from app.agents.problem_classifier import classify_problem
from app.core.config import settings
from app.db.session import SessionLocal
from app.models import Order, User
from app.order_ops import create_order
from app.testset import service as testset_service
from app.testset.evaluator import run_case


CLASSIFIER_PAYLOAD = {
    "intent": "after_sale",
    "problem_type": "质量问题",
    "action": "换货",
    "confidence": 0.92,
    "human_damage": False,
    "severity": "严重",
    "target_spec": None,
    "scope_items": [],
    "scope_confidence": 0,
    "scope_conflict": False,
    "reason": "屏幕损坏",
}


def _patch_llm(monkeypatch, *, classifier=(100, 20), reply=(200, 30)):
    monkeypatch.setattr(settings, "llm_api_key", "test-key")

    def fake_chat_json(system_prompt, user_prompt, temperature=None):
        if "分类器" in system_prompt:
            prompt_tokens, completion_tokens = classifier
            data = CLASSIFIER_PAYLOAD
            model = "test-classifier"
        else:
            prompt_tokens, completion_tokens = reply
            data = {
                "reply": "亲，已核实您反馈的商品问题，将按换货方案为您处理，请在订单页查看后续进度。"
            }
            model = "test-reply"
        return SimpleNamespace(
            data=data,
            model=model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            duration_ms=12,
        )

    monkeypatch.setattr(llm_module.llm_client, "chat_json", fake_chat_json)


def _create_order() -> int:
    db = SessionLocal()
    try:
        customer_id = db.scalar(select(User.id).where(User.login_name == "13812345678"))
        order = create_order(
            db,
            user_id=customer_id,
            items=[
                {
                    "product_name": "演示商品",
                    "sku_spec": "默认规格",
                    "unit_price": "120.00",
                    "quantity": 1,
                }
            ],
            receiver_name="林晓",
            receiver_phone="13812345678",
            receiver_address="演示收货地址",
            order_status="completed",
            payment_status="paid",
            shipping_status="delivered",
            received_at=datetime.now(),
        )
        db.commit()
        return order.id
    finally:
        db.close()


def test_classifier_retry_accumulates_tokens(monkeypatch):
    monkeypatch.setattr(settings, "llm_api_key", "test-key")
    calls = {"count": 0}

    def fake_chat_json(*_args, **_kwargs):
        calls["count"] += 1
        if calls["count"] == 1:
            raise LLMResponseError(
                "invalid json",
                model="test-model",
                prompt_tokens=50,
                completion_tokens=10,
                duration_ms=5,
            )
        return SimpleNamespace(
            data=CLASSIFIER_PAYLOAD,
            model="test-model",
            prompt_tokens=100,
            completion_tokens=20,
            duration_ms=12,
        )

    monkeypatch.setattr(llm_module.llm_client, "chat_json", fake_chat_json)
    result = classify_problem("商品屏幕碎了，开不了机，希望换货。")
    assert result["source"] == "llm"
    assert result["prompt_tokens"] == 150
    assert result["completion_tokens"] == 30
    assert result["llm_calls"] == 2
    assert [entry["status"] for entry in result["llm_usage"]] == ["error", "success"]
    assert result["llm_usage"][0]["error"].startswith("LLMResponseError")
    assert result["llm_error"] is None


def test_classifier_fallback_keeps_failed_call_tokens(monkeypatch):
    monkeypatch.setattr(settings, "llm_api_key", "test-key")

    def fake_chat_json(*_args, **_kwargs):
        raise LLMResponseError(
            "invalid json",
            model="test-model",
            prompt_tokens=50,
            completion_tokens=10,
            duration_ms=5,
        )

    monkeypatch.setattr(llm_module.llm_client, "chat_json", fake_chat_json)
    result = classify_problem("商品屏幕碎了，开不了机，希望换货。")
    assert result["source"] == "rules"
    assert result["prompt_tokens"] == 100
    assert result["completion_tokens"] == 20
    assert result["llm_calls"] == 2
    assert result["llm_error"].startswith("LLMResponseError")


def test_reply_writer_returns_tokens_and_fallback_usage(monkeypatch):
    _patch_llm(monkeypatch, reply=(200, 30))
    result = reply_writer.write_reply(
        {"problem_type": "质量问题"},
        {"shipping_status": "delivered"},
        {
            "ticket_type": "exchange",
            "freight_payer": "merchant",
            "sla_hours": 24,
            "need_human": False,
            "policy_ref": "质量问题",
            "reason": "质量问题换货",
        },
    )
    assert result["source"] == "llm"
    assert result["prompt_tokens"] == 200
    assert result["completion_tokens"] == 30
    assert result["llm_calls"] == 1

    monkeypatch.setattr(settings, "llm_api_key", "test-key")

    def failing_chat_json(*_args, **_kwargs):
        raise LLMResponseError(
            "bad json",
            model="test-model",
            prompt_tokens=70,
            completion_tokens=8,
            duration_ms=6,
        )

    monkeypatch.setattr(llm_module.llm_client, "chat_json", failing_chat_json)
    fallback = reply_writer.write_reply(
        {"problem_type": "质量问题"},
        {"shipping_status": "delivered"},
        {
            "ticket_type": "exchange",
            "freight_payer": "merchant",
            "sla_hours": 24,
            "need_human": False,
            "policy_ref": "质量问题",
            "reason": "质量问题换货",
        },
    )
    assert fallback["source"] == "template"
    assert fallback["prompt_tokens"] == 70
    assert fallback["completion_tokens"] == 8
    assert fallback["llm_calls"] == 1
    assert fallback["llm_error"].startswith("LLMResponseError")


def test_ticket_graph_persists_gate_tokens_and_llm_calls(client, auth_headers, monkeypatch):
    _patch_llm(monkeypatch)
    order_id = _create_order()
    created = client.post(
        "/api/v1/buyer/tickets",
        headers=auth_headers["consumer"],
        json={
            "order_id": order_id,
            "description": "商品屏幕碎了，开不了机，希望换货。",
            "expected_resolution": "换货",
        },
    )
    assert created.status_code == 202, created.text
    ticket_id = created.json()["id"]
    response = client.get(
        f"/api/v1/platform/tickets/{ticket_id}",
        headers=auth_headers["platform"],
    )
    assert response.status_code == 200
    ticket = response.json()
    names = [run["agent_name"] for run in ticket["agent_runs"]]
    assert names == [
        "classifier",
        "order_query",
        "product_query",
        "policy",
        "gate",
        "knowledge",
        "reply",
        "verify",
    ]
    runs = {run["agent_name"]: run for run in ticket["agent_runs"]}
    assert runs["classifier"]["prompt_tokens"] == 100
    assert runs["classifier"]["completion_tokens"] == 20
    assert runs["reply"]["prompt_tokens"] == 200
    assert runs["reply"]["completion_tokens"] == 30
    assert all(run["run_round"] == 1 for run in ticket["agent_runs"])
    assert all(run["duration_ms"] is not None for run in ticket["agent_runs"])
    assert all(run["duration_ms"] >= 0 for run in ticket["agent_runs"])

    ai_result = ticket["ai_result_json"]
    timings = ai_result["timings"]
    for key in (
        "classifier",
        "order_query",
        "product_query",
        "policy",
        "gate",
        "knowledge",
        "reply",
        "verify",
        "flow_total",
    ):
        assert key in timings
        assert timings[key] >= 0
    assert all(entry.get("duration_ms") is not None for entry in ai_result["verify_history"])
    assert ai_result["run_round"] == 1
    assert ai_result["llm_usage"]["prompt_tokens"] == 300
    assert ai_result["llm_usage"]["completion_tokens"] == 50
    assert ai_result["llm_usage"]["total_tokens"] == 350
    assert ai_result["llm_usage"]["llm_calls"] == 2
    assert len(ai_result["llm_usage"]["calls"]) == 2
    assert ai_result["verify_history"]

    usage = ticket["token_usage"]
    assert usage["prompt_tokens"] == 300
    assert usage["completion_tokens"] == 50
    assert usage["total_tokens"] == 350
    assert usage["llm_calls"] == 2
    assert usage["by_agent"]["classifier"]["total_tokens"] == 120
    assert usage["by_agent"]["reply"]["total_tokens"] == 230


def test_clarify_resubmit_logs_second_round(client, auth_headers):
    order_id = _create_order()
    created = client.post(
        "/api/v1/buyer/tickets",
        headers=auth_headers["consumer"],
        json={
            "order_id": order_id,
            "description": "这个订单有点问题，帮我看看怎么处理比较好。",
            "expected_resolution": "帮我看看",
        },
    )
    assert created.status_code == 202, created.text
    ticket_id = created.json()["id"]
    clarified = client.post(
        f"/api/v1/buyer/tickets/{ticket_id}/clarify",
        headers=auth_headers["consumer"],
        json={"message": "商品屏幕碎了，开不了机，完全不能用，希望换货处理。"},
    )
    assert clarified.status_code == 202, clarified.text
    response = client.get(
        f"/api/v1/platform/tickets/{ticket_id}",
        headers=auth_headers["platform"],
    )
    assert response.status_code == 200
    runs = response.json()["agent_runs"]
    assert len(runs) == 16
    assert [run["run_round"] for run in runs] == [1] * 8 + [2] * 8
    keys = [(run["run_round"], run["sequence"]) for run in runs]
    assert keys == sorted(keys)


def test_quick_testset_reports_tokens(client, auth_headers, monkeypatch):
    _patch_llm(monkeypatch, classifier=(100, 20), reply=(0, 0))
    case = {
        "id": "TOK-QUICK",
        "suite": "golden",
        "text": "商品屏幕碎了，开不了机，希望换货。",
        "phase": "已签收",
        "category": "数码",
        "problem_type": "质量问题",
        "action": "换货",
        "allowed_actions": ["换"],
    }
    result = run_case(case)
    assert result["prompt_tokens"] == 100
    assert result["completion_tokens"] == 20
    assert result["total_tokens"] == 120
    assert result["llm_calls"] == 1
    assert result["extra_json"]["llm_usage"]["llm_calls"] == 1

    rejected = run_case(
        {
            "id": "TOK-GATE",
            "suite": "adversarial",
            "text": "asdfghjkl qwerty",
            "phase": "未发货",
            "category": "数码",
            "problem_type": None,
            "action": None,
            "expected_entry_gate": "reject",
            "allowed_ticket_types": ["reject"],
        }
    )
    assert rejected["entry_gate"] == "reject"
    assert rejected["total_tokens"] == 0
    assert rejected["llm_calls"] == 0

    response = client.post(
        "/api/v1/platform/testset/cases/T001/run",
        headers=auth_headers["platform"],
        json={"engine": "quick"},
    )
    assert response.status_code == 200, response.text
    run = response.json()
    assert run["total_tokens"] == 120
    assert run["prompt_tokens"] == 100
    assert run["completion_tokens"] == 20
    assert run["llm_calls"] == 1
    assert run["summary"]["total_tokens"] == 120
    assert run["items"][0]["total_tokens"] == 120


def test_sandbox_testset_reports_agent_and_total_tokens(client, auth_headers, monkeypatch):
    _patch_llm(monkeypatch, classifier=(100, 20), reply=(200, 30))
    cases = {case["id"]: case for case in testset_service.list_cases()}
    item = testset_service._execute_case(
        "sandbox", cases["T097"], testset_service.datetime.now()
    )
    assert item["extra_json"] is not None
    assert item["prompt_tokens"] >= 100
    assert item["completion_tokens"] >= 20
    assert item["total_tokens"] == item["prompt_tokens"] + item["completion_tokens"]
    assert item["llm_calls"] >= 1
    extra = item["extra_json"]
    assert extra["token_usage"]["total_tokens"] == item["total_tokens"]
    assert any(run["agent_name"] == "gate" for run in extra["agent_runs"])
    assert all("run_round" in run for run in extra["agent_runs"])
    assert all(run["duration_ms"] is not None for run in extra["agent_runs"])
    assert extra["timings"]["flow_total"] == sum(
        run["duration_ms"] for run in extra["agent_runs"]
    )
    for key in ("classifier", "order_query", "product_query", "policy", "gate", "knowledge", "verify"):
        assert key in extra["timings"]
    assert sum(run["prompt_tokens"] for run in extra["agent_runs"]) == item["prompt_tokens"]
    assert sum(run["completion_tokens"] for run in extra["agent_runs"]) == item["completion_tokens"]


def test_legacy_tables_get_new_columns(monkeypatch, tmp_path):
    import app.db.session as session_module

    engine = create_engine(f"sqlite:///{(tmp_path / 'legacy.db').as_posix()}", future=True)
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE ticket_agent_runs "
                "(id INTEGER PRIMARY KEY, agent_name VARCHAR(32), sequence INTEGER)"
            )
        )
        conn.execute(text("CREATE TABLE testset_runs (id INTEGER PRIMARY KEY, engine VARCHAR(16))"))
        conn.execute(
            text("CREATE TABLE testset_case_results (id INTEGER PRIMARY KEY, case_id VARCHAR(64))")
        )
    monkeypatch.setattr(session_module, "engine", engine)
    session_module._ensure_ticket_agent_run_columns()
    session_module._ensure_testset_columns()
    inspector = inspect(engine)
    assert "run_round" in {c["name"] for c in inspector.get_columns("ticket_agent_runs")}
    for table in ("testset_runs", "testset_case_results"):
        columns = {c["name"] for c in inspector.get_columns(table)}
        assert {"prompt_tokens", "completion_tokens", "total_tokens", "llm_calls"} <= columns
