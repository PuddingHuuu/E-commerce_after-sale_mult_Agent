import type {
  ConversationDetail,
  ConversationSummary,
  MerchantConfirmationListItem,
  MerchantReturnExecution,
  Message,
  Page,
} from '@/types/api'
import { apiRequest } from './client'

export const merchantApi = {
  getConversations(params: {
    keyword?: string
    page?: number
    page_size?: number
  } = {}): Promise<Page<ConversationSummary>> {
    return apiRequest<Page<ConversationSummary>>('merchant', {
      method: 'GET',
      url: '/merchant/conversations',
      params,
    })
  },

  getConversation(conversationId: number): Promise<ConversationDetail> {
    return apiRequest<ConversationDetail>('merchant', {
      method: 'GET',
      url: `/merchant/conversations/${conversationId}`,
    })
  },

  sendMessage(conversationId: number, content: string): Promise<Message> {
    return apiRequest<Message>('merchant', {
      method: 'POST',
      url: `/merchant/conversations/${conversationId}/messages`,
      data: { content },
    })
  },

  listConfirmations(params: { status?: string } = {}): Promise<MerchantConfirmationListItem[]> {
    return apiRequest<MerchantConfirmationListItem[]>('merchant', {
      method: 'GET',
      url: '/merchant/confirmations',
      params,
    })
  },

  acceptConfirmation(
    confirmationId: number,
    payload: {
      accepted_spec?: string | null
      accepted_address?: string | null
      note?: string | null
    },
  ): Promise<MerchantConfirmationListItem> {
    return apiRequest<MerchantConfirmationListItem>('merchant', {
      method: 'POST',
      url: `/merchant/confirmations/${confirmationId}/accept`,
      data: payload,
    })
  },

  rejectConfirmation(
    confirmationId: number,
    payload: { note?: string | null } = {},
  ): Promise<MerchantConfirmationListItem> {
    return apiRequest<MerchantConfirmationListItem>('merchant', {
      method: 'POST',
      url: `/merchant/confirmations/${confirmationId}/reject`,
      data: payload,
    })
  },

  listReturnExecutions(params: { status?: string } = {}): Promise<MerchantReturnExecution[]> {
    return apiRequest<MerchantReturnExecution[]>('merchant', {
      method: 'GET',
      url: '/merchant/return-executions',
      params,
    })
  },

  interceptReturnExecution(
    executionId: number,
    payload: { success: boolean; note?: string | null },
  ): Promise<MerchantReturnExecution> {
    return apiRequest<MerchantReturnExecution>('merchant', {
      method: 'POST',
      url: `/merchant/return-executions/${executionId}/intercept`,
      data: payload,
    })
  },

  confirmReturnExecutionReceipt(
    executionId: number,
    payload: { received: boolean; note?: string | null },
  ): Promise<MerchantReturnExecution> {
    return apiRequest<MerchantReturnExecution>('merchant', {
      method: 'POST',
      url: `/merchant/return-executions/${executionId}/confirm-receipt`,
      data: payload,
    })
  },
}
