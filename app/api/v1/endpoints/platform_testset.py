"""平台端测试集接口：查看用例与最新结果、一键运行评测、单条重跑、查看测试记录。"""

from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, require_roles
from app.core.constants import Role
from app.db.session import get_db
from app.testset import editor, jobs, service

router = APIRouter(prefix="/platform/testset", tags=["平台-测试集"])
platform_only = require_roles(Role.PLATFORM)


class TestsetRunRequest(BaseModel):
    engine: Literal["quick", "sandbox"] = "quick"


class TestsetItemUpdate(BaseModel):
    product_id: int
    quantity: int = 1
    selected_quantity: int | None = None


class TestsetCaseUpdateRequest(BaseModel):
    text: str | None = None
    suite: str | None = None
    phase: str | None = None
    items: list[TestsetItemUpdate] | None = None
    problem_type: str | None = None
    action: str | None = None
    intent: str | None = None
    policy_ref: str | None = None
    allowed_ticket_types: list[str] | None = None
    allowed_actions: list[str] | None = None
    expected_entry_gate: str | None = None
    expected_need_human: bool | None = None
    expected_script_id: str | None = None
    expected_options_contains: list[str] | None = None
    expected_options_not_contains: list[str] | None = None


@router.get("")
def get_testset(
    engine: str = Query(default="quick"),
    _auth: AuthContext = Depends(platform_only),
    db: Session = Depends(get_db),
) -> dict:
    return service.get_overview(db, engine)


@router.get("/options")
def get_options(
    _auth: AuthContext = Depends(platform_only),
    db: Session = Depends(get_db),
) -> dict:
    return editor.get_options(db)


@router.patch("/cases/{case_id}")
def update_case(
    case_id: str,
    payload: TestsetCaseUpdateRequest,
    _auth: AuthContext = Depends(platform_only),
    db: Session = Depends(get_db),
) -> dict:
    return editor.update_case(db, case_id, payload.model_dump(exclude_unset=True))


@router.post("/run")
def run(
    payload: TestsetRunRequest,
    auth: AuthContext = Depends(platform_only),
    db: Session = Depends(get_db),
) -> dict:
    return service.run_full(db, payload.engine, auth.user)


@router.post("/jobs", status_code=202)
def start_job(
    payload: TestsetRunRequest,
    auth: AuthContext = Depends(platform_only),
) -> dict:
    return jobs.start_job(payload.engine, auth.user)


@router.get("/jobs/{job_id}")
def get_job(
    job_id: str,
    _auth: AuthContext = Depends(platform_only),
) -> dict:
    return jobs.get_job(job_id)


@router.post("/jobs/{job_id}/cancel")
def cancel_job(
    job_id: str,
    _auth: AuthContext = Depends(platform_only),
) -> dict:
    return jobs.cancel_job(job_id)


@router.get("/runs")
def list_runs(
    engine: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=50),
    _auth: AuthContext = Depends(platform_only),
    db: Session = Depends(get_db),
) -> dict:
    return service.list_runs(db, engine=engine, page=page, page_size=page_size)


@router.get("/runs/{run_id}")
def get_run(
    run_id: int,
    _auth: AuthContext = Depends(platform_only),
    db: Session = Depends(get_db),
) -> dict:
    return service.get_run(db, run_id)


@router.post("/cases/{case_id}/run")
def run_case(
    case_id: str,
    payload: TestsetRunRequest,
    auth: AuthContext = Depends(platform_only),
    db: Session = Depends(get_db),
) -> dict:
    return service.run_single(db, payload.engine, case_id, auth.user)
