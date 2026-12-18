import type { Role } from '@/types/api'

export type Tone = 'blue' | 'amber' | 'green' | 'gray' | 'red' | 'orange' | 'violet'

export interface Meta {
  label: string
  tone: Tone
}

export const roleMeta: Record<Role, { label: string; home: string; accent: string }> = {
  consumer: {
    label: '消费者',
    home: '/consumer/orders',
    accent: '#b07d62',
  },
  platform: {
    label: '平台客服',
    home: '/platform/tickets',
    accent: '#2f6fe4',
  },
  merchant: {
    label: '商家',
    home: '/merchant/conversations',
    accent: '#7d9b84',
  },
}

export const orderStatusMeta: Record<string, Meta> = {
  pending_payment: { label: '待付款', tone: 'amber' },
  pending_shipment: { label: '待发货', tone: 'orange' },
  shipped: { label: '待收货', tone: 'blue' },
  received: { label: '待评价', tone: 'violet' },
  completed: { label: '已完成', tone: 'gray' },
  refunding: { label: '退款中', tone: 'red' },
  cancelled: { label: '订单已取消', tone: 'gray' },
}

export const ticketStatusMeta: Record<string, Meta> = {
  ai_processing: { label: 'AI 处理中', tone: 'blue' },
  awaiting_clarification: { label: '待补充信息', tone: 'amber' },
  awaiting_feedback: { label: '待用户反馈', tone: 'violet' },
  waiting_merchant: { label: '等待商家确认', tone: 'violet' },
  waiting_human: { label: '等待人工接入', tone: 'amber' },
  human_processing: { label: '人工处理中', tone: 'green' },
  executing: { label: '售后执行中', tone: 'blue' },
  resolved: { label: '已解决', tone: 'green' },
  closed: { label: '售后已关闭', tone: 'gray' },
  cancelled: { label: '售后已取消', tone: 'gray' },
}

export const executionStatusMeta: Record<string, Meta> = {
  awaiting_return: { label: '待寄回商品', tone: 'amber' },
  awaiting_intercept: { label: '待商家拦截', tone: 'amber' },
  intercept_failed: { label: '拦截失败，请拒收', tone: 'red' },
  return_in_transit: { label: '退货运输中', tone: 'blue' },
  pending_receipt: { label: '待商家收货', tone: 'amber' },
  refunding: { label: '退款中', tone: 'blue' },
  repairing: { label: '维修中', tone: 'blue' },
  reshipping: { label: '寄回中', tone: 'blue' },
  completed: { label: '执行完成', tone: 'green' },
  failed: { label: '执行失败', tone: 'red' },
  cancelled: { label: '执行已取消', tone: 'gray' },
}

export const executionStatusLabels: Record<string, string> = Object.fromEntries(
  Object.entries(executionStatusMeta).map(([key, value]) => [key, value.label]),
)

export function getExecutionStatus(status: string): Meta {
  return executionStatusMeta[status] ?? { label: status, tone: 'gray' }
}

export const conversationStatusMeta: Record<string, Meta> = {
  waiting: { label: '等待接入', tone: 'amber' },
  human: { label: '人工处理中', tone: 'green' },
  closed: { label: '已结束', tone: 'gray' },
}

export const priorityMeta: Record<string, Meta> = {
  low: { label: '低', tone: 'gray' },
  normal: { label: '中', tone: 'blue' },
  high: { label: '高', tone: 'orange' },
  urgent: { label: '紧急', tone: 'red' },
}

export const resolutionLabels: Record<string, string> = {
  refunded: '已退款',
  exchanged: '已换货',
  repaired: '已维修',
  rejected: '售后已驳回',
  cancelled: '订单已取消',
  closed: '售后已关闭',
}

export function resolutionLabel(value: string | null | undefined): string {
  if (!value) return ''
  return resolutionLabels[value] ?? value
}

export const problemTypeLabels: Record<string, string> = {
  质量问题: '质量问题',
  发错货: '发错货',
  退换货申请: '退换货申请',
  物流未收到: '物流未收到',
  订单履约: '订单履约',
  发票与凭证: '发票与凭证',
  其他: '其他',
}

export const ticketTypeLabels: Record<string, string> = {
  refund_only: '仅退款',
  return_refund: '退货退款',
  exchange: '换货',
  repair: '维修',
  logistics: '物流跟进',
  urge_shipment: '催发货',
  order_modify: '订单修改',
  cancel_order: '取消订单',
  invoice: '开票',
  reject: '不予受理',
  clarify: '需澄清',
  comfort: '情绪安抚',
  other: '其他处理',
}

export const orderSourceLabels: Record<string, string> = {
  app: 'APP',
  web: '网页',
  h5: 'H5',
  mini_program: '小程序',
  customer_service: '客服代下单',
}

export const paymentMethodLabels: Record<string, string> = {
  wechat: '微信支付',
  alipay: '支付宝',
  bank_card: '银行卡',
}

export const senderLabels: Record<string, string> = {
  customer: '消费者',
  platform: '平台客服',
  merchant: '商家客服',
  system: '系统',
}

export const buyerOrderTabs = [
  { key: 'all', label: '全部' },
  { key: 'pending_payment', label: '待付款' },
  { key: 'pending_shipment', label: '待发货' },
  { key: 'shipped', label: '待收货' },
  { key: 'received', label: '待评价' },
  { key: 'completed', label: '已完成' },
  { key: 'after_sale', label: '退款/售后' },
  { key: 'cancelled', label: '订单已取消' },
]

export const platformTicketGroups = [
  { key: 'ai', label: 'AI 处理中' },
  { key: 'merchant', label: '商家确认' },
  { key: 'human', label: '转人工' },
  { key: 'ended', label: '已结束' },
]

export const merchantConfirmationStatusMeta: Record<string, Meta> = {
  pending: { label: '待商家确认', tone: 'amber' },
  accepted: { label: '商家已确认', tone: 'green' },
  rejected: { label: '商家已拒绝', tone: 'red' },
  cancelled: { label: '确认已取消', tone: 'gray' },
  expired: { label: '确认已过期', tone: 'gray' },
}

export const merchantConfirmationStatusLabels: Record<string, string> = Object.fromEntries(
  Object.entries(merchantConfirmationStatusMeta).map(([key, value]) => [key, value.label]),
)

export const afterSaleStatusLabels: Record<string, string> = {
  none: '暂无售后',
  processing: '售后处理中',
  completed: '售后已完成',
  rejected: '售后已拒绝',
}

export function afterSaleStatusLabel(status: string | null | undefined): string {
  return afterSaleStatusLabels[status || 'none'] || '售后处理中'
}

export const platformConversationFilters = [
  { key: '', label: '全部' },
  { key: 'waiting', label: '等待接入' },
  { key: 'human', label: '人工处理中' },
  { key: 'closed', label: '已结束' },
]

export const agentNameLabels: Record<string, string> = {
  classifier: '分类 Agent',
  order_query: '订单检索',
  product_query: '商品检索',
  policy: '规则判定',
  gate: '状态门禁',
  knowledge: '知识检索',
  reply: '回复 Agent',
  gate_reply: '门禁回复',
  verify: '结果校验',
  pipeline: '流程编排',
  // 兼容历史演示数据
  classification: '分类 Agent',
  retrieval: '订单检索',
  handoff: '转人工',
}

export const agentStatusLabels: Record<string, string> = {
  success: '成功',
  failed: '失败',
  fallback: '规则降级',
}

export const afterSaleEligibleStatuses = new Set([
  'pending_payment',
  'pending_shipment',
  'shipped',
  'received',
  'completed',
  'refunding',
])

export function getOrderStatus(status: string): Meta {
  return orderStatusMeta[status] ?? { label: status, tone: 'gray' }
}

export function getTicketStatus(status: string): Meta {
  return ticketStatusMeta[status] ?? { label: status, tone: 'gray' }
}

export function getConversationStatus(status: string): Meta {
  return conversationStatusMeta[status] ?? { label: status, tone: 'gray' }
}

export function getPriority(status: string): Meta {
  return priorityMeta[status] ?? { label: status, tone: 'gray' }
}

export function getMerchantConfirmationStatus(status: string): Meta {
  return merchantConfirmationStatusMeta[status] ?? { label: status, tone: 'gray' }
}

export function problemTypeLabel(value: string | null | undefined): string {
  if (!value) return '待分类'
  return problemTypeLabels[value] ?? value
}

export function ticketTypeLabel(value: string | null | undefined): string {
  if (!value) return ''
  return ticketTypeLabels[value] ?? value
}

export function afterSaleResultLabel(
  result: string | null | undefined,
  ticketType?: string | null,
): string {
  if (!result) return ''
  if (result === 'refunded') {
    return ticketType === 'return_refund' ? '已退货退款' : '已退款'
  }
  if (result === 'exchanged') return '已换货'
  if (result === 'repaired') return '已维修'
  if (result === 'rejected') return '售后已驳回'
  if (result === 'cancelled') return '订单已取消'
  if (result === 'closed') return '售后已关闭'
  return result
}

