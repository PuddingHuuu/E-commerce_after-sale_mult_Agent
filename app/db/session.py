from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.db.base import Base, load_models

load_models()

connect_args: dict = {}
engine_kwargs: dict = {
    "echo": settings.db_echo,
    "future": True,
}

if settings.is_sqlite:
    connect_args["check_same_thread"] = False
else:
    engine_kwargs["pool_pre_ping"] = True
    # Tailscale 走的可能是中继链路，延迟高且空闲连接容易被掐断
    engine_kwargs["pool_recycle"] = 300
    connect_args["connect_timeout"] = 15
    connect_args["read_timeout"] = 60
    connect_args["write_timeout"] = 60

engine: Engine = create_engine(
    settings.database_url,
    connect_args=connect_args,
    **engine_kwargs,
)

if settings.is_sqlite:

    @event.listens_for(engine, "connect")
    def enable_sqlite_foreign_keys(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
    class_=Session,
)

# 默认使用主库；沙箱评测在上下文内临时切换到独立的内存库。
_session_factory_var: ContextVar = ContextVar("session_factory", default=SessionLocal)


def open_session() -> Session:
    """打开当前上下文绑定的数据库会话（默认是主库）。"""
    return _session_factory_var.get()()


@contextmanager
def use_session_factory(factory):
    token = _session_factory_var.set(factory)
    try:
        yield
    finally:
        _session_factory_var.reset(token)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _ensure_ticket_columns() -> None:
    """SQLite 轻量迁移：给已存在的 tickets 表补新列。"""
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    if "tickets" not in inspector.get_table_names():
        return
    existing = {col["name"] for col in inspector.get_columns("tickets")}
    additions = {
        "problem_type": "ALTER TABLE tickets ADD COLUMN problem_type VARCHAR(32)",
        "ticket_type": "ALTER TABLE tickets ADD COLUMN ticket_type VARCHAR(32)",
        "resolution": "ALTER TABLE tickets ADD COLUMN resolution VARCHAR(32)",
        "return_tracking_no": "ALTER TABLE tickets ADD COLUMN return_tracking_no VARCHAR(64)",
        "operator_note": "ALTER TABLE tickets ADD COLUMN operator_note TEXT",
        "workflow_step": "ALTER TABLE tickets ADD COLUMN workflow_step INT NOT NULL DEFAULT 0",
        "workflow_history": "ALTER TABLE tickets ADD COLUMN workflow_history JSON",
        "target_spec": "ALTER TABLE tickets ADD COLUMN target_spec VARCHAR(200)",
        "input_context_json": "ALTER TABLE tickets ADD COLUMN input_context_json JSON",
    }
    with engine.begin() as conn:
        for column, ddl in additions.items():
            if column not in existing:
                conn.execute(text(ddl))


def _ensure_merchant_confirmation_columns() -> None:
    """轻量迁移：给已存在的 merchant_confirmations 表补地址修改字段。"""
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    if "merchant_confirmations" not in inspector.get_table_names():
        return
    existing = {col["name"] for col in inspector.get_columns("merchant_confirmations")}
    additions = {
        "change_type": "ALTER TABLE merchant_confirmations ADD COLUMN change_type VARCHAR(20) NOT NULL DEFAULT 'spec'",
        "current_address": "ALTER TABLE merchant_confirmations ADD COLUMN current_address TEXT",
        "requested_address": "ALTER TABLE merchant_confirmations ADD COLUMN requested_address TEXT",
        "accepted_address": "ALTER TABLE merchant_confirmations ADD COLUMN accepted_address TEXT",
    }
    with engine.begin() as conn:
        for column, ddl in additions.items():
            if column not in existing:
                conn.execute(text(ddl))


def _ensure_ticket_order_item_columns() -> None:
    """轻量迁移：给已存在的 ticket_order_items 表补数量列。"""
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    if "ticket_order_items" not in inspector.get_table_names():
        return
    existing = {col["name"] for col in inspector.get_columns("ticket_order_items")}
    with engine.begin() as conn:
        if "quantity" not in existing:
            conn.execute(text("ALTER TABLE ticket_order_items ADD COLUMN quantity INT"))


def _ensure_ticket_execution_columns() -> None:
    """轻量迁移：给已存在的 ticket_executions 表补数量字段。"""
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    if "ticket_executions" not in inspector.get_table_names():
        return
    existing = {col["name"] for col in inspector.get_columns("ticket_executions")}
    with engine.begin() as conn:
        if "selected_item_quantities" not in existing:
            conn.execute(text("ALTER TABLE ticket_executions ADD COLUMN selected_item_quantities JSON"))


def _ensure_ticket_agent_run_columns() -> None:
    """轻量迁移：给已存在的 ticket_agent_runs 表补处理轮次字段。"""
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    if "ticket_agent_runs" not in inspector.get_table_names():
        return
    existing = {col["name"] for col in inspector.get_columns("ticket_agent_runs")}
    if "run_round" not in existing:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "ALTER TABLE ticket_agent_runs "
                    "ADD COLUMN run_round INT NOT NULL DEFAULT 1"
                )
            )


def _ensure_testset_columns() -> None:
    """轻量迁移：给已存在的 testset 表补意图/入口门禁与 token 统计字段。"""
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    token_columns = {
        "prompt_tokens": "INT NOT NULL DEFAULT 0",
        "completion_tokens": "INT NOT NULL DEFAULT 0",
        "total_tokens": "INT NOT NULL DEFAULT 0",
        "llm_calls": "INT NOT NULL DEFAULT 0",
    }
    if "testset_case_results" in inspector.get_table_names():
        existing = {col["name"] for col in inspector.get_columns("testset_case_results")}
        additions = {
            "pred_intent": "ALTER TABLE testset_case_results ADD COLUMN pred_intent VARCHAR(32)",
            "entry_gate": "ALTER TABLE testset_case_results ADD COLUMN entry_gate VARCHAR(16)",
        }
        for column, ddl_type in token_columns.items():
            additions[column] = f"ALTER TABLE testset_case_results ADD COLUMN {column} {ddl_type}"
        with engine.begin() as conn:
            for column, ddl in additions.items():
                if column not in existing:
                    conn.execute(text(ddl))

    if "testset_runs" in inspector.get_table_names():
        existing_runs = {col["name"] for col in inspector.get_columns("testset_runs")}
        run_additions = {
            column: f"ALTER TABLE testset_runs ADD COLUMN {column} {ddl_type}"
            for column, ddl_type in token_columns.items()
        }
        with engine.begin() as conn:
            for column, ddl in run_additions.items():
                if column not in existing_runs:
                    conn.execute(text(ddl))


def init_db() -> None:
    from app.db.seed import seed_demo_data

    Base.metadata.create_all(bind=engine)
    _ensure_ticket_columns()
    _ensure_merchant_confirmation_columns()
    _ensure_ticket_order_item_columns()
    _ensure_ticket_execution_columns()
    _ensure_ticket_agent_run_columns()
    _ensure_testset_columns()
    with SessionLocal() as db:
        seed_demo_data(db)
