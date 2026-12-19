"""测试集服务：执行评测（快速 / 沙箱完整流程）、落库、查询最新结果与历史记录。"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Any, Callable

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import TestsetCaseResult, TestsetRun, User
from app.testset.evaluator import (
    MAX_WORKERS,
    SANDBOX_MAX_WORKERS,
    list_cases,
    run_case,
    summarize_items,
)
from app.testset.sandbox import run_sandbox_case

ENGINES = {"quick", "sandbox"}


def _ensure_engine(engine: str) -> str:
    if engine not in ENGINES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="不支持的评测引擎",
        )
    return engine


def _iso(value: datetime | None) -> str | None:
    return value.isoformat(timespec="seconds") if value else None


def serialize_result(result: TestsetCaseResult) -> dict[str, Any]:
    return {
        "id": result.case_id,
        "case_id": result.case_id,
        "run_id": result.run_id,
        "suite": result.suite,
        "issue_ref": result.issue_ref,
        "text": result.text,
        "phase": result.phase,
        "category": result.category,
        "source": result.source,
        "expected_problem_type": result.expected_problem_type,
        "expected_action": result.expected_action,
        "allowed_ticket_types": list(result.allowed_ticket_types or []),
        "allowed_actions": list(result.allowed_actions or []),
        "pred_problem_type": result.pred_problem_type,
        "pred_action": result.pred_action,
        "pred_intent": result.pred_intent,
        "entry_gate": result.entry_gate,
        "confidence": result.confidence,
        "ticket_type": result.ticket_type,
        "need_human": result.need_human,
        "policy_ref": result.policy_ref,
        "reason": result.reason,
        "problem_ok": result.problem_ok,
        "action_ok": result.action_ok,
        "passed": result.passed,
        "error": result.error,
        "duration_ms": result.duration_ms,
        "prompt_tokens": int(result.prompt_tokens or 0),
        "completion_tokens": int(result.completion_tokens or 0),
        "total_tokens": int(result.total_tokens or 0),
        "llm_calls": int(result.llm_calls or 0),
        "extra_json": result.extra_json,
        "created_at": _iso(result.created_at),
    }


def serialize_run(run: TestsetRun) -> dict[str, Any]:
    return {
        "id": run.id,
        "engine": run.engine,
        "scope": run.scope,
        "total_cases": run.total_cases,
        "passed": run.passed,
        "pass_rate": run.pass_rate,
        "duration_ms": run.duration_ms,
        "prompt_tokens": int(run.prompt_tokens or 0),
        "completion_tokens": int(run.completion_tokens or 0),
        "total_tokens": int(run.total_tokens or 0),
        "llm_calls": int(run.llm_calls or 0),
        "summary": run.summary_json or {},
        "triggered_by": run.triggered_by,
        "operator_name": run.operator_name,
        "created_at": _iso(run.created_at),
    }


def latest_results(db: Session, engine: str) -> dict[str, TestsetCaseResult]:
    """每个 case_id 取当前引擎下最新一条结果。"""
    subq = (
        select(
            TestsetCaseResult.case_id.label("case_id"),
            func.max(TestsetCaseResult.id).label("max_id"),
        )
        .join(TestsetRun, TestsetRun.id == TestsetCaseResult.run_id)
        .where(TestsetRun.engine == engine)
        .group_by(TestsetCaseResult.case_id)
        .subquery()
    )
    rows = db.scalars(
        select(TestsetCaseResult).join(subq, TestsetCaseResult.id == subq.c.max_id)
    ).all()
    return {row.case_id: row for row in rows}


def get_overview(db: Session, engine: str) -> dict[str, Any]:
    engine = _ensure_engine(engine)
    cases = list_cases()
    latest = latest_results(db, engine)
    latest_run = db.scalar(
        select(TestsetRun)
        .where(TestsetRun.engine == engine, TestsetRun.scope == "full")
        .order_by(TestsetRun.id.desc())
    )
    if latest_run is None:
        latest_run = db.scalar(
            select(TestsetRun).where(TestsetRun.engine == engine).order_by(TestsetRun.id.desc())
        )
    return {
        "total": len(cases),
        "engine": engine,
        "latest_run": serialize_run(latest_run) if latest_run else None,
        "cases": [
            {
                **case,
                "latest": serialize_result(latest[str(case.get("id"))])
                if str(case.get("id")) in latest
                else None,
            }
            for case in cases
        ],
    }


def _persist_run(
    db: Session,
    *,
    engine: str,
    scope: str,
    items: list[dict[str, Any]],
    duration_ms: int,
    operator: User,
) -> TestsetRun:
    summary = summarize_items(items)
    run = TestsetRun(
        engine=engine,
        scope=scope,
        total_cases=len(items),
        passed=summary["passed"],
        pass_rate=summary["pass_rate"],
        duration_ms=duration_ms,
        prompt_tokens=int(summary.get("prompt_tokens") or 0),
        completion_tokens=int(summary.get("completion_tokens") or 0),
        total_tokens=int(summary.get("total_tokens") or 0),
        llm_calls=int(summary.get("llm_calls") or 0),
        summary_json=summary,
        triggered_by=operator.id,
        operator_name=operator.display_name or operator.login_name,
    )
    db.add(run)
    db.flush()
    for item in items:
        db.add(
            TestsetCaseResult(
                run_id=run.id,
                case_id=str(item.get("id")),
                suite=item.get("suite"),
                issue_ref=item.get("issue_ref"),
                text=item.get("text"),
                phase=item.get("phase"),
                category=item.get("category"),
                source=item.get("source"),
                expected_problem_type=item.get("expected_problem_type"),
                expected_action=item.get("expected_action"),
                allowed_ticket_types=list(item.get("allowed_ticket_types") or []),
                allowed_actions=list(item.get("allowed_actions") or []),
                pred_problem_type=item.get("pred_problem_type"),
                pred_action=item.get("pred_action"),
                pred_intent=item.get("pred_intent"),
                entry_gate=item.get("entry_gate"),
                confidence=item.get("confidence"),
                ticket_type=item.get("ticket_type"),
                need_human=item.get("need_human"),
                policy_ref=item.get("policy_ref"),
                reason=item.get("reason"),
                problem_ok=item.get("problem_ok"),
                action_ok=item.get("action_ok"),
                passed=bool(item.get("passed")),
                error=item.get("error"),
                duration_ms=int(item.get("duration_ms") or 0),
                prompt_tokens=int(item.get("prompt_tokens") or 0),
                completion_tokens=int(item.get("completion_tokens") or 0),
                total_tokens=int(item.get("total_tokens") or 0),
                llm_calls=int(item.get("llm_calls") or 0),
                extra_json=item.get("extra_json"),
            )
        )
    db.commit()
    db.refresh(run)
    return run


def _run_detail(db: Session, run: TestsetRun) -> dict[str, Any]:
    results = db.scalars(
        select(TestsetCaseResult)
        .where(TestsetCaseResult.run_id == run.id)
        .order_by(TestsetCaseResult.id)
    ).all()
    return {
        **serialize_run(run),
        "items": [serialize_result(result) for result in results],
    }


def _execute_case(engine: str, case: dict[str, Any], now: datetime) -> dict[str, Any]:
    if engine == "sandbox":
        return run_sandbox_case(case)
    return run_case(case, now)


def execute_full_collect(
    engine: str,
    *,
    progress_callback: Callable[[dict[str, Any], int, int], None] | None = None,
    cancel_event: Any | None = None,
) -> tuple[list[dict[str, Any]], int, bool, int]:
    """带进度回调和协作式取消的全量执行，不落库。返回 (items, duration_ms, cancelled, total)。"""
    engine = _ensure_engine(engine)
    cases = list_cases()
    total = len(cases)
    now = datetime.now()
    started = time.perf_counter()
    workers = SANDBOX_MAX_WORKERS if engine == "sandbox" else MAX_WORKERS
    items: list[dict[str, Any]] = []
    cancelled = False
    executor = ThreadPoolExecutor(max_workers=workers)
    futures = {
        executor.submit(_execute_case, engine, case, now): case for case in cases
    }
    try:
        for future in as_completed(futures):
            if cancel_event is not None and cancel_event.is_set():
                cancelled = True
                for pending in futures:
                    pending.cancel()
                break
            case = futures[future]
            try:
                result = future.result()
            except Exception as exc:  # noqa: BLE001
                result = {
                    "id": case.get("id"),
                    "suite": case.get("suite") or "golden",
                    "text": case.get("text"),
                    "passed": False,
                    "error": f"{type(exc).__name__}: {exc}",
                    "ticket_type": None,
                    "policy_ref": None,
                    "entry_gate": None,
                    "pred_problem_type": None,
                    "pred_action": None,
                    "prompt_tokens": 0,
                    "completion_tokens": 0,
                    "total_tokens": 0,
                    "llm_calls": 0,
                }
            items.append(result)
            if progress_callback is not None:
                progress_callback(result, len(items), total)
            if cancel_event is not None and cancel_event.is_set():
                cancelled = True
                for pending in futures:
                    pending.cancel()
                break
    finally:
        executor.shutdown(wait=True, cancel_futures=True)
    duration_ms = int((time.perf_counter() - started) * 1000)
    return items, duration_ms, cancelled, total


def run_full(db: Session, engine: str, operator: User) -> dict[str, Any]:
    engine = _ensure_engine(engine)
    cases = list_cases()
    now = datetime.now()
    started = time.perf_counter()
    workers = SANDBOX_MAX_WORKERS if engine == "sandbox" else MAX_WORKERS
    with ThreadPoolExecutor(max_workers=workers) as pool:
        items = list(pool.map(lambda case: _execute_case(engine, case, now), cases))
    duration_ms = int((time.perf_counter() - started) * 1000)
    run = _persist_run(
        db,
        engine=engine,
        scope="full",
        items=items,
        duration_ms=duration_ms,
        operator=operator,
    )
    return _run_detail(db, run)


def run_single(db: Session, engine: str, case_id: str, operator: User) -> dict[str, Any]:
    engine = _ensure_engine(engine)
    case = next((c for c in list_cases() if str(c.get("id")) == str(case_id)), None)
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="测试用例不存在")
    started = time.perf_counter()
    item = _execute_case(engine, case, datetime.now())
    duration_ms = int((time.perf_counter() - started) * 1000)
    run = _persist_run(
        db,
        engine=engine,
        scope="single",
        items=[item],
        duration_ms=duration_ms,
        operator=operator,
    )
    return _run_detail(db, run)


def list_runs(
    db: Session,
    *,
    engine: str | None,
    page: int,
    page_size: int,
) -> dict[str, Any]:
    stmt = select(TestsetRun)
    if engine:
        stmt = stmt.where(TestsetRun.engine == _ensure_engine(engine))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    runs = db.scalars(
        stmt.order_by(TestsetRun.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": [serialize_run(run) for run in runs],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def get_run(db: Session, run_id: int) -> dict[str, Any]:
    run = db.get(TestsetRun, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="测试记录不存在")
    return _run_detail(db, run)


__all__ = [
    "get_overview",
    "run_full",
    "run_single",
    "execute_full_collect",
    "list_runs",
    "get_run",
]
