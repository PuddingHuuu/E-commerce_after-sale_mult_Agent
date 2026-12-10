from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, BigInt, UnsignedBigInt


class MerchantConfirmation(Base):
    """未发货订单换货/改规格的商家确认请求。

    商家只看到确认所需的订单商品信息，不暴露完整工单和 AI 分析。
    """

    __tablename__ = "merchant_confirmations"

    id: Mapped[int] = mapped_column(BigInt, primary_key=True, autoincrement=True)
    ticket_id: Mapped[int] = mapped_column(
        BigInt,
        ForeignKey("tickets.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    merchant_id: Mapped[int] = mapped_column(BigInt, nullable=False, index=True)
    order_item_id: Mapped[int | None] = mapped_column(UnsignedBigInt, nullable=True, index=True)
    change_type: Mapped[str] = mapped_column(String(20), nullable=False, default="spec", index=True)
    current_spec: Mapped[str | None] = mapped_column(String(200), nullable=True)
    requested_spec: Mapped[str | None] = mapped_column(String(200), nullable=True)
    accepted_spec: Mapped[str | None] = mapped_column(String(200), nullable=True)
    current_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    requested_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    accepted_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending", index=True)
    buyer_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    merchant_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    responded_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=datetime.now,
        onupdate=datetime.now,
    )

    ticket: Mapped["Ticket"] = relationship(back_populates="merchant_confirmation")  # noqa: F821
