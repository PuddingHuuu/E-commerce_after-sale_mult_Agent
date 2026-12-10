from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, require_roles
from app.core.constants import Role
from app.db.session import get_db
from app.schemas.ticket import (
    ConfirmReceiptRequest,
    MerchantInterceptRequest,
    MerchantReturnExecutionOut,
)
from app.services import conversation_query_service, merchant_return_service

router = APIRouter(prefix="/merchant/return-executions", tags=["商家-退货处理"])
merchant_only = require_roles(Role.MERCHANT)


@router.get("", response_model=list[MerchantReturnExecutionOut])
def list_return_executions(
    status_filter: str | None = Query(default=None, alias="status"),
    auth: AuthContext = Depends(merchant_only),
    db: Session = Depends(get_db),
) -> list[MerchantReturnExecutionOut]:
    merchant = conversation_query_service.merchant_for_user(db, auth.user.id)
    return merchant_return_service.list_merchant_return_executions(
        db, merchant, status_filter=status_filter
    )


@router.post("/{execution_id}/intercept", response_model=MerchantReturnExecutionOut)
def intercept_return_execution(
    execution_id: int,
    payload: MerchantInterceptRequest,
    auth: AuthContext = Depends(merchant_only),
    db: Session = Depends(get_db),
) -> MerchantReturnExecutionOut:
    merchant = conversation_query_service.merchant_for_user(db, auth.user.id)
    return merchant_return_service.intercept_return_execution(
        db,
        execution_id,
        merchant,
        success=payload.success,
        note=payload.note,
    )


@router.post("/{execution_id}/confirm-receipt", response_model=MerchantReturnExecutionOut)
def confirm_return_execution_receipt(
    execution_id: int,
    payload: ConfirmReceiptRequest,
    auth: AuthContext = Depends(merchant_only),
    db: Session = Depends(get_db),
) -> MerchantReturnExecutionOut:
    merchant = conversation_query_service.merchant_for_user(db, auth.user.id)
    return merchant_return_service.confirm_return_execution_receipt(
        db,
        execution_id,
        merchant,
        received=payload.received,
        note=payload.note,
    )
