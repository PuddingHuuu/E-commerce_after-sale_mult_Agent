from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import AuthContext, require_roles
from app.core.constants import Role
from app.db.session import get_db
from app.execution.service import confirm_receipt
from app.schemas.common import Page
from app.schemas.ticket import (
    ConfirmReceiptRequest,
    PlatformTicketUpdateRequest,
    TicketAdminOut,
    TicketResolveRequest,
)
from app.services import ticket_service

router = APIRouter(prefix="/platform/tickets", tags=["平台-工单"])
platform_only = require_roles(Role.PLATFORM)


@router.get("", response_model=Page[TicketAdminOut])
def list_tickets(
    group: str = Query(default="ai"),
    ticket_status: str | None = Query(default=None, alias="status"),
    keyword: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=50),
    _auth: AuthContext = Depends(platform_only),
    db: Session = Depends(get_db),
) -> Page[TicketAdminOut]:
    return ticket_service.platform_tickets_page(
        db,
        group=group,
        status_filter=ticket_status,
        keyword=keyword,
        page=page,
        page_size=page_size,
    )


@router.get("/{ticket_id}", response_model=TicketAdminOut)
def get_ticket(
    ticket_id: int,
    _auth: AuthContext = Depends(platform_only),
    db: Session = Depends(get_db),
) -> TicketAdminOut:
    return ticket_service.get_platform_ticket(db, ticket_id)


@router.patch("/{ticket_id}", response_model=TicketAdminOut)
def update_ticket(
    ticket_id: int,
    payload: PlatformTicketUpdateRequest,
    auth: AuthContext = Depends(platform_only),
    db: Session = Depends(get_db),
) -> TicketAdminOut:
    return ticket_service.update_platform_ticket(db, ticket_id, payload.status, auth.user)


@router.post("/{ticket_id}/confirm-return", response_model=TicketAdminOut)
def confirm_return(
    ticket_id: int,
    payload: ConfirmReceiptRequest,
    auth: AuthContext = Depends(platform_only),
    db: Session = Depends(get_db),
) -> TicketAdminOut:
    confirm_receipt(
        db,
        ticket_id,
        auth.user.display_name,
        received=payload.received,
        note=payload.note,
    )
    db.commit()
    return ticket_service.get_platform_ticket(db, ticket_id)


@router.post("/{ticket_id}/resolve", response_model=TicketAdminOut)
def resolve_ticket(
    ticket_id: int,
    payload: TicketResolveRequest,
    auth: AuthContext = Depends(platform_only),
    db: Session = Depends(get_db),
) -> TicketAdminOut:
    return ticket_service.resolve_ticket(db, ticket_id, payload, auth.user)


class AdvanceWorkflowRequest(BaseModel):
    note: str | None = None


@router.post("/{ticket_id}/advance", response_model=TicketAdminOut)
def advance_workflow(
    ticket_id: int,
    payload: AdvanceWorkflowRequest,
    auth: AuthContext = Depends(platform_only),
    db: Session = Depends(get_db),
) -> TicketAdminOut:
    return ticket_service.advance_workflow(db, ticket_id, payload.note, auth.user)
