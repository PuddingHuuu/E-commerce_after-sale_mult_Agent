"""平台端测试集接口：查看用例与最新结果、一键运行评测、单条重跑、查看测试记录。"""

from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, require_roles
from app.core.constants import Role
from app.db.session import get_db
from app.testset import service

router = APIRouter(prefix="/platform/testset", tags=["平台-测试集"])
platform_only = require_roles(Role.PLATFORM)


class TestsetRunRequest(BaseModel):
    engine: Literal["quick", "sandbox"] = "quick"


@router.get("")
def get_testset(
    engine: str = Query(default="quick"),
    _auth: AuthContext = Depends(platform_only),
    db: Session = Depends(get_db),
) -> dict:
    return service.get_overview(db, engine)


@router.post("/run")
def run(
    payload: TestsetRunRequest,
    auth: AuthContext = Depends(platform_only),
    db: Session = Depends(get_db),
) -> dict:
    return service.run_full(db, payload.engine, auth.user)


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
