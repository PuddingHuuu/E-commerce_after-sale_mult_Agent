from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class TicketCreateItem(BaseModel):
    order_item_id: int
    quantity: int = Field(ge=1)


class TicketCreateRequest(BaseModel):
    order_id: int
    order_item_ids: list[int] | None = None
    items: list[TicketCreateItem] | None = None
    description: str = Field(min_length=2, max_length=2000)
    expected_resolution: str | None = Field(default=None, max_length=500)


class TicketFeedbackRequest(BaseModel):
    satisfied: bool
    reason: str | None = Field(default=None, max_length=500)


class TicketFeedbackResponse(BaseModel):
    ticket: "TicketOut"
    conversation_id: int | None = None


class TicketChooseActionRequest(BaseModel):
    option_key: str = Field(min_length=1, max_length=64)


class TicketActionResponse(BaseModel):
    ticket: "TicketOut"
    conversation_id: int | None = None


class AgentRunOut(ORMModel):
    id: int
    agent_name: str
    sequence: int
    run_round: int = 1
    status: str
    model_name: str | None = None
    prompt_version: str | None = None
    input_json: dict[str, Any] | None = None
    output_json: dict[str, Any] | None = None
    error_message: str | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    duration_ms: int | None = None
    created_at: datetime


class TicketOrderOut(BaseModel):
    id: int
    order_no: str
    order_status: str
    product_name: str
    product_spec: str | None = None
    item_count: int = 0
    amount: str | None = None


class TicketSelectedItemOut(ORMModel):
    id: int
    product_name: str
    sku_spec: str | None = None
    quantity: int
    selected_quantity: int
    pay_amount: Decimal
    refund_quantity: int = 0
    refund_amount: Decimal = Decimal("0.00")


class ExecutionOut(ORMModel):
    id: int
    ticket_id: int
    execution_type: str
    status: str
    selected_item_ids: list[int] | None = None
    selected_item_quantities: dict[str, int] | None = None
    planned_refund_amount: Decimal | None = None
    actual_refund_amount: Decimal | None = None
    return_tracking_no: str | None = None
    return_carrier: str | None = None
    return_deadline: datetime | None = None
    requested_at: datetime
    shipped_at: datetime | None = None
    received_at: datetime | None = None
    refunded_at: datetime | None = None
    failed_reason: str | None = None
    audit_history: list[dict[str, Any]] = []
    created_at: datetime
    updated_at: datetime


class MerchantConfirmationOut(ORMModel):
    id: int
    ticket_id: int
    merchant_id: int
    order_item_id: int | None = None
    change_type: str = "spec"
    current_spec: str | None = None
    requested_spec: str | None = None
    accepted_spec: str | None = None
    current_address: str | None = None
    requested_address: str | None = None
    accepted_address: str | None = None
    status: str
    buyer_note: str | None = None
    merchant_note: str | None = None
    expires_at: datetime | None = None
    responded_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class TicketOut(BaseModel):
    id: int
    ticket_no: str
    subject: str
    description: str
    expected_resolution: str | None = None
    target_spec: str | None = None
    category: str | None = None
    problem_type: str | None = None
    ticket_type: str | None = None
    resolution: str | None = None
    return_tracking_no: str | None = None
    operator_note: str | None = None
    workflow_step: int = 0
    workflow_steps: list[str] = []
    workflow_step_kinds: list[str] = []
    workflow_history: list[dict] = []
    confidence: float | None = None
    status: str
    priority: str
    ai_reply: str | None = None
    ai_result_json: dict[str, Any] | None = None
    escalation_reason: str | None = None
    feedback_result: str | None = None
    feedback_reason: str | None = None
    conversation_id: int | None = None
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None = None
    order: TicketOrderOut | None = None
    selected_order_items: list[TicketSelectedItemOut] = []
    execution: ExecutionOut | None = None
    merchant_confirmation: MerchantConfirmationOut | None = None
    agent_runs: list[AgentRunOut] = []
    token_usage: dict[str, Any] = {}


class TicketAdminOut(TicketOut):
    customer_id: int
    customer_name: str
    customer_phone: str | None = None
    assignee_id: int | None = None
    assignee_name: str | None = None
    linked_conversation_status: str | None = None


class PlatformTicketUpdateRequest(BaseModel):
    status: str


class TicketResolveRequest(BaseModel):
    """人工处理结果。resolution 取值见 RESOLUTION_LABELS。"""

    resolution: str
    refund_amount: Decimal | None = Field(default=None, ge=0)
    return_tracking_no: str | None = Field(default=None, max_length=64)
    note: str | None = Field(default=None, max_length=500)


class TicketClarifyRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000)


class MerchantConfirmationSpecOption(BaseModel):
    sku_id: str
    spec: str | None = None
    price: Decimal | None = None


class MerchantConfirmationListItem(BaseModel):
    id: int
    ticket_id: int
    order_no: str | None = None
    product_name: str | None = None
    quantity: int | None = None
    change_type: str = "spec"
    current_spec: str | None = None
    current_price: Decimal | None = None
    requested_spec: str | None = None
    accepted_spec: str | None = None
    current_address: str | None = None
    requested_address: str | None = None
    accepted_address: str | None = None
    status: str
    buyer_note: str | None = None
    merchant_note: str | None = None
    expires_at: datetime | None = None
    responded_at: datetime | None = None
    created_at: datetime
    available_specs: list[MerchantConfirmationSpecOption] = []


class MerchantConfirmationAcceptRequest(BaseModel):
    accepted_spec: str | None = Field(default=None, max_length=200)
    accepted_address: str | None = Field(default=None, max_length=500)
    note: str | None = Field(default=None, max_length=500)


class MerchantConfirmationRejectRequest(BaseModel):
    note: str | None = Field(default=None, max_length=500)


class MerchantInterceptRequest(BaseModel):
    success: bool
    note: str | None = Field(default=None, max_length=500)


class MerchantReturnItemOut(BaseModel):
    product_name: str
    sku_spec: str | None = None
    quantity: int


class MerchantReturnExecutionOut(BaseModel):
    id: int
    ticket_id: int
    ticket_no: str
    order_no: str
    order_status: str
    status: str
    items: list[MerchantReturnItemOut] = []
    planned_refund_amount: Decimal | None = None
    logistics_company: str | None = None
    tracking_no: str | None = None
    return_tracking_no: str | None = None
    buyer_note: str | None = None
    failed_reason: str | None = None
    requested_at: datetime
    received_at: datetime | None = None
    refunded_at: datetime | None = None
    audit_history: list[dict[str, Any]] = []


class ReturnShipmentRequest(BaseModel):
    carrier: str = Field(min_length=1, max_length=64)
    tracking_no: str = Field(min_length=1, max_length=64)


class ConfirmReceiptRequest(BaseModel):
    received: bool = True
    note: str | None = Field(default=None, max_length=500)


TicketFeedbackResponse.model_rebuild()
