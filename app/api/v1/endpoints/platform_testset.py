"""平台端测试集接口：查看用例、一键运行评测。"""

from fastapi import APIRouter, Depends

from app.api.deps import AuthContext, require_roles
from app.core.constants import Role
from app.testset import list_cases, run_testset

router = APIRouter(prefix="/platform/testset", tags=["平台-测试集"])
platform_only = require_roles(Role.PLATFORM)


@router.get("")
def get_testset(_auth: AuthContext = Depends(platform_only)) -> dict:
    cases = list_cases()
    return {"total": len(cases), "cases": cases}


@router.post("/run")
def run(_auth: AuthContext = Depends(platform_only)) -> dict:
    return run_testset()
