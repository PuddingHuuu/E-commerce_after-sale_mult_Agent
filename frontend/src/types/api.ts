export type Role = 'consumer' | 'platform' | 'merchant'

export interface AuthUser {
  id: number
  role: Role
  login_name: string
  display_name: string
  phone: string | null
  merchant_id?: number | null
  store_name?: string | null
}

export interface AuthResponse {
  token: string
  expires_at: string
  user: AuthUser
}

export interface Page<T> {
  items: T[]
  total: number
  page: number
  page_size: number
  counts?: Record<string, number> | null
}

export interface OrderItem {
  id: number
  product_id: number | null
  sku_id: string | null
  product_name: string
  sku_spec: string | null
  unit_price: string
  quantity: number
  item_amount: string
  discount_amount: string
  pay_amount: string
  refund_quantity: number
  refund_amount: string
}

export interface Order {
  id: number
  order_no: string
  user_id: number
  shop_id: number
  order_status: string
  payment_status: string
  shipping_status: string
  after_sale_status: string
  after_sale_result: string | null
  after_sale_ticket_type: string | null
  after_sale_ticket_no: string | null
  currency: string
  goods_amount: string
  discount_amount: string
  freight_amount: string
  payable_amount: string
  paid_amount: string
  refund_amount: string
  payment_method: string | null
  order_source: string
  buyer_note: string | null
  cancel_reason: string | null
  receiver_name: string
  receiver_phone: string
  receiver_city: string | null
  receiver_address: string | null
  logistics_company: string | null
  tracking_no: string | null
  item_count: number
  paid_at: string | null
  shipped_at: string | null
  received_at: string | null
  completed_at: string | null
  cancelled_at: string | null
  created_at: string
  updated_at: string
  items: OrderItem[]
  customer_name?: string | null
  customer_phone?: string | null
  ticket_count?: number
  latest_ticket_no?: string | null
  latest_ticket_status?: string | null
}

export interface LlmCallRecord {
  agent: string
  attempt: number
  model: string | null
  status: string
  prompt_tokens: number | null
  completion_tokens: number | null
  duration_ms: number | null
  error: string | null
}

export interface AgentRun {
  id: number
  agent_name: string
  sequence: number
  run_round: number
  status: string
  model_name: string | null
  prompt_version: string | null
  input_json: Record<string, unknown> | null
  output_json: Record<string, unknown> | null
  error_message: string | null
  prompt_tokens: number | null
  completion_tokens: number | null
  duration_ms: number | null
  created_at: string
}

export interface TicketTokenUsage {
  prompt_tokens: number
  completion_tokens: number
  total_tokens: number
  llm_calls: number
  by_agent?: Record<
    string,
    { prompt_tokens: number; completion_tokens: number; total_tokens: number }
  >
}

export interface MerchantConfirmation {
  id: number
  ticket_id: number
  merchant_id: number
  order_item_id: number | null
  change_type: string
  current_spec: string | null
  requested_spec: string | null
  accepted_spec: string | null
  current_address: string | null
  requested_address: string | null
  accepted_address: string | null
  status: string
  buyer_note: string | null
  merchant_note: string | null
  expires_at: string | null
  responded_at: string | null
  created_at: string
  updated_at: string
}

export interface MerchantConfirmationSpecOption {
  sku_id: string
  spec: string | null
  price: string | null
}

export interface MerchantConfirmationListItem {
  id: number
  ticket_id: number
  order_no: string | null
  product_name: string | null
  quantity: number | null
  change_type: string
  current_spec: string | null
  current_price: string | null
  requested_spec: string | null
  accepted_spec: string | null
  current_address: string | null
  requested_address: string | null
  accepted_address: string | null
  status: string
  buyer_note: string | null
  merchant_note: string | null
  expires_at: string | null
  responded_at: string | null
  created_at: string
  available_specs: MerchantConfirmationSpecOption[]
}

export interface TicketExecution {
  id: number
  ticket_id: number
  execution_type: string
  status: string
  selected_item_ids: number[] | null
  selected_item_quantities: Record<string, number> | null
  planned_refund_amount: string | null
  actual_refund_amount: string | null
  return_tracking_no: string | null
  return_carrier: string | null
  return_deadline: string | null
  requested_at: string
  shipped_at: string | null
  received_at: string | null
  refunded_at: string | null
  failed_reason: string | null
  audit_history: { action: string; actor: string; result: string; note: string | null; at: string }[]
  created_at: string
  updated_at: string
}

export interface ProposedActionOption {
  key: string
  label: string
  description: string
  kind: 'execute' | 'guidance' | 'human'
  ticket_type: string
  resolution: string | null
  policy_ref: string
  recommended?: boolean
  execution_type?: string | null
  payload?: Record<string, unknown>
}

export interface ProposedActions {
  version: number
  source: string
  phase: string
  intro: string
  primary_key: string
  status?: string
  expires_at?: string | null
  options: ProposedActionOption[]
}

export interface ActionPreviewItem {
  product_name: string
  sku_spec: string | null
  quantity: number
}

export interface ActionPreview {
  title: string
  summary: string
  order_no: string | null
  items: ActionPreviewItem[]
  planned_refund_amount: string | null
  steps: string[]
  warnings: string[]
  expires_at: string | null
}

export interface SelectedAction {
  key: string
  status?: string
  kind: string
  ticket_type: string | null
  resolution: string | null
  label?: string
  selected_at: string
  expires_at?: string | null
  confirmed_at?: string
  preview?: ActionPreview | null
  execution_id?: number
  conversation_id?: number
}

export interface MerchantReturnItem {
  product_name: string
  sku_spec: string | null
  quantity: number
}

export interface MerchantReturnExecution {
  id: number
  ticket_id: number
  ticket_no: string
  order_no: string
  order_status: string
  status: string
  items: MerchantReturnItem[]
  planned_refund_amount: string | null
  logistics_company: string | null
  tracking_no: string | null
  return_tracking_no: string | null
  buyer_note: string | null
  failed_reason: string | null
  requested_at: string
  received_at: string | null
  refunded_at: string | null
  audit_history: { action: string; actor: string; result: string; note: string | null; at: string }[]
}

export interface TicketOrder {
  id: number
  order_no: string
  order_status: string
  product_name: string
  product_spec: string | null
  item_count: number
  amount: string | null
}

export interface TicketSelectedItem {
  id: number
  product_name: string
  sku_spec: string | null
  quantity: number
  selected_quantity: number
  pay_amount: string
  refund_quantity: number
  refund_amount: string
}

export interface Ticket {
  id: number
  ticket_no: string
  subject: string
  description: string
  expected_resolution: string | null
  target_spec: string | null
  category: string | null
  problem_type: string | null
  ticket_type: string | null
  resolution: string | null
  return_tracking_no: string | null
  operator_note: string | null
  workflow_step: number
  workflow_steps: string[]
  workflow_step_kinds: string[]
  workflow_history: { step: string; index: number; note: string; operator: string; at: string }[]
  confidence: number | null
  status: string
  priority: string
  ai_reply: string | null
  ai_result_json: {
    category?: string
    confidence?: number
    steps?: string[]
    problem_type?: string
    decision?: { ticket_type?: string; policy_ref?: string; reason?: string; freight_payer?: string }
    classification?: {
      intent?: string
      confidence?: number
      need_human?: boolean
      review_required?: boolean
      review_reason?: string | null
      target_spec?: string | null
      target_address?: string | null
      available_specs?: string[]
      change_type?: string | null
    }
    ticket_result?: {
      need_human?: boolean
      review_required?: boolean
      review_reason?: string | null
      order_update_plan?: {
        action?: string
        resolution?: string
        refund_amount?: string | null
        requires_human_approval?: boolean
        reason?: string
      } | null
    }
    proposed_actions?: ProposedActions | null
    selected_action?: SelectedAction | null
    clarification?: {
      needed_info?: string
      source?: string
      round?: number
    } | null
    review_required?: boolean
    review_reason?: string | null
    emotion?: string
    reply_source?: string
    facts?: Record<string, unknown>
    reply?: string
    model?: string
    run_round?: number
    llm_usage?: {
      prompt_tokens?: number
      completion_tokens?: number
      total_tokens?: number
      llm_calls?: number
      calls?: LlmCallRecord[]
    }
    verify_history?: {
      attempt: number
      passed?: boolean
      errors?: string[]
      retry_allowed?: boolean
    }[]
  } | null
  escalation_reason: string | null
  feedback_result: string | null
  feedback_reason: string | null
  conversation_id: number | null
  created_at: string
  updated_at: string
  resolved_at: string | null
  order: TicketOrder | null
  selected_order_items: TicketSelectedItem[]
  execution: TicketExecution | null
  merchant_confirmation: MerchantConfirmation | null
  agent_runs: AgentRun[]
  token_usage?: TicketTokenUsage
  customer_id?: number
  customer_name?: string
  customer_phone?: string | null
  assignee_id?: number | null
  assignee_name?: string | null
  linked_conversation_status?: string | null
}

export interface FeedbackResponse {
  ticket: Ticket
  conversation_id: number | null
}

export interface ConversationSummary {
  id: number
  status: string
  customer_id: number
  customer_name: string
  order_id: number | null
  order_no: string | null
  order_product: string | null
  assigned_agent_name: string | null
  merchant_id: number | null
  merchant_name: string | null
  last_message: string | null
  ticket_numbers: string[]
  created_at: string
  updated_at: string
}

export interface Message {
  id: number
  conversation_id: number
  sender_type: 'customer' | 'platform' | 'merchant' | 'system'
  sender_id: number | null
  sender_name: string | null
  content: string
  created_at: string
}

export interface LinkedTicket {
  id: number
  ticket_no: string
  subject: string
  status: string
  category: string | null
  problem_type: string | null
  ticket_type: string | null
  updated_at: string
}

export interface ConversationDetail {
  conversation: ConversationSummary
  messages: Message[]
  linked_tickets: LinkedTicket[]
}

export interface MerchantOption {
  id: number
  store_name: string
  contact_name: string | null
  phone: string | null
}

export type TestsetEngine = 'quick' | 'sandbox'

export interface TestsetSandboxExtra {
  ticket?: {
    status: string | null
    ticket_type: string | null
    problem_type: string | null
    resolution: string | null
    need_human: boolean
    escalation_reason: string | null
    ai_reply: string | null
    confidence: number | null
  }
  order?: {
    id?: number | null
    order_no?: string | null
    order_status: string | null
    payment_status: string | null
    shipping_status: string | null
    after_sale_status: string | null
    item_count?: number | null
    goods_amount?: string | number | null
    paid_amount: string | number | null
    refund_amount: string | number | null
    items?: {
      id?: number
      product_id?: number | null
      sku_id?: string | null
      product_name: string
      sku_spec?: string | null
      unit_price?: string | number | null
      quantity: number
      pay_amount?: string | number | null
      selected_quantity?: number
      refund_quantity?: number
      refund_amount?: string | number | null
    }[]
  }
  order_phase?: string | null
  gate?: {
    verdict?: string
    phase?: string
    policy_ref?: string
    reason?: string
  } | null
  verify?: {
    passed?: boolean
    errors?: string[]
    retry_allowed?: boolean
  } | null
  knowledge?: {
    citations?: Record<string, unknown> | null
    warnings?: string[]
    policy?: string | null
    script_id?: string | null
  }
  agent_runs?: {
    agent_name: string
    sequence: number
    run_round?: number
    status: string
    model_name: string | null
    prompt_tokens?: number
    completion_tokens?: number
    duration_ms: number | null
  }[]
  token_usage?: {
    prompt_tokens?: number
    completion_tokens?: number
    total_tokens?: number
    llm_calls?: number
    calls?: LlmCallRecord[]
  }
  llm_usage?: {
    prompt_tokens?: number
    completion_tokens?: number
    total_tokens?: number
    llm_calls?: number
    calls?: LlmCallRecord[]
  }
  timings?: Record<string, number>
  merchant_confirmation?: {
    status: string
    change_type: string
    requested_spec?: string | null
    requested_address?: string | null
  } | null
  conversation?: {
    id: number
    status: string
    message_count: number
  } | null
  execution?: {
    execution_type: string
    status: string
    actual_refund_amount?: string | number | null
  } | null
  state_errors?: string[]
  checks?: Record<string, boolean>
  flow_ok?: boolean
  entry_gate?: string | null
  entry_code?: string | null
  entry_message?: string | null
  intent?: string | null
  comfort_options?: string[] | null
}

export interface TestsetCaseResult {
  id: string
  case_id: string
  run_id: number
  suite: string | null
  issue_ref: string | null
  text: string | null
  phase: string | null
  category: string | null
  source: string | null
  expected_problem_type: string | null
  expected_action: string | null
  allowed_ticket_types: string[]
  allowed_actions: string[]
  pred_problem_type: string | null
  pred_action: string | null
  pred_intent?: string | null
  entry_gate?: string | null
  confidence: number | null
  ticket_type: string | null
  need_human: boolean | null
  policy_ref: string | null
  reason: string | null
  problem_ok: boolean | null
  action_ok: boolean | null
  passed: boolean
  error: string | null
  duration_ms: number
  prompt_tokens?: number
  completion_tokens?: number
  total_tokens?: number
  llm_calls?: number
  extra_json: TestsetSandboxExtra | null
  created_at: string | null
}

export interface TestsetCase {
  id: string
  suite: string
  text: string
  phase: string
  category: string
  problem_type: string | null
  action: string | null
  source: string
  issue_ref?: string
  intent?: string | null
  policy_ref?: string | null
  expected_entry_gate?: string | null
  expected_need_human?: boolean | null
  expected_script_id?: string | null
  expected_options_contains?: string[]
  expected_options_not_contains?: string[]
  items?: {
    product_id?: number | null
    product_name?: string | null
    category?: string | null
    sku_id?: string | null
    quantity?: number
    selected_quantity?: number
  }[]
  fixture_order_no?: string | null
  allowed_ticket_types?: string[]
  allowed_actions?: string[]
  latest?: TestsetCaseResult | null
}

export interface TestsetSelectOption {
  value: string | number
  label: string
}

export interface TestsetProductOption extends TestsetSelectOption {
  value: number
  name: string
  category: string
  skus?: { sku_id: string; spec?: string | null; price?: string | number | null }[]
}

export interface TestsetOptions {
  suites: TestsetSelectOption[]
  phases: string[]
  categories: string[]
  problem_types: TestsetSelectOption[]
  actions: TestsetSelectOption[]
  intents: TestsetSelectOption[]
  ticket_types: TestsetSelectOption[]
  policy_refs: TestsetSelectOption[]
  script_ids: TestsetSelectOption[]
  entry_gates: TestsetSelectOption[]
  need_human_options: TestsetSelectOption[]
  products: TestsetProductOption[]
  option_suggestions: string[]
}

export interface TestsetCaseUpdatePayload {
  text: string
  suite: string
  phase: string
  items: { product_id: number; quantity: number; selected_quantity: number }[]
  problem_type: string | null
  action: string | null
  intent: string | null
  policy_ref: string | null
  allowed_ticket_types: string[]
  allowed_actions: string[]
  expected_entry_gate: string | null
  expected_need_human: boolean | null
  expected_script_id: string | null
  expected_options_contains: string[]
  expected_options_not_contains: string[]
}

export interface TestsetItem extends TestsetCaseResult {}

export interface TestsetRunSummaryStats {
  total: number
  passed: number
  pass_rate: number
  problem_ok: number
  problem_accuracy: number
  judged: number
  action_ok: number
  action_accuracy: number
  need_human: number
  prompt_tokens?: number
  completion_tokens?: number
  total_tokens?: number
  llm_calls?: number
  avg_tokens_per_case?: number
  ticket_type_counts: Record<string, number>
  by_suite: Record<string, { total: number; passed: number; pass_rate: number }>
  error_count: number
}

export interface TestsetRunSummary {
  id: number
  engine: TestsetEngine
  scope: 'full' | 'single'
  total_cases: number
  passed: number
  pass_rate: number
  duration_ms: number
  prompt_tokens?: number
  completion_tokens?: number
  total_tokens?: number
  llm_calls?: number
  summary: TestsetRunSummaryStats
  triggered_by: number | null
  operator_name: string | null
  created_at: string | null
}

export interface TestsetRunDetail extends TestsetRunSummary {
  items: TestsetItem[]
}

export interface TestsetOverview {
  total: number
  engine: TestsetEngine
  latest_run: TestsetRunSummary | null
  cases: TestsetCase[]
}

export type TestsetJobStatus =
  | 'queued'
  | 'running'
  | 'cancelling'
  | 'completed'
  | 'cancelled'
  | 'failed'

export interface TestsetJob {
  id: string
  engine: TestsetEngine
  status: TestsetJobStatus
  total: number
  completed: number
  passed: number
  failed: number
  progress: number
  result_run_id: number | null
  error: string | null
  created_at: string | null
  finished_at: string | null
}

export interface TestsetRunResult extends TestsetRunDetail {}
