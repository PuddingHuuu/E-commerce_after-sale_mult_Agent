from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, BigInt


class TestsetRun(Base):
    """一次测试集运行记录（全量或单条）。"""

    __tablename__ = "testset_runs"

    id: Mapped[int] = mapped_column(BigInt, primary_key=True, autoincrement=True)
    engine: Mapped[str] = mapped_column(String(16), nullable=False, default="quick", index=True)
    scope: Mapped[str] = mapped_column(String(16), nullable=False, default="full")
    total_cases: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    passed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    pass_rate: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    llm_calls: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    summary_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    triggered_by: Mapped[int | None] = mapped_column(BigInt, nullable=True)
    operator_name: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)

    results: Mapped[list["TestsetCaseResult"]] = relationship(
        back_populates="run",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class TestsetCaseResult(Base):
    """某次运行中单条用例的结果快照。"""

    __tablename__ = "testset_case_results"

    id: Mapped[int] = mapped_column(BigInt, primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(
        BigInt,
        ForeignKey("testset_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    case_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    suite: Mapped[str | None] = mapped_column(String(32), nullable=True)
    issue_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    text: Mapped[str | None] = mapped_column(Text, nullable=True)
    phase: Mapped[str | None] = mapped_column(String(32), nullable=True)
    category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source: Mapped[str | None] = mapped_column(String(64), nullable=True)
    expected_problem_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    expected_action: Mapped[str | None] = mapped_column(String(64), nullable=True)
    allowed_ticket_types: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    allowed_actions: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    pred_problem_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    pred_action: Mapped[str | None] = mapped_column(String(64), nullable=True)
    pred_intent: Mapped[str | None] = mapped_column(String(32), nullable=True)
    entry_gate: Mapped[str | None] = mapped_column(String(16), nullable=True, default="pass")
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    ticket_type: Mapped[str | None] = mapped_column(String(32), nullable=True)
    need_human: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    policy_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    problem_ok: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    action_ok: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    llm_calls: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    extra_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.now)

    run: Mapped[TestsetRun] = relationship(back_populates="results")


__all__ = ["TestsetRun", "TestsetCaseResult"]
