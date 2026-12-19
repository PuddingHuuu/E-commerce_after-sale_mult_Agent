import type {
  ConversationDetail,
  ConversationSummary,
  MerchantOption,
  Message,
  Order,
  Page,
  TestsetCase,
  TestsetCaseUpdatePayload,
  TestsetEngine,
  TestsetJob,
  TestsetOptions,
  TestsetOverview,
  TestsetRunDetail,
  TestsetRunSummary,
  Ticket,
} from '@/types/api'
import { apiRequest } from './client'

export interface PlatformTicketQuery {
  group?: string
  status?: string
  keyword?: string
  page?: number
  page_size?: number
}

export interface TicketResolvePayload {
  resolution: string
  refund_amount?: number | null
  return_tracking_no?: string | null
  note?: string | null
}

export interface PlatformOrderQuery {
  keyword?: string
  status?: string
  page?: number
  page_size?: number
}

export interface PlatformConversationQuery {
  status?: string
  keyword?: string
  page?: number
  page_size?: number
}

export const platformApi = {
  getTickets(params: PlatformTicketQuery = {}): Promise<Page<Ticket>> {
    return apiRequest<Page<Ticket>>('platform', {
      method: 'GET',
      url: '/platform/tickets',
      params,
    })
  },

  getTicket(ticketId: number): Promise<Ticket> {
    return apiRequest<Ticket>('platform', {
      method: 'GET',
      url: `/platform/tickets/${ticketId}`,
    })
  },

  updateTicket(ticketId: number, status: string): Promise<Ticket> {
    return apiRequest<Ticket>('platform', {
      method: 'PATCH',
      url: `/platform/tickets/${ticketId}`,
      data: { status },
    })
  },

  resolveTicket(ticketId: number, payload: TicketResolvePayload): Promise<Ticket> {
    return apiRequest<Ticket>('platform', {
      method: 'POST',
      url: `/platform/tickets/${ticketId}/resolve`,
      data: payload,
    })
  },

  advanceTicket(ticketId: number, note?: string | null): Promise<Ticket> {
    return apiRequest<Ticket>('platform', {
      method: 'POST',
      url: `/platform/tickets/${ticketId}/advance`,
      data: { note: note ?? null },
    })
  },

  confirmReturn(ticketId: number, payload: { received: boolean; note?: string | null }): Promise<Ticket> {
    return apiRequest<Ticket>('platform', {
      method: 'POST',
      url: `/platform/tickets/${ticketId}/confirm-return`,
      data: payload,
    })
  },

  getOrders(params: PlatformOrderQuery = {}): Promise<Page<Order>> {
    return apiRequest<Page<Order>>('platform', {
      method: 'GET',
      url: '/platform/orders',
      params,
    })
  },

  getConversations(params: PlatformConversationQuery = {}): Promise<Page<ConversationSummary>> {
    return apiRequest<Page<ConversationSummary>>('platform', {
      method: 'GET',
      url: '/platform/conversations',
      params,
    })
  },

  getConversation(conversationId: number): Promise<ConversationDetail> {
    return apiRequest<ConversationDetail>('platform', {
      method: 'GET',
      url: `/platform/conversations/${conversationId}`,
    })
  },

  acceptConversation(conversationId: number): Promise<ConversationSummary> {
    return apiRequest<ConversationSummary>('platform', {
      method: 'POST',
      url: `/platform/conversations/${conversationId}/accept`,
    })
  },

  sendMessage(conversationId: number, content: string): Promise<Message> {
    return apiRequest<Message>('platform', {
      method: 'POST',
      url: `/platform/conversations/${conversationId}/messages`,
      data: { content },
    })
  },

  searchMerchants(keyword = ''): Promise<MerchantOption[]> {
    return apiRequest<MerchantOption[]>('platform', {
      method: 'GET',
      url: '/platform/merchants',
      params: { keyword },
    })
  },

  inviteMerchant(conversationId: number, merchantId: number): Promise<{
    conversation: ConversationSummary
    merchant: MerchantOption
  }> {
    return apiRequest('platform', {
      method: 'POST',
      url: `/platform/conversations/${conversationId}/invite-merchant`,
      data: { merchant_id: merchantId },
    })
  },

  closeConversation(conversationId: number): Promise<ConversationSummary> {
    return apiRequest<ConversationSummary>('platform', {
      method: 'POST',
      url: `/platform/conversations/${conversationId}/close`,
    })
  },

  getTestset(engine: TestsetEngine = 'quick'): Promise<TestsetOverview> {
    return apiRequest('platform', {
      method: 'GET',
      url: '/platform/testset',
      params: { engine },
    })
  },

  getTestsetOptions(): Promise<TestsetOptions> {
    return apiRequest('platform', {
      method: 'GET',
      url: '/platform/testset/options',
    })
  },

  updateTestsetCase(caseId: string, payload: TestsetCaseUpdatePayload): Promise<TestsetCase> {
    return apiRequest('platform', {
      method: 'PATCH',
      url: `/platform/testset/cases/${encodeURIComponent(caseId)}`,
      data: payload,
    })
  },

  runTestset(engine: TestsetEngine = 'quick'): Promise<TestsetRunDetail> {
    return apiRequest('platform', {
      method: 'POST',
      url: '/platform/testset/run',
      data: { engine },
      timeout: engine === 'sandbox' ? 600_000 : 300_000,
    })
  },

  startTestsetRun(engine: TestsetEngine = 'quick'): Promise<TestsetJob> {
    return apiRequest('platform', {
      method: 'POST',
      url: '/platform/testset/jobs',
      data: { engine },
    })
  },

  getTestsetJob(jobId: string): Promise<TestsetJob> {
    return apiRequest('platform', {
      method: 'GET',
      url: `/platform/testset/jobs/${jobId}`,
    })
  },

  cancelTestsetJob(jobId: string): Promise<TestsetJob> {
    return apiRequest('platform', {
      method: 'POST',
      url: `/platform/testset/jobs/${jobId}/cancel`,
    })
  },

  runTestsetCase(caseId: string, engine: TestsetEngine = 'quick'): Promise<TestsetRunDetail> {
    return apiRequest('platform', {
      method: 'POST',
      url: `/platform/testset/cases/${encodeURIComponent(caseId)}/run`,
      data: { engine },
      timeout: engine === 'sandbox' ? 180_000 : 60_000,
    })
  },

  getTestsetRuns(
    params: { engine?: TestsetEngine; page?: number; page_size?: number } = {},
  ): Promise<Page<TestsetRunSummary>> {
    return apiRequest('platform', {
      method: 'GET',
      url: '/platform/testset/runs',
      params,
    })
  },

  getTestsetRun(runId: number): Promise<TestsetRunDetail> {
    return apiRequest('platform', {
      method: 'GET',
      url: `/platform/testset/runs/${runId}`,
    })
  },
}
