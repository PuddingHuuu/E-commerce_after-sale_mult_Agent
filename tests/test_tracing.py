from app.agents.graph.tracing import add_run_metadata, configure_langsmith
from app.core.config import settings


def test_langsmith_disabled_when_key_empty(monkeypatch):
    monkeypatch.setattr(settings, "langsmith_tracing", True)
    monkeypatch.setattr(settings, "langsmith_api_key", "")
    assert configure_langsmith() is False


def test_add_run_metadata_is_safe_without_tracing():
    add_run_metadata({"ticket_id": 1, "ticket_type": "exchange"})
