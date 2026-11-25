from collections.abc import Generator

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
    engine_kwargs["pool_recycle"] = 3600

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
    }
    with engine.begin() as conn:
        for column, ddl in additions.items():
            if column not in existing:
                conn.execute(text(ddl))


def init_db() -> None:
    from app.db.seed import seed_demo_data

    Base.metadata.create_all(bind=engine)
    _ensure_ticket_columns()
    with SessionLocal() as db:
        seed_demo_data(db)
