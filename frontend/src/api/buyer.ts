import type {
  ConversationDetail,
  ConversationSummary,
  FeedbackResponse,
  Message,
  Order,
  Page,
  Ticket,
} from '@/types/api'
import { apiRequest } from './client'

export interface BuyerOrderQuery {
  tab?: string
  tabs?: string
  keyword?: string
  page?: number
  page_size?: number
}

export interface CreateTicketPayload {
  order_id: number
  order_item_ids?: number[]
  items?: { order_item_id: number; quantity: number }[]
  description: string
  expected_resolution?: string | null
}

export const buyerApi = {
  getOrders(params: BuyerOrderQuery = {}): Promise<Page<Order>> {
    return apiRequest<Page<Order>>('consumer', {
      method: 'GET',
      url: '/buyer/orders',
      params,
    })
  },

  getOrder(orderId: number): Promise<Order> {
    return apiRequest<Order>('consumer', {
      method: 'GET',
      url: `/buyer/orders/${orderId}`,
    })
  },

  createTicket(payload: CreateTicketPayload): Promise<Ticket> {
    return apiRequest<Ticket>('consumer', {
      method: 'POST',
      url: '/buyer/tickets',
      data: payload,
    })
  },

  listTickets(
    params: { page?: number; page_size?: number; group?: string; keyword?: string } = {},
  ): Promise<Page<Ticket>> {
    return apiRequest<Page<Ticket>>('consumer', {
      method: 'GET',
      url: '/buyer/tickets',
      params,
    })
  },

  getTicket(ticketId: number): Promise<Ticket> {
    return apiRequest<Ticket>('consumer', {
      method: 'GET',
      url: `/buyer/tickets/${ticketId}`,
    })
  },

  feedback(
    ticketId: number,
    payload: { satisfied: boolean; reason?: string | null },
  ): Promise<FeedbackResponse> {
    return apiRequest<FeedbackResponse>('consumer', {
      method: 'POST',
      url: `/buyer/tickets/${ticketId}/feedback`,
      data: payload,
    })
  },

  chooseAction(ticketId: number, optionKey: string): Promise<FeedbackResponse> {
    return apiRequest<FeedbackResponse>('consumer', {
      method: 'POST',
      url: `/buyer/tickets/${ticketId}/choose-action`,
      data: { option_key: optionKey },
    })
  },

  confirmAction(ticketId: number): Promise<FeedbackResponse> {
    return apiRequest<FeedbackResponse>('consumer', {
      method: 'POST',
      url: `/buyer/tickets/${ticketId}/confirm-action`,
    })
  },

  clarifyTicket(ticketId: number, message: string): Promise<Ticket> {
    return apiRequest<Ticket>('consumer', {
      method: 'POST',
      url: `/buyer/tickets/${ticketId}/clarify`,
      data: { message },
    })
  },

  cancelTicket(ticketId: number): Promise<Ticket> {
    return apiRequest<Ticket>('consumer', {
      method: 'POST',
      url: `/buyer/tickets/${ticketId}/cancel`,
    })
  },

  submitReturnShipment(
    ticketId: number,
    payload: { carrier: string; tracking_no: string },
  ): Promise<Ticket> {
    return apiRequest<Ticket>('consumer', {
      method: 'POST',
      url: `/buyer/tickets/${ticketId}/return-shipment`,
      data: payload,
    })
  },

  getConversations(params: { keyword?: string; page?: number; page_size?: number } = {}): Promise<Page<ConversationSummary>> {
    return apiRequest<Page<ConversationSummary>>('consumer', {
      method: 'GET',
      url: '/buyer/conversations',
      params,
    })
  },

  getConversation(conversationId: number): Promise<ConversationDetail> {
    return apiRequest<ConversationDetail>('consumer', {
      method: 'GET',
      url: `/buyer/conversations/${conversationId}`,
    })
  },

  sendMessage(conversationId: number, content: string): Promise<Message> {
    return apiRequest<Message>('consumer', {
      method: 'POST',
      url: `/buyer/conversations/${conversationId}/messages`,
      data: { content },
    })
  },
}
