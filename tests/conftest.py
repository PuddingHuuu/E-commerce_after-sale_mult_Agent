import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TEST_DB = Path(__file__).resolve().parent / "test_after_sale.db"
if TEST_DB.exists():
    TEST_DB.unlink()

os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ["LLM_API_KEY"] = ""
os.environ["PLATFORM_REGISTER_INVITE_CODE"] = "TEST-PLATFORM-INVITE"
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["CHROMA_ENABLED"] = "false"
os.environ["EMBEDDING_ENABLED"] = "false"

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def recent_order_id():
    """创建一张两天前签收的订单，保证售后判定落在 15 天售后期内。"""
    from datetime import datetime, timedelta

    from sqlalchemy import select

    from app.db.session import SessionLocal
    from app.models import User
    from app.order_ops import create_order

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
            received_at=datetime.now() - timedelta(days=2),
        )
        db.commit()
        return order.id
    finally:
        db.close()


@pytest.fixture(scope="session")
def auth_headers(client):
    def login(role: str, login_name: str, password: str) -> dict[str, str]:
        response = client.post(
            "/api/v1/auth/login",
            json={
                "role": role,
                "login_name": login_name,
                "password": password,
                "remember": True,
            },
        )
        assert response.status_code == 200, response.text
        return {"Authorization": f"Bearer {response.json()['token']}"}

    return {
        "consumer": login("consumer", "13812345678", "Demo1234"),
        "platform": login("platform", "agent01", "Platform1234"),
        "merchant": login("merchant", "merchant01", "Merchant1234"),
    }
