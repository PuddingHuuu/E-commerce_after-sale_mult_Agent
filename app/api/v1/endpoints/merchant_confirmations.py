from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, require_roles
from app.core.constants import Role
from app.db.session import get_db
from app.schemas.ticket import (
    MerchantConfirmationAcceptRequest,
    MerchantConfirmationListItem,
    MerchantConfirmationRejectRequest,
)
from app.services import conversation_query_service, merchant_confirmation_service

router = APIRouter(prefix="/merchant/confirmations", tags=["商家-售后确认"])
merchant_only = require_roles(Role.MERCHANT)


@router.get("", response_model=list[MerchantConfirmationListItem])
def list_confirmations(
    status_filter: str | None = Query(default=None, alias="status"),
    auth: AuthContext = Depends(merchant_only),
    db: Session = Depends(get_db),
) -> list[MerchantConfirmationListItem]:
    merchant = conversation_query_service.merchant_for_user(db, auth.user.id)
    return merchant_confirmation_service.list_merchant_confirmations(
        db, merchant, status_filter=status_filter
    )


@router.post("/{confirmation_id}/accept", response_model=MerchantConfirmationListItem)
def accept_confirmation(
    confirmation_id: int,
    payload: MerchantConfirmationAcceptRequest,
    auth: AuthContext = Depends(merchant_only),
    db: Session = Depends(get_db),
) -> MerchantConfirmationListItem:
    merchant = conversation_query_service.merchant_for_user(db, auth.user.id)
    return merchant_confirmation_service.accept_confirmation(
        db,
        confirmation_id,
        merchant,
        accepted_spec=payload.accepted_spec,
        accepted_address=payload.accepted_address,
        note=payload.note,
    )


@router.post("/{confirmation_id}/reject", response_model=MerchantConfirmationListItem)
def reject_confirmation(
    confirmation_id: int,
    payload: MerchantConfirmationRejectRequest,
    auth: AuthContext = Depends(merchant_only),
    db: Session = Depends(get_db),
) -> MerchantConfirmationListItem:
    merchant = conversation_query_service.merchant_for_user(db, auth.user.id)
    return merchant_confirmation_service.reject_confirmation(
        db,
        confirmation_id,
        merchant,
        note=payload.note,
    )
