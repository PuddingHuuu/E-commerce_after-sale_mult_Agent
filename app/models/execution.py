from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, BigInt


class TicketExecution(Base):
    """用户确认后的售后执行单。

    与 AI 工单处理分离：工单负责“给什么方案”，执行单负责“怎么落地”。
    """

    __tablename__ = "ticket_executions"

    id: Mapped[int] = mapped_column(BigInt, primary_key=True, autoincrement=True)
    ticket_id: Mapped[int] = mapped_column(
        BigInt,
        ForeignKey("tickets.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    execution_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    plan_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    selected_item_ids: Mapped[list[int] | None] = mapped_column(JSON, nullable=True)
    selected_item_quantities: Mapped[dict[str, int] | None] = mapped_column(JSON, nullable=True)
    planned_refund_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    actual_refund_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    return_tracking_no: Mapped[str | None] = mapped_column(String(64), nullable=True)
    return_carrier: Mapped[str | None] = mapped_column(String(64), nullable=True)
    return_deadline: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    requested_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
    shipped_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    received_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    refunded_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    failed_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    audit_history: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.now,
        onupdate=datetime.now,
    )

    ticket: Mapped["Ticket"] = relationship(back_populates="execution")  # noqa: F821
