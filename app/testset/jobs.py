"""测试集全量异步任务管理器（进程内任务状态 + 后台线程 + 进度/取消）。"""
from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from fastapi import HTTPException, status

from app.db.session import SessionLocal
from app.models import User
from app.testset import service

ACTIVE_STATUSES = {"queued", "running", "cancelling"}
MAX_KEEP_JOBS = 30


def _iso(value: datetime | None) -> str | None:
    return value.isoformat(timespec="seconds") if value else None


@dataclass
class TestsetJob:
    id: str
    engine: str
    operator_id: int
    operator_name: str
    total: int = 0
    completed: int = 0
    passed: int = 0
    failed: int = 0
    status: str = "queued"
    result_run_id: int | None = None
    error: str | None = None
    created_at: datetime = field(default_factory=datetime.now)
    finished_at: datetime | None = None
    cancel_event: threading.Event = field(default_factory=threading.Event)

    def snapshot(self) -> dict[str, Any]:
        progress = round(self.completed / self.total * 100, 1) if self.total else 0.0
        return {
            "id": self.id,
            "engine": self.engine,
            "status": self.status,
            "total": self.total,
            "completed": self.completed,
            "passed": self.passed,
            "failed": self.failed,
            "progress": progress,
            "result_run_id": self.result_run_id,
            "error": self.error,
            "created_at": _iso(self.created_at),
            "finished_at": _iso(self.finished_at),
        }


_lock = threading.Lock()
_jobs: dict[str, TestsetJob] = {}
_active_job_id: str | None = None


def _cleanup_locked() -> None:
    if len(_jobs) <= MAX_KEEP_JOBS:
        return
    finished = sorted(
        (job for job in _jobs.values() if job.status not in ACTIVE_STATUSES),
        key=lambda job: job.created_at,
    )
    for job in finished[: len(_jobs) - MAX_KEEP_JOBS]:
        _jobs.pop(job.id, None)


def _update_job(job_id: str, **updates: Any) -> None:
    with _lock:
        job = _jobs.get(job_id)
        if job is None:
            return
        for key, value in updates.items():
            setattr(job, key, value)


def _run_job(job_id: str, engine: str, operator_id: int) -> None:
    _update_job(job_id, status="running")

    def on_progress(result: dict[str, Any], completed: int, total: int) -> None:
        with _lock:
            job = _jobs.get(job_id)
            if job is None:
                return
            job.completed = completed
            job.total = total
            if result.get("passed"):
                job.passed += 1
            else:
                job.failed += 1

    try:
        # 读取一次性取消事件引用
        with _lock:
            job = _jobs[job_id]
            cancel_event = job.cancel_event
        items, duration_ms, cancelled, total = service.execute_full_collect(
            engine,
            progress_callback=on_progress,
            cancel_event=cancel_event,
        )
        if cancelled:
            _update_job(
                job_id,
                status="cancelled",
                finished_at=datetime.now(),
                total=total,
            )
            return
        db = SessionLocal()
        try:
            operator = db.get(User, operator_id)
            if operator is None:
                raise RuntimeError("操作人不存在")
            run = service._persist_run(
                db,
                engine=engine,
                scope="full",
                items=items,
                duration_ms=duration_ms,
                operator=operator,
            )
            run_id = run.id
        finally:
            db.close()
        with _lock:
            job = _jobs.get(job_id)
            if job is not None:
                job.completed = len(items)
                job.total = total
                job.result_run_id = run_id
                job.status = "completed"
                job.finished_at = datetime.now()
    except Exception as exc:  # noqa: BLE001
        _update_job(
            job_id,
            status="failed",
            error=f"{type(exc).__name__}: {exc}",
            finished_at=datetime.now(),
        )
    finally:
        global _active_job_id
        with _lock:
            if _active_job_id == job_id:
                _active_job_id = None


def start_job(engine: str, operator: User) -> dict[str, Any]:
    global _active_job_id
    engine = service._ensure_engine(engine)
    total = len(service.list_cases())
    with _lock:
        if _active_job_id and _active_job_id in _jobs:
            active = _jobs[_active_job_id]
            if active.status in ACTIVE_STATUSES:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="已有测试集任务正在运行，请等待完成或先取消",
                )
        job_id = uuid.uuid4().hex
        job = TestsetJob(
            id=job_id,
            engine=engine,
            operator_id=operator.id,
            operator_name=operator.display_name or operator.login_name,
            total=total,
        )
        _jobs[job_id] = job
        _cleanup_locked()
        _active_job_id = job_id
        snapshot = job.snapshot()
    thread = threading.Thread(
        target=_run_job,
        args=(job_id, engine, operator.id),
        name=f"testset-job-{job_id[:8]}",
        daemon=True,
    )
    thread.start()
    return snapshot


def get_job(job_id: str) -> dict[str, Any]:
    with _lock:
        job = _jobs.get(job_id)
        if job is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="测试集任务不存在或已过期",
            )
        return job.snapshot()


def cancel_job(job_id: str) -> dict[str, Any]:
    with _lock:
        job = _jobs.get(job_id)
        if job is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="测试集任务不存在或已过期",
            )
        if job.status in ACTIVE_STATUSES:
            job.cancel_event.set()
            if job.status != "cancelling":
                job.status = "cancelling"
        return job.snapshot()


__all__ = ["start_job", "get_job", "cancel_job"]
