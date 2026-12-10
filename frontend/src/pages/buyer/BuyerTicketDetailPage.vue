<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  ArrowLeft,
  Box,
  ChatDotRound,
  Check,
  Clock,
  Headset,
  MagicStick,
  Warning,
} from '@element-plus/icons-vue'
import type { Ticket } from '@/types/api'
import { buyerApi } from '@/api/buyer'
import { getErrorMessage, showError } from '@/api/http'
import {
  formatAmount,
  formatDateTime,
  fromNow,
} from '@/utils/format'
import {
  executionStatusLabels,
  merchantConfirmationStatusLabels,
  problemTypeLabel,
  ticketTypeLabel,
} from '@/utils/labels'
import StatusTag from '@/components/common/StatusTag.vue'

const route = useRoute()
const router = useRouter()

const ticket = ref<Ticket | null>(null)
const loading = ref(true)
const submittingFeedback = ref(false)
const submittingClarify = ref(false)
const submittingReturn = ref(false)
const cancellingTicket = ref(false)
const clarifyMessage = ref('')
const returnCarrier = ref('')
const returnTracking = ref('')
const loadError = ref('')
let timer: number | null = null

const ticketId = computed(() => Number(route.params.id))

const canFeedback = computed(() => ticket.value?.status === 'awaiting_feedback')
const canClarify = computed(() => ticket.value?.status === 'awaiting_clarification')
const clarifySpecOptions = computed<string[]>(() => {
  const options = ticket.value?.ai_result_json?.classification?.available_specs
  return Array.isArray(options) ? options.filter((item): item is string => Boolean(item)) : []
})
const canCancelTicket = computed(() => {
  const status = ticket.value?.status || ''
  if (
    ![
      'ai_processing',
      'awaiting_clarification',
      'awaiting_feedback',
      'waiting_merchant',
      'waiting_human',
      'human_processing',
      'executing',
    ].includes(status)
  ) {
    return false
  }
  const executionStatus = ticket.value?.execution?.status
  return !['return_in_transit', 'pending_receipt', 'refunding', 'repairing', 'reshipping', 'completed'].includes(executionStatus || '')
})
const aiReviewRequired = computed(() => {
  const data = ticket.value?.ai_result_json
  return Boolean(
    data?.review_required ||
      data?.classification?.review_required ||
      data?.ticket_result?.review_required,
  )
})
const executionPlan = computed(
  () => ticket.value?.ai_result_json?.ticket_result?.order_update_plan || null,
)
const hasExecutionPlan = computed(() => Boolean(executionPlan.value))
const executionPlanText = computed(() => {
  const plan = executionPlan.value
  if (!plan) return ''
  const action = ticketTypeLabel(plan.action) || '处理方案'
  const amount = plan.refund_amount
    ? `，退款 ${formatAmount(plan.refund_amount)}`
    : ''
  return `${action}${amount}`
})
const hasConversation = computed(() => Boolean(ticket.value?.conversation_id))
const isClosed = computed(() =>
  ['resolved', 'closed', 'cancelled'].includes(ticket.value?.status || ''),
)
const isAiProcessing = computed(() => ticket.value?.status === 'ai_processing')
const hasHumanStage = computed(() =>
  Boolean(
    ticket.value?.conversation_id ||
      ['waiting_human', 'human_processing'].includes(ticket.value?.status || ''),
  ),
)
const merchantConfirmation = computed(() => ticket.value?.merchant_confirmation ?? null)
const hasMerchantStage = computed(
  () => Boolean(merchantConfirmation.value || ticket.value?.status === 'waiting_merchant'),
)

const progressSteps = computed(() => {
  const status = ticket.value?.status || ''
  const steps = [
    { key: 'submitted', label: '提交申请', active: false, done: true },
    {
      key: 'ai',
      label: 'AI 处理',
      active: status === 'ai_processing',
      done: status !== 'ai_processing',
    },
    {
      key: 'feedback',
      label: '结果确认',
      active: ['awaiting_feedback', 'awaiting_clarification'].includes(status),
      done: [
        'waiting_merchant',
        'waiting_human',
        'human_processing',
        'resolved',
        'closed',
        'cancelled',
      ].includes(status),
    },
  ]
  if (hasMerchantStage.value) {
    const confirmationStatus = merchantConfirmation.value?.status || ''
    steps.push({
      key: 'merchant',
      label: '商家确认',
      active: status === 'waiting_merchant',
      done:
        ['accepted', 'rejected', 'cancelled', 'expired'].includes(confirmationStatus) ||
        ['resolved', 'closed', 'cancelled'].includes(status),
    })
  }
  if (hasHumanStage.value) {
    steps.push({
      key: 'human',
      label: '人工处理',
      active: ['waiting_human', 'human_processing'].includes(status),
      done: ['resolved', 'closed'].includes(status),
    })
  }
  steps.push({
    key: 'done',
    label: '处理完成',
    active: false,
    done: ['resolved', 'closed', 'cancelled'].includes(status),
  })
  return steps
})

const statusTitle = computed(() => {
  const status = ticket.value?.status
  if (status === 'ai_processing') return 'AI 正在处理您的售后申请'
  if (status === 'awaiting_clarification') return '还需要您补充一些信息'
  if (status === 'awaiting_feedback') return 'AI 已生成处理建议，请确认结果'
  if (status === 'waiting_merchant') return '已发送商家确认换货规格'
  if (status === 'waiting_human') return '已转人工，正在等待平台客服接入'
  if (status === 'human_processing') return '平台客服正在处理您的问题'
  if (status === 'executing') return '售后执行中'
  if (status === 'resolved') return '售后问题已解决'
  if (status === 'closed') return '售后流程已结束'
  if (status === 'cancelled') return '本次售后已取消'
  return '售后处理详情'
})

const statusDescription = computed(() => {
  const status = ticket.value?.status
  if (status === 'ai_processing') {
    return '系统正在依次执行分类、数据检索和回复生成，通常只需要几秒钟。'
  }
  if (status === 'awaiting_clarification') {
    return 'AI 暂时无法判断具体处理方式，请补充商品问题、发生时间或期望的处理方式。'
  }
  if (status === 'awaiting_feedback') {
    return '如果 AI 的建议解决了您的问题，请点击已解决；如果仍有疑问，可以转人工继续沟通。'
  }
  if (status === 'waiting_merchant') {
    return '商品尚未发出，平台已将您的换货/改规格申请发送给商家确认，商家确认后系统会直接更新订单。'
  }
  if (status === 'waiting_human') {
    return 'AI 已停止处理，平台客服接入后即可在对话框内继续沟通。'
  }
  if (status === 'human_processing') {
    return '平台客服已经接入会话，您可以在对话框中继续补充问题。'
  }
  if (status === 'executing') {
    return '请按页面提示寄回商品或等待平台收货，执行完成后会更新订单。'
  }
  if (status === 'cancelled') {
    return '您已取消本次售后，订单不会产生变更。如需继续处理，可以重新发起售后。'
  }
  return '本次售后申请已完成，您可以返回售后服务列表查看其他记录。'
})

async function loadTicket(silent = false): Promise<void> {
  if (!Number.isFinite(ticketId.value)) {
    loadError.value = '售后单不存在'
    loading.value = false
    return
  }
  if (!silent) loading.value = true
  try {
    ticket.value = await buyerApi.getTicket(ticketId.value)
    loadError.value = ''
  } catch (error) {
    loadError.value = getErrorMessage(error)
    if (!silent) showError(error)
  } finally {
    loading.value = false
    setupPolling()
  }
}

function setupPolling(): void {
  if (timer) {
    window.clearInterval(timer)
    timer = null
  }
  if (!ticket.value) return
  if (
    ['ai_processing', 'waiting_merchant', 'waiting_human', 'executing'].includes(ticket.value.status)
  ) {
    timer = window.setInterval(() => void loadTicket(true), 1800)
  }
}

async function confirmSatisfied(): Promise<void> {
  if (!ticket.value || submittingFeedback.value) return
  const message = hasExecutionPlan.value
    ? `确认执行后将：${executionPlanText.value}。系统目前还未执行任何订单变更。`
    : '确认问题已经解决后，本次售后申请将结束。'
  try {
    await ElMessageBox.confirm(
      message,
      hasExecutionPlan.value ? '执行售后方案' : '确认问题已解决',
      {
        confirmButtonText: hasExecutionPlan.value ? '执行方案' : '已解决',
        cancelButtonText: '再想想',
        type: 'success',
        customClass: 'buyer-message-box',
      },
    )
  } catch {
    return
  }

  submittingFeedback.value = true
  try {
    const result = await buyerApi.feedback(ticket.value.id, { satisfied: true })
    ticket.value = result.ticket
    ElMessage.success(
      hasExecutionPlan.value ? '已确认方案，系统正在执行' : '已确认解决，本次售后已完成',
    )
    setupPolling()
  } catch (error) {
    showError(error)
  } finally {
    submittingFeedback.value = false
  }
}

async function submitClarification(messageOverride?: string): Promise<void> {
  if (!ticket.value || submittingClarify.value) return
  const message = (messageOverride ?? clarifyMessage.value).trim()
  if (!message) {
    ElMessage.warning('请先补充信息')
    return
  }
  submittingClarify.value = true
  try {
    ticket.value = await buyerApi.clarifyTicket(ticket.value.id, message)
    clarifyMessage.value = ''
    ElMessage.success('已提交补充信息，AI 正在重新处理')
    setupPolling()
  } catch (error) {
    showError(error)
  } finally {
    submittingClarify.value = false
  }
}

function chooseSpecOption(spec: string): void {
  void submitClarification(`想换成${spec}`)
}

async function requestHuman(): Promise<void> {
  if (!ticket.value || submittingFeedback.value) return
  let reason = ''
  try {
    const result = await ElMessageBox.prompt(
      '可以简单说明 AI 处理结果为什么没有解决您的问题，平台客服会继续跟进。',
      '转人工处理',
      {
        confirmButtonText: '转人工',
        cancelButtonText: '取消',
        inputPlaceholder: '选填，例如：物流一直没有更新',
        inputType: 'textarea',
        inputValidator: () => true,
        customClass: 'buyer-message-box',
      },
    )
    reason = result.value || ''
  } catch {
    return
  }

  submittingFeedback.value = true
  try {
    const result = await buyerApi.feedback(ticket.value.id, {
      satisfied: false,
      reason: reason || '用户对 AI 处理结果不满意',
    })
    ticket.value = result.ticket
    ElMessage.success('已为您转接人工客服')
    if (result.conversation_id) {
      await router.push({
        path: '/consumer/chat',
        query: { conversation: String(result.conversation_id) },
      })
    } else {
      setupPolling()
    }
  } catch (error) {
    showError(error)
  } finally {
    submittingFeedback.value = false
  }
}

async function submitReturnShipment(): Promise<void> {
  if (!ticket.value || submittingReturn.value) return
  if (!returnCarrier.value.trim() || !returnTracking.value.trim()) {
    ElMessage.warning('请填写物流公司和退回单号')
    return
  }
  submittingReturn.value = true
  try {
    ticket.value = await buyerApi.submitReturnShipment(ticket.value.id, {
      carrier: returnCarrier.value.trim(),
      tracking_no: returnTracking.value.trim(),
    })
    ElMessage.success('退回物流已提交，等待平台确认收货')
    setupPolling()
  } catch (error) {
    showError(error)
  } finally {
    submittingReturn.value = false
  }
}

async function cancelCurrentTicket(): Promise<void> {
  if (!ticket.value || cancellingTicket.value) return
  try {
    await ElMessageBox.confirm(
      '取消后本次售后将结束，订单不会做任何变更。如需继续处理，需要重新发起售后。',
      '取消本次售后',
      {
        confirmButtonText: '确认取消',
        cancelButtonText: '再想想',
        type: 'warning',
        customClass: 'buyer-message-box',
      },
    )
  } catch {
    return
  }

  cancellingTicket.value = true
  try {
    ticket.value = await buyerApi.cancelTicket(ticket.value.id)
    ElMessage.success('本次售后已取消')
    setupPolling()
  } catch (error) {
    showError(error)
  } finally {
    cancellingTicket.value = false
  }
}

function enterConversation(): void {
  if (!ticket.value?.conversation_id) return
  router.push({
    path: '/consumer/chat',
    query: { conversation: String(ticket.value.conversation_id) },
  })
}

onMounted(() => void loadTicket())

onBeforeUnmount(() => {
  if (timer) window.clearInterval(timer)
})
</script>

<template>
  <div class="ticket-detail-page">
    <button class="back-link" type="button" @click="router.push('/consumer/after-sales')">
      <el-icon><ArrowLeft /></el-icon>
      返回售后服务
    </button>

    <div v-loading="loading" class="detail-layout">
      <template v-if="ticket">
        <main class="detail-main">
          <section class="ticket-hero" :class="`status-${ticket.status}`">
            <div class="ticket-hero__top">
              <div>
                <p class="eyebrow">AFTER-SALE DETAIL</p>
                <div class="ticket-hero__title">
                  <h1>{{ ticket.subject }}</h1>
                  <StatusTag kind="ticket" :value="ticket.status" dot />
                </div>
                <p class="ticket-hero__meta">
                  售后单号 {{ ticket.ticket_no }}
                  <span>·</span>
                  提交于 {{ formatDateTime(ticket.created_at) }}
                </p>
              </div>
              <span class="ticket-hero__icon">
                <el-icon><MagicStick /></el-icon>
              </span>
            </div>

            <div class="status-copy">
              <span class="status-copy__dot" />
              <div>
                <strong>{{ statusTitle }}</strong>
                <p>{{ statusDescription }}</p>
              </div>
            </div>

            <div v-if="canCancelTicket" class="cancel-ticket-row">
              <el-button
                size="small"
                :loading="cancellingTicket"
                @click="cancelCurrentTicket"
              >
                取消本次售后
              </el-button>
            </div>

            <div class="progress-track">
              <div
                v-for="(step, index) in progressSteps"
                :key="step.key"
                class="progress-step"
                :class="{ 'is-done': step.done, 'is-active': step.active }"
              >
                <div class="progress-step__line" v-if="index > 0" />
                <span class="progress-step__dot">
                  <el-icon v-if="step.done"><Check /></el-icon>
                  <template v-else>{{ index + 1 }}</template>
                </span>
                <span>{{ step.label }}</span>
              </div>
            </div>
          </section>

          <section v-if="isAiProcessing" class="processing-card surface-card">
            <div class="ai-loader"><span /><span /><span /></div>
            <div>
              <strong>AI 正在处理</strong>
              <p>正在执行分类 → 订单事实 → 规则判定 → 生成方案，请稍候…</p>
            </div>
          </section>

          <section v-if="ticket.ai_reply" class="ai-result-card surface-card">
            <div class="section-heading">
              <div>
                <span class="section-icon"><el-icon><MagicStick /></el-icon></span>
                <div>
                  <p class="eyebrow">AI RESULT</p>
                  <h2>AI 处理建议</h2>
                </div>
              </div>
              <span v-if="ticket.problem_type || ticket.category" class="category-chip">
                {{ ticket.problem_type ? problemTypeLabel(ticket.problem_type) : ticketTypeLabel(ticket.category) }}
              </span>
            </div>

            <div class="ai-answer">{{ ticket.ai_reply }}</div>

            <div v-if="ticket.ai_result_json?.steps?.length" class="suggestion-steps">
              <span>建议步骤</span>
              <ol>
                <li v-for="step in ticket.ai_result_json.steps" :key="step">
                  {{ step }}
                </li>
              </ol>
            </div>

            <div v-if="canFeedback && aiReviewRequired" class="confidence-warning">
              <el-icon><Warning /></el-icon>
              <span>AI 对问题分类的把握较低，请确认下方方案是否符合您的诉求。</span>
            </div>

            <div v-if="canFeedback && hasExecutionPlan" class="execution-choice-hint">
              <strong>确认执行后将：{{ executionPlanText }}</strong>
              <span>点击“执行方案”后系统才会执行订单变更；暂不执行可以转人工处理。</span>
            </div>

            <div v-if="canFeedback" class="feedback-actions">
              <div>
                <strong>
                  {{ hasExecutionPlan ? '是否执行 AI 给出的处理方案？' : 'AI 的建议是否解决了您的问题？' }}
                </strong>
                <small>
                  {{ hasExecutionPlan ? '只有确认执行，系统才会进行退款、退货或换货等操作' : '选择将影响后续处理方式' }}
                </small>
              </div>
              <div>
                <el-button
                  :loading="submittingFeedback"
                  :icon="Warning"
                  @click="requestHuman"
                >
                  {{ hasExecutionPlan ? '暂不执行，转人工' : '不满意，转人工' }}
                </el-button>
                <el-button
                  type="primary"
                  :loading="submittingFeedback"
                  :icon="Check"
                  @click="confirmSatisfied"
                >
                  {{ hasExecutionPlan ? '执行方案' : '问题已解决' }}
                </el-button>
              </div>
            </div>
          </section>

          <section
            v-if="ticket.execution && !(ticket.execution.execution_type === 'order_modify' && merchantConfirmation)"
            class="surface-card execution-card"
          >
            <div class="section-heading">
              <div>
                <span class="section-icon"><el-icon><Box /></el-icon></span>
                <div>
                  <p class="eyebrow">AFTER-SALE EXECUTION</p>
                  <h2>售后执行</h2>
                </div>
              </div>
            </div>
            <p class="execution-status" :class="`is-${ticket.execution.status}`">
              当前状态：{{ executionStatusLabels[ticket.execution.status] || ticket.execution.status }}
            </p>
            <p v-if="ticket.execution.return_deadline" class="execution-hint">
              请在 {{ formatDateTime(ticket.execution.return_deadline) }} 前寄回商品。
            </p>
            <p v-if="ticket.execution.return_tracking_no" class="execution-hint">
              退回物流：{{ ticket.execution.return_carrier }} {{ ticket.execution.return_tracking_no }}
            </p>
            <p v-if="ticket.execution.failed_reason" class="execution-error">
              {{ ticket.execution.failed_reason }}
            </p>

            <div v-if="ticket.execution.status === 'awaiting_return'" class="return-form">
              <el-input v-model="returnCarrier" placeholder="物流公司，如顺丰" />
              <el-input v-model="returnTracking" placeholder="退回物流单号" />
              <el-button type="primary" :loading="submittingReturn" @click="submitReturnShipment">
                提交退回物流
              </el-button>
            </div>
            <p v-else-if="ticket.execution.status === 'return_in_transit'" class="execution-hint">
              已提交退回物流，等待平台确认收货。
            </p>
            <p v-else-if="ticket.execution.status === 'completed'" class="execution-hint">
              执行已完成，订单结果已更新。
            </p>
          </section>

          <section v-if="merchantConfirmation" class="surface-card merchant-confirmation-card">
            <div class="section-heading">
              <div>
                <span class="section-icon"><el-icon><Box /></el-icon></span>
                <div>
                  <p class="eyebrow">MERCHANT CONFIRMATION</p>
                  <h2>商家确认</h2>
                </div>
              </div>
              <span
                class="merchant-status-chip"
                :class="`is-${merchantConfirmation.status}`"
              >
                {{ merchantConfirmationStatusLabels[merchantConfirmation.status] || merchantConfirmation.status }}
              </span>
            </div>
            <dl class="issue-detail">
              <template v-if="merchantConfirmation.change_type === 'address'">
                <div class="is-full">
                  <dt>当前收货信息</dt>
                  <dd>{{ merchantConfirmation.current_address || '—' }}</dd>
                </div>
                <div class="is-full">
                  <dt>{{ merchantConfirmation.accepted_address ? '确认新地址' : '申请新地址' }}</dt>
                  <dd>
                    {{
                      merchantConfirmation.accepted_address ||
                      merchantConfirmation.requested_address ||
                      ticket.ai_result_json?.classification?.target_address ||
                      '未填写'
                    }}
                  </dd>
                </div>
              </template>
              <template v-else>
                <div>
                  <dt>当前规格</dt>
                  <dd>{{ merchantConfirmation.current_spec || '默认规格' }}</dd>
                </div>
                <div>
                  <dt>{{ merchantConfirmation.accepted_spec ? '确认规格' : '申请规格' }}</dt>
                  <dd>
                    {{
                      merchantConfirmation.accepted_spec ||
                      merchantConfirmation.requested_spec ||
                      ticket.target_spec ||
                      '未填写'
                    }}
                  </dd>
                </div>
              </template>
              <div v-if="merchantConfirmation.buyer_note">
                <dt>买家备注</dt>
                <dd>{{ merchantConfirmation.buyer_note }}</dd>
              </div>
              <div v-if="merchantConfirmation.merchant_note">
                <dt>商家备注</dt>
                <dd>{{ merchantConfirmation.merchant_note }}</dd>
              </div>
              <div v-if="merchantConfirmation.responded_at">
                <dt>商家响应</dt>
                <dd>{{ formatDateTime(merchantConfirmation.responded_at) }}</dd>
              </div>
            </dl>
            <p v-if="merchantConfirmation.status === 'pending'" class="execution-hint">
              商家确认时限：{{ merchantConfirmation.expires_at ? formatDateTime(merchantConfirmation.expires_at) : '—' }}。
              <template v-if="merchantConfirmation.change_type === 'address'">
                确认后系统会自动更新订单收货地址，无需您再操作。
              </template>
              <template v-else>
                确认后系统会自动修改订单商品规格，无需您再操作。
              </template>
            </p>
            <p v-else-if="merchantConfirmation.status === 'accepted'" class="execution-hint">
              <template v-if="merchantConfirmation.change_type === 'address'">
                商家已确认，订单将按新收货地址发货。
              </template>
              <template v-else>
                商家已确认，订单将按新规格继续发货。
              </template>
            </p>
            <p v-else-if="merchantConfirmation.status === 'expired'" class="execution-hint">
              商家未在时限内确认，已转平台人工客服继续处理。
            </p>
          </section>

          <section v-if="canClarify" class="surface-card clarify-card">
            <div class="section-heading">
              <div>
                <span class="section-icon"><el-icon><Warning /></el-icon></span>
                <div>
                  <p class="eyebrow">NEED MORE INFO</p>
                  <h2>需要补充信息</h2>
                </div>
              </div>
            </div>
            <p class="clarify-hint">
              AI 还需要一些信息才能继续处理，请补充商品问题、发生时间或期望的处理方式。
            </p>
            <div v-if="clarifySpecOptions.length" class="clarify-options">
              <span>可直接选择目标规格：</span>
              <button
                v-for="spec in clarifySpecOptions"
                :key="spec"
                type="button"
                class="clarify-option"
                :disabled="submittingClarify"
                @click="chooseSpecOption(spec)"
              >
                {{ spec }}
              </button>
            </div>
            <el-input
              v-model="clarifyMessage"
              type="textarea"
              :rows="3"
              maxlength="1000"
              show-word-limit
              placeholder="例如：商品屏幕碎了，开不了机，希望换货"
            />
            <div class="clarify-actions">
              <el-button
                type="primary"
                :loading="submittingClarify"
                :disabled="!clarifyMessage.trim()"
                @click="submitClarification"
              >
                提交补充信息
              </el-button>
            </div>
          </section>

          <section
            v-if="hasConversation && ['waiting_human', 'human_processing'].includes(ticket.status)"
            class="conversation-callout surface-card"
          >
            <span class="conversation-callout__icon"><el-icon><Headset /></el-icon></span>
            <div>
              <strong>
                {{ ticket.status === 'waiting_human' ? '正在等待平台客服接入' : '平台人工客服处理中' }}
              </strong>
              <p>
                {{ ticket.status === 'waiting_human'
                  ? '客服接入后会与您进行实时沟通，您也可以先留言。'
                  : '人工客服已进入会话，您可以继续补充问题和上传处理信息。' }}
              </p>
            </div>
            <el-button type="primary" :icon="ChatDotRound" @click="enterConversation">
              进入人工会话
            </el-button>
          </section>

          <section class="description-card surface-card">
            <div class="section-heading is-compact">
              <div>
                <span class="section-icon"><el-icon><Box /></el-icon></span>
                <div>
                  <p class="eyebrow">ISSUE</p>
                  <h2>问题信息</h2>
                </div>
              </div>
            </div>
            <dl class="issue-detail">
              <div class="is-full">
                <dt>问题描述</dt>
                <dd>{{ ticket.description }}</dd>
              </div>
              <div v-if="ticket.expected_resolution">
                <dt>期望处理方式</dt>
                <dd>{{ ticket.expected_resolution }}</dd>
              </div>
              <div v-if="ticket.target_spec">
                <dt>期望更换规格</dt>
                <dd>{{ ticket.target_spec }}</dd>
              </div>
              <div>
                <dt>AI 分类</dt>
                <dd>{{ problemTypeLabel(ticket.problem_type) }}<span v-if="ticket.ticket_type"> · {{ ticketTypeLabel(ticket.ticket_type) }}</span></dd>
              </div>
              <div v-if="ticket.feedback_reason">
                <dt>转人工原因</dt>
                <dd>{{ ticket.feedback_reason }}</dd>
              </div>
              <div v-if="ticket.escalation_reason && ticket.escalation_reason !== ticket.feedback_reason" class="is-full">
                <dt>处理说明</dt>
                <dd>{{ ticket.escalation_reason }}</dd>
              </div>
            </dl>
          </section>

          <section v-if="isClosed" class="closed-card">
            <el-icon><Check /></el-icon>
            <div>
              <strong>本次售后已结束</strong>
              <p>提交于 {{ formatDateTime(ticket.created_at) }} · 最近更新 {{ fromNow(ticket.updated_at) }}</p>
            </div>
          </section>
        </main>

        <aside class="detail-side">
          <section class="side-card order-side-card">
            <div class="side-card__head">
              <h3>关联订单</h3>
              <el-icon><Box /></el-icon>
            </div>
            <p class="order-no">{{ ticket.order?.order_no }}</p>
            <template v-if="ticket.selected_order_items?.length">
              <div
                v-for="item in ticket.selected_order_items"
                :key="item.id"
                class="order-product-block"
              >
                <span class="order-product-icon"><el-icon><Box /></el-icon></span>
                <div>
                  <strong>{{ item.product_name }}</strong>
                  <span>
                    {{ item.sku_spec || '默认规格' }} · ×{{ item.quantity }} ·
                    {{ formatAmount(item.pay_amount) }}
                  </span>
                  <span v-if="item.refund_quantity >= item.quantity" class="selected-item-refunded">
                    已退款
                  </span>
                </div>
              </div>
            </template>
            <div v-else class="order-product-block">
              <span class="order-product-icon"><el-icon><Box /></el-icon></span>
              <div>
                <strong>{{ ticket.order?.product_name || '订单商品' }}</strong>
                <span>{{ ticket.order?.product_spec || '默认规格' }}</span>
              </div>
            </div>
            <div class="order-side-meta">
              <span>订单状态</span>
              <StatusTag v-if="ticket.order" kind="order" :value="ticket.order.order_status" />
            </div>
            <div class="order-side-meta">
              <span>订单金额</span>
              <strong>{{ formatAmount(ticket.order?.amount || 0) }}</strong>
            </div>
            <div class="side-note">
              <el-icon><Clock /></el-icon>
              <span>提交后由 AI 先处理，遇到无法自动解决的问题再转人工。</span>
            </div>
          </section>

          <section class="side-card timeline-side">
            <h3>处理记录</h3>
            <div class="mini-timeline">
              <div>
                <span class="done" />
                <div>
                  <strong>提交售后申请</strong>
                  <p>{{ formatDateTime(ticket.created_at) }}</p>
                </div>
              </div>
              <div v-if="ticket.ai_reply">
                <span class="done" />
                <div>
                  <strong>AI 生成处理建议</strong>
                  <p>{{ problemTypeLabel(ticket.problem_type) }}</p>
                </div>
              </div>
              <div v-if="merchantConfirmation">
                <span :class="{ done: merchantConfirmation.status !== 'pending' }" />
                <div>
                  <strong>商家确认</strong>
                  <p>
                    {{ merchantConfirmationStatusLabels[merchantConfirmation.status] || merchantConfirmation.status }}
                  </p>
                </div>
              </div>
              <div v-if="hasConversation">
                <span :class="{ done: ticket.status !== 'waiting_human' }" />
                <div>
                  <strong>转接人工客服</strong>
                  <p>{{ ticket.status === 'waiting_human' ? '等待接入' : '已接入会话' }}</p>
                </div>
              </div>
              <div v-if="isClosed">
                <span class="done" />
                <div>
                  <strong>售后完成</strong>
                  <p>{{ formatDateTime(ticket.resolved_at || ticket.updated_at) }}</p>
                </div>
              </div>
            </div>
          </section>
        </aside>
      </template>

      <div v-else-if="!loading" class="load-error">
        <p>{{ loadError || '售后单不存在' }}</p>
        <el-button type="primary" @click="router.push('/consumer/after-sales')">
          返回售后服务
        </el-button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.ticket-detail-page {
  max-width: 1180px;
  margin: 0 auto;
}

.back-link {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  margin-bottom: 14px;
  padding: 4px 0;
  color: #9999a2;
  background: transparent;
  font-size: 12px;
  cursor: pointer;
}

.back-link:hover {
  color: #99664f;
}

.detail-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 300px;
  gap: 15px;
  align-items: start;
  min-height: 300px;
}

.detail-main {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}

.ticket-hero {
  position: relative;
  overflow: hidden;
  padding: 20px 21px 18px;
  border: 1px solid #e7d8ce;
  border-radius: 16px;
  background:
    radial-gradient(circle at 92% 0%, rgba(176, 125, 98, 0.16), transparent 30%),
    linear-gradient(135deg, #fbf9f6 0%, #faf6f2 100%);
  box-shadow: 0 10px 28px rgba(50, 33, 24, 0.045);
}

.ticket-hero::after {
  content: '';
  position: absolute;
  right: -70px;
  bottom: -100px;
  width: 230px;
  height: 230px;
  border-radius: 50%;
  background: rgba(255, 144, 75, 0.06);
}

.ticket-hero__top {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 20px;
}

.ticket-hero__title {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 9px;
  margin-top: 4px;
}

.ticket-hero__title h1 {
  color: #2d2c31;
  font-size: 22px;
  font-weight: 750;
  letter-spacing: -0.025em;
}

.ticket-hero__meta {
  margin-top: 7px;
  color: #a1a1aa;
  font-size: 12px;
}

.ticket-hero__meta span {
  padding: 0 4px;
  color: #d5d5da;
}

.ticket-hero__icon {
  display: grid;
  place-items: center;
  flex: 0 0 46px;
  width: 46px;
  height: 46px;
  border-radius: 14px;
  color: #a8755f;
  background: #f7f1ec;
  font-size: 23px;
}

.status-copy {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  margin-top: 18px;
  padding-top: 14px;
  border-top: 1px solid #efe3da;
}

.status-copy__dot {
  flex: 0 0 6px;
  width: 6px;
  height: 6px;
  margin-top: 6px;
  border-radius: 50%;
  background: #b07d62;
  box-shadow: 0 0 0 3px rgba(168, 117, 95, 0.12);
}

.status-copy strong {
  color: #48444a;
  font-size: 13px;
  font-weight: 650;
}

.status-copy p {
  max-width: 680px;
  margin-top: 4px;
  color: #9d908a;
  font-size: 12px;
  line-height: 1.7;
}

.progress-track {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: flex-start;
  margin-top: 20px;
}

.progress-step {
  position: relative;
  display: flex;
  align-items: center;
  flex: 1;
  flex-direction: column;
  gap: 6px;
  color: #bbb6b2;
  font-size: 11px;
}

.progress-step__dot {
  position: relative;
  z-index: 1;
  display: grid;
  place-items: center;
  width: 19px;
  height: 19px;
  border: 1px solid #e7ddd7;
  border-radius: 50%;
  background: #fbf9f6;
  font-size: 11px;
}

.progress-step__line {
  position: absolute;
  top: 9px;
  left: -50%;
  width: 100%;
  height: 1px;
  background: #ede2db;
}

.progress-step.is-done {
  color: #99664f;
}

.progress-step.is-done .progress-step__dot {
  border-color: #d8bfae;
  color: #a8755f;
  background: #f7f1ec;
}

.progress-step.is-active {
  color: #99664f;
  font-weight: 600;
}

.progress-step.is-active .progress-step__dot {
  border-color: #a8755f;
  color: #fff;
  background: #a8755f;
  box-shadow: 0 0 0 4px rgba(168, 117, 95, 0.12);
}

.face-surface {
  background: #fff;
}

.processing-card {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 16px 18px;
  border-radius: 13px;
}

.ai-loader {
  display: flex;
  align-items: center;
  gap: 4px;
  flex: 0 0 36px;
  width: 36px;
  height: 36px;
  padding: 0 9px;
  border-radius: 10px;
  background: #f7f1ec;
}

.ai-loader span {
  width: 4px;
  height: 4px;
  border-radius: 50%;
  background: #a8755f;
  animation: ai-bounce 1.1s infinite ease-in-out;
}

.ai-loader span:nth-child(2) {
  animation-delay: 0.14s;
}

.ai-loader span:nth-child(3) {
  animation-delay: 0.28s;
}

.processing-card strong {
  color: #55555d;
  font-size: 13px;
}

.processing-card p {
  margin-top: 3px;
  color: #a3a3ab;
  font-size: 12px;
}

.ai-result-card,
.description-card {
  padding: 18px;
  border-radius: 14px;
}

.section-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
}

.section-heading > div:first-child {
  display: flex;
  align-items: center;
  gap: 9px;
}

.section-heading.is-compact {
  margin-bottom: 14px;
}

.section-icon {
  display: grid;
  place-items: center;
  width: 34px;
  height: 34px;
  border-radius: 9px;
  color: #a8755f;
  background: #f7f1ec;
  font-size: 16px;
}

.section-heading h2 {
  margin-top: 2px;
  color: #3f3f46;
  font-size: 14px;
  font-weight: 650;
}

.category-chip {
  padding: 4px 7px;
  border: 1px solid #e7d8ce;
  border-radius: 5px;
  color: #99664f;
  background: #faf6f2;
  font-size: 12px;
}

.ai-answer {
  margin-top: 14px;
  padding: 12px 13px;
  border-radius: 9px;
  color: #5b5754;
  background: #fbfaf9;
  font-size: 13px;
  line-height: 1.9;
  white-space: pre-wrap;
}

.suggestion-steps {
  margin-top: 12px;
}

.suggestion-steps > span {
  color: #9a9aa2;
  font-size: 12px;
}

.suggestion-steps ol {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 7px;
  padding: 0;
  list-style: none;
}

.suggestion-steps li {
  padding: 4px 8px;
  border-radius: 5px;
  color: #777078;
  background: #f7f4f1;
  font-size: 12px;
}

.clarify-hint {
  margin: 4px 0 12px;
  color: #6b7280;
  line-height: 1.7;
}

.clarify-card,
.execution-card {
  padding: 18px;
  border-radius: 14px;
}

.clarify-options {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 4px 0 12px;
  color: #8b8b93;
  font-size: 12px;
}

.clarify-option {
  padding: 6px 11px;
  border: 1px solid #ead9cf;
  border-radius: 999px;
  color: #99664f;
  background: #faf6f2;
  font-size: 12px;
  cursor: pointer;
  transition:
    border-color 0.2s ease,
    background 0.2s ease;
}

.clarify-option:hover:not(:disabled) {
  border-color: #d8bfae;
  background: #f7f1ec;
}

.clarify-option:disabled {
  cursor: not-allowed;
  opacity: 0.6;
}

.clarify-card :deep(.el-textarea) {
  margin-bottom: 14px;
}

.clarify-actions {
  display: flex;
  justify-content: flex-end;
}

.cancel-ticket-row {
  margin-top: 12px;
}

.execution-card .execution-status {
  margin: 4px 0 10px;
  color: #2f6fe4;
  font-weight: 600;
}

.execution-card .execution-status.is-completed {
  color: #2c7a58;
}

.execution-card .execution-status.is-failed {
  color: #b45454;
}

.execution-card .execution-status.is-cancelled {
  color: #8b968f;
}

.merchant-confirmation-card {
  padding: 18px;
  border-radius: 14px;
}

.merchant-confirmation-card .issue-detail {
  margin-top: 14px;
}

.merchant-confirmation-card .execution-hint {
  margin: 12px 0 0;
}

.merchant-status-chip {
  flex: 0 0 auto;
  padding: 4px 9px;
  border-radius: 999px;
  color: #7c8d80;
  background: #f5f8f6;
  font-size: 12px;
}

.merchant-status-chip.is-pending {
  color: #987123;
  background: #fffaf0;
}

.merchant-status-chip.is-accepted {
  color: #2c7a58;
  background: #eef8f2;
}

.merchant-status-chip.is-rejected {
  color: #b45454;
  background: #fdf1f1;
}

.merchant-status-chip.is-cancelled,
.merchant-status-chip.is-expired {
  color: #8b968f;
  background: #f5f8f6;
}

.execution-hint {
  margin: 6px 0;
  color: #6b7280;
}

.execution-error {
  margin: 8px 0;
  color: #b23b3b;
}

.return-form {
  display: grid;
  grid-template-columns: 1fr 1fr auto;
  gap: 10px;
  margin-top: 14px;
}

@media (max-width: 720px) {
  .return-form {
    grid-template-columns: 1fr;
  }
}

.execution-choice-hint {
  display: flex;
  flex-direction: column;
  gap: 3px;
  margin-top: 14px;
  padding: 10px 12px;
  border: 1px solid #cfe0ff;
  border-radius: 9px;
  color: #24466f;
  background: #f3f8ff;
  font-size: 13px;
  line-height: 1.6;
}

.execution-choice-hint span {
  color: #64717d;
}

.confidence-warning {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  margin-top: 14px;
  padding: 10px 12px;
  border: 1px solid #f0d7a8;
  border-radius: 9px;
  color: #8a5a16;
  background: #fff9ed;
  font-size: 13px;
  line-height: 1.6;
}

.feedback-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
  margin-top: 17px;
  padding-top: 14px;
  border-top: 1px solid #f2f1f1;
}

.feedback-actions > div:first-child {
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.feedback-actions strong {
  color: #5e5d63;
  font-size: 12px;
  font-weight: 600;
}

.feedback-actions small {
  color: #aaaab2;
  font-size: 11px;
}

.feedback-actions > div:last-child {
  display: flex;
  gap: 8px;
}

.feedback-actions :deep(.el-button) {
  height: 36px;
  padding: 0 16px;
  border-radius: 8px;
  font-size: 13px;
}

.conversation-callout {
  display: flex;
  align-items: center;
  gap: 11px;
  padding: 14px 16px;
  border-radius: 13px;
}

.conversation-callout__icon {
  display: grid;
  place-items: center;
  flex: 0 0 38px;
  width: 38px;
  height: 38px;
  border-radius: 10px;
  color: #5b7189;
  background: #f1f5f9;
  font-size: 17px;
}

.conversation-callout > div {
  flex: 1;
  min-width: 0;
}

.conversation-callout strong {
  color: #4a5558;
  font-size: 13px;
}

.conversation-callout p {
  margin-top: 3px;
  color: #929b9d;
  font-size: 12px;
}

.conversation-callout :deep(.el-button) {
  flex: 0 0 auto;
  height: 34px;
  padding: 0 14px;
  border-radius: 8px;
  font-size: 13px;
}

.issue-detail {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px 18px;
  margin: 0;
}

.issue-detail div {
  min-width: 0;
}

.issue-detail .is-full {
  grid-column: 1 / -1;
}

.issue-detail dt {
  color: #a4a4ac;
  font-size: 12px;
}

.issue-detail dd {
  margin: 4px 0 0;
  color: #5e5e66;
  font-size: 13px;
  line-height: 1.7;
  white-space: pre-wrap;
}

.closed-card {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 15px 17px;
  border: 1px solid #e8f5ee;
  border-radius: 13px;
  color: #0f8e63;
  background: #f5fcf8;
}

.closed-card > .el-icon {
  font-size: 18px;
}

.closed-card strong {
  font-size: 13px;
  font-weight: 650;
}

.closed-card p {
  margin-top: 3px;
  color: #83a997;
  font-size: 12px;
}

.detail-side {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.side-card {
  padding: 14px;
  border: 1px solid #ececf1;
  border-radius: 13px;
  background: #fff;
  box-shadow: 0 7px 22px rgba(28, 29, 35, 0.03);
}

.side-card__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.side-card h3 {
  color: #4d4d55;
  font-size: 12px;
  font-weight: 650;
}

.side-card__head :deep(.el-icon) {
  color: #b5b5bd;
  font-size: 14px;
}

.order-no {
  margin-top: 8px;
  color: #aaaab2;
  font-family: 'DIN Alternate', 'Bahnschrift', sans-serif;
  font-size: 12px;
}

.order-product-block {
  display: flex;
  align-items: center;
  gap: 9px;
  margin-top: 11px;
  padding: 10px;
  border-radius: 9px;
  background: #fafafb;
}

.order-product-icon {
  display: grid;
  place-items: center;
  width: 36px;
  height: 36px;
  border-radius: 9px;
  color: #a8755f;
  background: #f7f1ec;
  font-size: 17px;
}

.order-product-block > div {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.order-product-block strong {
  overflow: hidden;
  color: #54545c;
  font-size: 12px;
  font-weight: 550;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.order-product-block span {
  color: #a4a4ac;
  font-size: 12px;
}

.order-product-block .selected-item-refunded {
  color: #b07d62;
  font-size: 11px;
}

.order-side-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-top: 9px;
  padding-top: 9px;
  border-top: 1px dashed #f1f1f4;
  color: #a1a1a9;
  font-size: 12px;
}

.order-side-meta strong {
  color: #a85f52;
  font-family: 'DIN Alternate', 'Bahnschrift', sans-serif;
  font-size: 14px;
}

.side-note {
  display: flex;
  align-items: flex-start;
  gap: 5px;
  margin-top: 11px;
  padding: 8px;
  border-radius: 7px;
  color: #aaa39c;
  background: #faf7f4;
  font-size: 11px;
  line-height: 1.6;
}

.timeline-side h3 {
  margin-bottom: 12px;
}

.mini-timeline {
  display: flex;
  flex-direction: column;
  gap: 0;
}

.mini-timeline > div {
  position: relative;
  display: flex;
  gap: 9px;
  padding-bottom: 13px;
}

.mini-timeline > div::before {
  content: '';
  position: absolute;
  top: 10px;
  bottom: 0;
  left: 3px;
  width: 1px;
  background: #f0f0f3;
}

.mini-timeline > div:last-child {
  padding-bottom: 0;
}

.mini-timeline > div:last-child::before {
  display: none;
}

.mini-timeline > div > span {
  position: relative;
  z-index: 1;
  flex: 0 0 7px;
  width: 7px;
  height: 7px;
  margin-top: 2px;
  border: 1px solid #dddde3;
  border-radius: 50%;
  background: #fff;
}

.mini-timeline > div > span.done {
  border-color: #c09a84;
  background: #c09a84;
}

.mini-timeline > div > div {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.mini-timeline strong {
  color: #75757e;
  font-size: 12px;
  font-weight: 500;
}

.mini-timeline p {
  color: #adadb5;
  font-size: 11px;
}

.load-error {
  grid-column: 1 / -1;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  padding: 80px 20px;
  color: #9b9ba4;
  font-size: 13px;
}

@keyframes ai-bounce {
  0%,
  60%,
  100% {
    transform: translateY(0);
    opacity: 0.4;
  }
  30% {
    transform: translateY(-3px);
    opacity: 1;
  }
}

@media (max-width: 960px) {
  .detail-layout {
    grid-template-columns: minmax(0, 1fr) 270px;
  }
}

@media (max-width: 800px) {
  .detail-layout {
    grid-template-columns: 1fr;
  }

  .detail-side {
    order: -1;
  }

  .ticket-hero__title h1 {
    font-size: 19px;
  }

  .feedback-actions {
    flex-direction: column;
    align-items: flex-start;
  }

  .feedback-actions > div:last-child {
    width: 100%;
  }

  .feedback-actions :deep(.el-button) {
    flex: 1;
  }

  .conversation-callout {
    flex-wrap: wrap;
  }

  .issue-detail {
    grid-template-columns: 1fr;
  }

  .progress-step {
    font-size: 11px;
  }
}
</style>
