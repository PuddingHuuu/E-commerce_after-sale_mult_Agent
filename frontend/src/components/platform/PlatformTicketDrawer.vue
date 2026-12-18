<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  ArrowRight,
  Box,
  ChatDotRound,
  Close,
  Cpu,
  Tickets,
} from '@element-plus/icons-vue'
import type { AgentRun, Ticket } from '@/types/api'
import { platformApi } from '@/api/platform'
import { showError } from '@/api/http'
import {
  formatAmount,
  formatDateTime,
  fromNow,
  maskPhone,
} from '@/utils/format'
import {
  agentNameLabels,
  agentStatusLabels,
  executionStatusLabels,
  problemTypeLabel,
  resolutionLabel,
  ticketTypeLabel,
} from '@/utils/labels'
import StatusTag from '@/components/common/StatusTag.vue'

const props = defineProps<{
  modelValue: boolean
  ticketId: number | null
}>()

const emit = defineEmits<{
  'update:modelValue': [value: boolean]
  updated: []
}>()

const router = useRouter()
const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})

const ticket = ref<Ticket | null>(null)
const loading = ref(false)
const updating = ref(false)
const expandedRuns = ref<number[]>([])
const resolveForm = ref<{
  resolution: string
  refund_amount: number | null
  return_tracking_no: string
  note: string
}>({ resolution: '', refund_amount: null, return_tracking_no: '', note: '' })
const STEP_KIND_LABELS: Record<string, string> = { auto: '自动', manual: '人工', external: '外部' }
const STEP_KIND_TYPES: Record<string, 'success' | 'warning' | 'info'> = {
  auto: 'success',
  manual: 'warning',
  external: 'info',
}
const decisionReason = computed(() => {
  const data = ticket.value?.ai_result_json
  return data?.decision?.reason || data?.decision?.policy_ref || ''
})
const workflowNote = ref('')
function stepKind(index: number): string {
  return ticket.value?.workflow_step_kinds?.[index] ?? 'manual'
}
function stepKindLabel(index: number): string {
  return STEP_KIND_LABELS[stepKind(index)] ?? '人工'
}
function stepKindType(index: number): 'success' | 'warning' | 'info' {
  return STEP_KIND_TYPES[stepKind(index)] ?? 'warning'
}
const isHumanStage = computed(() => {
  const current = ticket.value
  if (!current) return false
  return ['human_processing', 'waiting_human'].includes(current.status)
})
const canAdvance = computed(() => {
  const current = ticket.value
  if (!current || !isHumanStage.value) return false
  if (['resolved', 'closed'].includes(current.status)) return false
  return (current.workflow_step || 0) < (current.workflow_steps?.length || 0)
})

async function confirmReturn(received: boolean): Promise<void> {
  if (!ticket.value || updating.value) return
  updating.value = true
  try {
    ticket.value = await platformApi.confirmReturn(ticket.value.id, {
      received,
      note: received ? '验收通过' : '验收不通过',
    })
    ElMessage.success(received ? '已确认收货，正在执行退款' : '已标记验收不通过')
    emit('updated')
  } catch (error) {
    showError(error)
  } finally {
    updating.value = false
  }
}

async function advanceWorkflow(): Promise<void> {
  if (!ticket.value || updating.value) return
  updating.value = true
  try {
    ticket.value = await platformApi.advanceTicket(ticket.value.id, workflowNote.value || null)
    workflowNote.value = ''
    ElMessage.success('已推进到下一步')
    emit('updated')
  } catch (error) {
    showError(error)
  } finally {
    updating.value = false
  }
}

async function loadTicket(): Promise<void> {
  if (!props.ticketId) return
  // 切换工单时清空表单，避免上一张工单填写的内容残留到下一张
  resolveForm.value = { resolution: '', refund_amount: null, return_tracking_no: '', note: '' }
  workflowNote.value = ''
  loading.value = true
  try {
    ticket.value = await platformApi.getTicket(props.ticketId)
  } catch (error) {
    showError(error)
  } finally {
    loading.value = false
  }
}

watch(
  () => [props.modelValue, props.ticketId] as const,
  ([open]) => {
    if (open) void loadTicket()
  },
  { immediate: true },
)

async function updateStatus(status: string): Promise<void> {
  if (!ticket.value || updating.value) return
  updating.value = true
  try {
    ticket.value = await platformApi.updateTicket(ticket.value.id, status)
    ElMessage.success(status === 'resolved' ? '工单已标记为已解决' : '工单已关闭')
    emit('updated')
  } catch (error) {
    showError(error)
  } finally {
    updating.value = false
  }
}

async function submitResolve(): Promise<void> {
  if (!ticket.value || updating.value) return
  if (!resolveForm.value.resolution) {
    ElMessage.warning('请先选择处理结果')
    return
  }
  updating.value = true
  try {
    ticket.value = await platformApi.resolveTicket(ticket.value.id, {
      resolution: resolveForm.value.resolution,
      refund_amount:
        resolveForm.value.resolution === 'refunded' ? resolveForm.value.refund_amount : null,
      return_tracking_no: resolveForm.value.return_tracking_no || null,
      note: resolveForm.value.note || null,
    })
    ElMessage.success('处理结果已提交，工单已结案')
    emit('updated')
  } catch (error) {
    showError(error)
  } finally {
    updating.value = false
  }
}

function goConversation(): void {
  if (!ticket.value?.conversation_id) return
  visible.value = false
  router.push({
    path: '/platform/conversations',
    query: { conversation: String(ticket.value.conversation_id) },
  })
}

function toggleRun(runId: number): void {
  if (expandedRuns.value.includes(runId)) {
    expandedRuns.value = expandedRuns.value.filter((id) => id !== runId)
  } else {
    expandedRuns.value = [...expandedRuns.value, runId]
  }
}

function runSummary(runId: number): string {
  const run = ticket.value?.agent_runs.find((item) => item.id === runId)
  if (!run?.output_json) return '暂无结构化输出'
  return JSON.stringify(run.output_json, null, 2)
}

const tokenUsage = computed(() => {
  const usage = ticket.value?.token_usage
  if (usage) return usage
  const runs = ticket.value?.agent_runs ?? []
  const prompt = runs.reduce((sum, run) => sum + (run.prompt_tokens ?? 0), 0)
  const completion = runs.reduce((sum, run) => sum + (run.completion_tokens ?? 0), 0)
  return {
    prompt_tokens: prompt,
    completion_tokens: completion,
    total_tokens: prompt + completion,
    llm_calls: 0,
  }
})

const runRounds = computed(() => {
  const rounds = new Map<number, AgentRun[]>()
  for (const run of ticket.value?.agent_runs ?? []) {
    const round = run.run_round || 1
    if (!rounds.has(round)) rounds.set(round, [])
    rounds.get(round)!.push(run)
  }
  return [...rounds.entries()]
    .sort(([a], [b]) => a - b)
    .map(([round, runs]) => ({
      round,
      runs: [...runs].sort((a, b) => a.sequence - b.sequence),
    }))
})

const llmCalls = computed(() => ticket.value?.ai_result_json?.llm_usage?.calls ?? [])
const totalDurationMs = computed(() =>
  (ticket.value?.agent_runs ?? []).reduce(
    (sum, run) => sum + (run.duration_ms ?? 0),
    0,
  ),
)

function formatTokens(value: number | null | undefined): string {
  return (value ?? 0).toLocaleString()
}

function formatDurationMs(ms: number | null | undefined): string {
  const value = ms ?? 0
  if (value >= 1000) return `${(value / 1000).toFixed(2)}s`
  return `${value}ms`
}
</script>

<template>
  <el-drawer
    v-model="visible"
    class="as-drawer"
    size="660px"
    :with-header="false"
    append-to-body
  >
    <div v-if="ticket" v-loading="loading" class="ticket-drawer">
      <header class="drawer-head">
        <div class="drawer-head__left">
          <span class="drawer-head__icon"><el-icon><Tickets /></el-icon></span>
          <div>
            <p class="eyebrow">TICKET DETAIL</p>
            <div class="drawer-title-row">
              <h2>{{ problemTypeLabel(ticket.problem_type) }}工单</h2>
              <StatusTag kind="ticket" :value="ticket.status" dot />
            </div>
            <p class="ticket-no">{{ ticket.ticket_no }}</p>
          </div>
        </div>
        <button type="button" class="drawer-close" @click="visible = false">
          <el-icon><Close /></el-icon>
        </button>
      </header>

      <div class="drawer-scroll">
        <section class="detail-card classify-card">
          <h3>
            分类结果
            <el-tag
              v-if="ticket.ai_result_json?.review_required || ticket.ai_result_json?.classification?.review_required"
              type="warning"
              size="small"
              effect="plain"
            >
              低置信度
            </el-tag>
          </h3>
          <div class="classify-grid">
            <div class="classify-item">
              <span>问题类型</span>
              <strong>{{ problemTypeLabel(ticket.problem_type) }}</strong>
            </div>
            <div class="classify-item">
              <span>工单类型</span>
              <strong>{{ ticketTypeLabel(ticket.ticket_type) || '未生成' }}</strong>
            </div>
            <div class="classify-item">
              <span>置信度</span>
              <strong>{{ ticket.confidence != null ? Math.round(ticket.confidence * 100) + '%' : '—' }}</strong>
            </div>
          </div>
          <p v-if="decisionReason" class="classify-reason">判断依据：{{ decisionReason }}</p>
        </section>

        <section v-if="ticket.execution" class="detail-card execution-card">
          <h3>售后执行</h3>
          <div class="execution-row">
            <span>执行状态</span>
            <strong>{{ executionStatusLabels[ticket.execution.status] || ticket.execution.status }}</strong>
          </div>
          <div v-if="ticket.execution.return_tracking_no" class="execution-row">
            <span>退回物流</span>
            <strong>{{ ticket.execution.return_carrier }} {{ ticket.execution.return_tracking_no }}</strong>
          </div>
          <div v-if="ticket.execution.planned_refund_amount" class="execution-row">
            <span>计划退款</span>
            <strong>{{ formatAmount(ticket.execution.planned_refund_amount) }}</strong>
          </div>
          <div v-if="ticket.execution.failed_reason" class="execution-error">
            {{ ticket.execution.failed_reason }}
          </div>
          <div
            v-if="['return_in_transit', 'pending_receipt'].includes(ticket.execution.status)"
            class="execution-actions"
          >
            <el-button size="small" :loading="updating" @click="confirmReturn(false)">
              验收不通过
            </el-button>
            <el-button type="primary" size="small" :loading="updating" @click="confirmReturn(true)">
              确认收货
            </el-button>
          </div>
          <p v-else-if="ticket.execution.status === 'awaiting_return'" class="execution-hint">
            等待用户寄回商品并填写退回物流。
          </p>
        </section>

        <section class="summary-strip">
          <div>
            <span>消费者</span>
            <strong>{{ ticket.customer_name }}</strong>
          </div>
          <div>
            <span>联系电话</span>
            <strong>{{ maskPhone(ticket.customer_phone || '') || '—' }}</strong>
          </div>
          <div>
            <span>优先级</span>
            <StatusTag kind="priority" :value="ticket.priority" />
          </div>
          <div>
            <span>处理人</span>
            <strong>{{ ticket.assignee_name || '未接入' }}</strong>
          </div>
        </section>

        <section class="detail-card">
          <div class="card-title">
            <h3>问题信息</h3>
            <span>{{ formatDateTime(ticket.created_at) }}</span>
          </div>
          <h4>{{ ticket.subject }}</h4>
          <p class="description">{{ ticket.description }}</p>
          <!-- 该字段暂未参与决策，先隐藏，保留代码以便后续启用 -->
          <div v-if="false" class="expected">
            期望处理方式：{{ ticket.expected_resolution }}
          </div>
          <div class="meta-grid">
            <div>
              <span>AI 分类置信度</span>
              <strong>{{ ticket.confidence ? `${Math.round(ticket.confidence * 100)}%` : '—' }}</strong>
            </div>
            <div>
              <span>转人工原因</span>
              <strong>{{ ticket.escalation_reason || '—' }}</strong>
            </div>
            <div>
              <span>用户反馈</span>
              <strong>{{ ticket.feedback_result === 'satisfied' ? '已解决' : ticket.feedback_result === 'dissatisfied' ? '不满意' : '—' }}</strong>
            </div>
            <div>
              <span>最后更新</span>
              <strong>{{ fromNow(ticket.updated_at) }}</strong>
            </div>
          </div>
        </section>

        <section class="detail-card">
          <div class="card-title">
            <h3>关联订单</h3>
            <span v-if="ticket.order">{{ ticket.order.order_no }}</span>
          </div>
          <div v-if="ticket.order" class="linked-order">
            <span class="linked-order__thumb"><el-icon><Box /></el-icon></span>
            <div class="linked-order__copy">
              <strong>{{ ticket.order.product_name }}</strong>
              <span>{{ ticket.order.product_spec || '默认规格' }}</span>
            </div>
            <div class="linked-order__end">
              <strong>{{ formatAmount(ticket.order.amount || 0) }}</strong>
              <StatusTag kind="order" :value="ticket.order.order_status" />
            </div>
          </div>
        </section>

        <section v-if="ticket.ai_reply" class="detail-card ai-card">
          <div class="card-title">
            <h3>AI 处理结果</h3>
            <span>{{ ticket.ai_result_json?.model || 'AI' }}</span>
          </div>
          <div class="ai-reply">{{ ticket.ai_reply }}</div>
          <div v-if="ticket.ai_result_json?.steps?.length" class="ai-steps">
            <span v-for="(step, index) in ticket.ai_result_json.steps" :key="step">
              {{ index + 1 }} · {{ step }}
            </span>
          </div>
        </section>

        <section class="detail-card">
          <div class="card-title">
            <h3>Agent 处理链路</h3>
            <span>
              {{ ticket.agent_runs.length }} 个步骤 · Token {{ formatTokens(tokenUsage.total_tokens) }} ·
              耗时 {{ formatDurationMs(totalDurationMs) }}
            </span>
          </div>
          <p v-if="tokenUsage.total_tokens || tokenUsage.llm_calls" class="agent-token-summary">
            输入 {{ formatTokens(tokenUsage.prompt_tokens) }} / 输出
            {{ formatTokens(tokenUsage.completion_tokens) }} · {{ tokenUsage.llm_calls }} 次 LLM 调用
          </p>

          <div v-if="ticket.agent_runs.length" class="agent-trace">
            <div v-for="group in runRounds" :key="group.round" class="agent-round">
              <p v-if="runRounds.length > 1 || group.round > 1" class="agent-round__title">
                第 {{ group.round }} 轮处理
              </p>
              <div
                v-for="run in group.runs"
                :key="run.id"
                class="agent-run"
                :class="{ 'is-open': expandedRuns.includes(run.id) }"
              >
                <button type="button" class="agent-run__head" @click="toggleRun(run.id)">
                  <span class="agent-run__dot" :class="`is-${run.status}`" />
                  <span class="agent-run__name">
                    <el-icon><Cpu /></el-icon>
                    {{ agentNameLabels[run.agent_name] || run.agent_name }}
                  </span>
                  <span class="agent-run__status">
                    {{ agentStatusLabels[run.status] || run.status }}
                  </span>
                  <span class="agent-run__model">{{ run.model_name || '规则' }}</span>
                  <span
                    v-if="run.prompt_tokens || run.completion_tokens"
                    class="agent-run__tokens"
                  >
                    {{ formatTokens(run.prompt_tokens) }} / {{ formatTokens(run.completion_tokens) }} tok
                  </span>
                  <span v-if="run.duration_ms !== null" class="agent-run__duration">{{ run.duration_ms }}ms</span>
                  <el-icon class="agent-run__arrow"><ArrowRight /></el-icon>
                </button>
                <div v-if="expandedRuns.includes(run.id)" class="agent-run__body">
                  <p v-if="run.error_message" class="run-error">{{ run.error_message }}</p>
                  <pre>{{ runSummary(run.id) }}</pre>
                </div>
              </div>
            </div>
          </div>
          <p v-else class="empty-text">暂无 Agent 日志</p>

          <div v-if="llmCalls.length" class="llm-call-section">
            <h4>LLM 调用明细</h4>
            <el-table :data="llmCalls" size="small">
              <el-table-column label="#" width="44">
                <template #default="{ row, $index }">{{ row.attempt ?? $index + 1 }}</template>
              </el-table-column>
              <el-table-column label="Agent" width="98">
                <template #default="{ row }">
                  {{ agentNameLabels[row.agent] || row.agent }}
                </template>
              </el-table-column>
              <el-table-column label="状态" width="72">
                <template #default="{ row }">
                  <span :class="row.status === 'success' ? 'ok-text' : 'bad-text'">
                    {{ row.status === 'success' ? '成功' : '失败' }}
                  </span>
                </template>
              </el-table-column>
              <el-table-column label="输入" width="68">
                <template #default="{ row }">{{ formatTokens(row.prompt_tokens) }}</template>
              </el-table-column>
              <el-table-column label="输出" width="64">
                <template #default="{ row }">{{ formatTokens(row.completion_tokens) }}</template>
              </el-table-column>
              <el-table-column label="耗时" width="74">
                <template #default="{ row }">
                  {{ row.duration_ms != null ? `${row.duration_ms}ms` : '—' }}
                </template>
              </el-table-column>
              <el-table-column label="错误" min-width="120">
                <template #default="{ row }">
                  <span v-if="row.error" class="bad-text">{{ row.error }}</span>
                  <span v-else class="muted">—</span>
                </template>
              </el-table-column>
            </el-table>
          </div>
        </section>

        <section v-if="ticket.conversation_id" class="detail-card conversation-link">
          <span class="conversation-link__icon"><el-icon><ChatDotRound /></el-icon></span>
          <div>
            <h3>关联人工会话</h3>
            <p>当前工单已关联人工客服会话，可进入查看聊天记录。</p>
          </div>
          <el-button size="small" type="primary" @click="goConversation">进入会话</el-button>
        </section>
        <section v-if="!['resolved', 'closed'].includes(ticket.status)" class="detail-card resolve-card">
          <h3>人工处理结果</h3>
          <div class="resolve-form">
            <el-select v-model="resolveForm.resolution" size="small" placeholder="选择处理结果">
              <el-option label="已退款" value="refunded" />
              <el-option label="已换货" value="exchanged" />
              <el-option label="已维修" value="repaired" />
              <el-option label="已驳回" value="rejected" />
              <el-option label="订单已取消" value="cancelled" />
              <el-option label="已关闭" value="closed" />
            </el-select>
            <el-input-number
              v-if="resolveForm.resolution === 'refunded'"
              v-model="resolveForm.refund_amount"
              size="small"
              :min="0"
              :precision="2"
              :controls="false"
              placeholder="退款金额（留空默认全额）"
            />
            <el-input v-model="resolveForm.return_tracking_no" size="small" placeholder="退回物流单号（选填）" />
            <el-input v-model="resolveForm.note" size="small" type="textarea" :rows="2" placeholder="处理备注" />
          </div>
        </section>

        <section v-else-if="ticket.resolution" class="detail-card resolve-card">
          <h3>处理结果</h3>
          <p>处理方式：{{ resolutionLabel(ticket.resolution) }}</p>
          <p v-if="ticket.return_tracking_no">退回单号：{{ ticket.return_tracking_no }}</p>
          <p v-if="ticket.operator_note">处理备注：{{ ticket.operator_note }}</p>
        </section>

        <section v-if="isHumanStage && ticket.workflow_steps.length" class="detail-card workflow-card">
          <h3>处理流程</h3>
          <el-steps :active="ticket.workflow_step" direction="vertical" size="small">
            <el-step
              v-for="(step, index) in ticket.workflow_steps"
              :key="index"
              :status="index < ticket.workflow_step ? 'finish' : (index === ticket.workflow_step ? 'process' : 'wait')"
            >
              <template #title>
                <span>{{ step }}</span>
                <el-tag size="small" effect="plain" :type="stepKindType(index)" class="step-kind">
                  {{ stepKindLabel(index) }}
                </el-tag>
              </template>
            </el-step>
          </el-steps>
          <div v-if="canAdvance" class="workflow-advance">
            <el-input v-model="workflowNote" size="small" placeholder="本步备注（可选）" />
            <el-button type="primary" size="small" :loading="updating" @click="advanceWorkflow">
              完成本步
            </el-button>
          </div>
          <div v-if="ticket.workflow_history.length" class="workflow-history">
            <p v-for="(item, index) in ticket.workflow_history" :key="index">
              ✓ {{ item.step }} — {{ item.operator }} · {{ item.at }}
              <span v-if="item.note"> · {{ item.note }}</span>
            </p>
          </div>
        </section>
      </div>

      <footer class="drawer-foot">
        <span class="foot-note">工单内容仅平台客服可见</span>
        <div>
          <el-button
            v-if="!['resolved', 'closed'].includes(ticket.status)"
            :loading="updating"
            @click="updateStatus('closed')"
          >
            关闭工单
          </el-button>
          <el-button
            v-if="!['resolved', 'closed'].includes(ticket.status)"
            type="primary"
            :loading="updating"
            @click="submitResolve"
          >
            提交处理结果
          </el-button>
        </div>
      </footer>
    </div>

    <div v-else v-loading="loading" class="drawer-loading" />
  </el-drawer>
</template>

<style scoped>
.ticket-drawer {
  display: flex;
  flex-direction: column;
  height: 100%;
  background: #f2f6fc;
}

.drawer-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  flex: 0 0 auto;
  padding: 21px 23px 17px;
  border-bottom: 1px solid #ececf1;
  background: #fff;
}

.drawer-head__left {
  display: flex;
  align-items: flex-start;
  gap: 11px;
}

.drawer-head__icon {
  display: grid;
  place-items: center;
  width: 46px;
  height: 46px;
  border-radius: 12px;
  color: #2f6fe4;
  background: #eef4ff;
  font-size: 20px;
}

.drawer-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 3px;
}

.drawer-title-row h2 {
  color: #2e2e34;
  font-size: 19px;
  font-weight: 700;
}

.ticket-no {
  margin-top: 4px;
  color: #a6a6ae;
  font-family: 'DIN Alternate', 'Bahnschrift', sans-serif;
  font-size: 12px;
  letter-spacing: 0.03em;
}

.drawer-close {
  display: grid;
  place-items: center;
  width: 34px;
  height: 34px;
  border-radius: 8px;
  color: #96969f;
  background: #f6f6f8;
  font-size: 15px;
  cursor: pointer;
}

.drawer-scroll {
  flex: 1;
  min-height: 0;
  padding: 16px 19px 24px;
  overflow-y: auto;
}

.summary-strip {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 10px;
  padding: 14px;
  border: 1px solid #ececf1;
  border-radius: 12px;
  background: #fff;
}

.summary-strip div {
  display: flex;
  flex-direction: column;
  gap: 5px;
  min-width: 0;
}

.summary-strip span {
  color: #a4a4ac;
  font-size: 12px;
}

.summary-strip strong {
  overflow: hidden;
  color: #66666f;
  font-size: 13px;
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.execution-row {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 6px 0;
  border-bottom: 1px dashed #e7e3da;
  font-size: 13px;
}

.execution-row:last-of-type {
  border-bottom: 0;
}

.execution-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 12px;
}

.execution-error {
  margin-top: 8px;
  color: #b23b3b;
  font-size: 13px;
}

.execution-hint {
  margin: 8px 0 0;
  color: #6b7280;
  font-size: 13px;
}

.detail-card {
  margin-top: 12px;
  padding: 15px;
  border: 1px solid #ececf1;
  border-radius: 12px;
  background: #fff;
}

.card-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 11px;
}

.card-title h3 {
  color: #45454d;
  font-size: 13px;
  font-weight: 650;
}

.card-title > span {
  color: #aaaab2;
  font-size: 12px;
}

.detail-card h4 {
  color: #3f3f46;
  font-size: 14px;
  font-weight: 600;
}

.description {
  margin-top: 7px;
  color: #696972;
  font-size: 13px;
  line-height: 1.8;
  white-space: pre-wrap;
}

.expected {
  margin-top: 9px;
  padding: 8px 10px;
  border-radius: 7px;
  color: #5f6f8f;
  background: #f5f8ff;
  font-size: 12px;
}

.meta-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px 15px;
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px dashed #f0f0f4;
}

.meta-grid div {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.meta-grid span {
  color: #aaaab2;
  font-size: 11px;
}

.meta-grid strong {
  color: #6a6a73;
  font-size: 12px;
  font-weight: 500;
  line-height: 1.55;
}

.linked-order {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 9px;
  border-radius: 8px;
  background: #fafafb;
}

.linked-order__thumb {
  display: grid;
  place-items: center;
  width: 38px;
  height: 38px;
  border-radius: 8px;
  color: #2f6fe4;
  background: #eef4ff;
  font-size: 16px;
}

.linked-order__copy {
  display: flex;
  flex-direction: column;
  gap: 2px;
  flex: 1;
  min-width: 0;
}

.linked-order__copy strong {
  overflow: hidden;
  color: #57575f;
  font-size: 12px;
  font-weight: 550;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.linked-order__copy span {
  color: #a4a4ac;
  font-size: 12px;
}

.linked-order__end {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 4px;
}

.linked-order__end > strong {
  color: #d33e2e;
  font-family: 'DIN Alternate', 'Bahnschrift', sans-serif;
  font-size: 13px;
}

.ai-card {
  background: linear-gradient(180deg, #fff, #f5f9ff);
}

.ai-reply {
  padding: 11px 12px;
  border-left: 3px solid #9fc0f4;
  border-radius: 0 8px 8px 0;
  color: #44506b;
  background: #eef4ff;
  font-size: 12px;
  line-height: 1.85;
  white-space: pre-wrap;
}

.ai-steps {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
  margin-top: 9px;
}

.ai-steps span {
  padding: 3px 7px;
  border-radius: 4px;
  color: #6b7a99;
  background: #f3f7ff;
  font-size: 11px;
}

.agent-trace {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.agent-run {
  overflow: hidden;
  border: 1px solid #f0f0f4;
  border-radius: 8px;
}

.agent-run.is-open {
  border-color: #dbe6f5;
}

.agent-run__head {
  display: flex;
  align-items: center;
  gap: 7px;
  width: 100%;
  padding: 10px 11px;
  text-align: left;
  background: #fff;
  cursor: pointer;
}

.agent-run__dot {
  flex: 0 0 6px;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #12a977;
}

.agent-run__dot.is-failed {
  background: #d63428;
}

.agent-run__dot.is-fallback {
  background: #e4941e;
}

.agent-run__name {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: #5c5c65;
  font-size: 12px;
  font-weight: 550;
}

.agent-run__status {
  padding: 2px 5px;
  border-radius: 3px;
  color: #0e8f65;
  background: #edf9f4;
  font-size: 11px;
}

.agent-run__model {
  margin-left: auto;
  color: #b1b1b9;
  font-size: 11px;
}

.agent-run__duration {
  color: #b1b1b9;
  font-size: 11px;
}

.agent-run__arrow {
  color: #c2c2ca;
  font-size: 12px;
  transition: transform 0.2s ease;
}

.agent-run.is-open .agent-run__arrow {
  transform: rotate(90deg);
}

.agent-run__body {
  padding: 8px 10px 10px;
  border-top: 1px solid #f5f5f7;
  background: #fbfbfc;
}

.agent-run__body pre {
  max-height: 180px;
  margin: 0;
  padding: 8px;
  overflow: auto;
  border-radius: 5px;
  color: #67676f;
  background: #f3f3f6;
  font-family: 'Cascadia Code', 'SFMono-Regular', Consolas, monospace;
  font-size: 11px;
  line-height: 1.55;
  white-space: pre-wrap;
}

.run-error {
  margin-bottom: 7px;
  color: #c44532;
  font-size: 12px;
}

.agent-token-summary {
  margin: 0 0 8px;
  color: #8a8a94;
  font-size: 11px;
}

.agent-round + .agent-round {
  margin-top: 10px;
}

.agent-round__title {
  margin: 0 0 6px;
  color: #8a8a94;
  font-size: 11px;
  font-weight: 600;
}

.agent-run__tokens {
  color: #238181;
  font-size: 11px;
  white-space: nowrap;
}

.llm-call-section {
  margin-top: 12px;
}

.llm-call-section h4 {
  margin: 0 0 6px;
  color: #5c5c65;
  font-size: 12px;
  font-weight: 600;
}

.ok-text {
  color: #0e8f65;
}

.bad-text {
  color: #c44532;
}

.muted {
  color: #aaaab2;
}

.empty-text {
  color: #aaaab2;
  font-size: 12px;
}

.conversation-link {
  display: flex;
  align-items: center;
  gap: 10px;
}

.conversation-link__icon {
  display: grid;
  place-items: center;
  width: 37px;
  height: 37px;
  border-radius: 9px;
  color: #238181;
  background: #edf8f8;
  font-size: 16px;
}

.conversation-link > div {
  flex: 1;
  min-width: 0;
}

.conversation-link h3 {
  color: #4a4a52;
  font-size: 12px;
  font-weight: 600;
}

.conversation-link p {
  margin-top: 3px;
  color: #a0a0a8;
  font-size: 12px;
}

.drawer-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex: 0 0 auto;
  padding: 12px 19px;
  border-top: 1px solid #ececf1;
  background: #fff;
}

.foot-note {
  color: #aaaab2;
  font-size: 11px;
}

.drawer-foot > div {
  display: flex;
  gap: 8px;
}

.drawer-foot :deep(.el-button) {
  height: 36px;
  padding: 0 16px;
  border-radius: 8px;
  font-size: 13px;
}

.drawer-loading {
  height: 100%;
}

@media (max-width: 660px) {
  .summary-strip {
    grid-template-columns: 1fr 1fr;
  }

  .meta-grid {
    grid-template-columns: 1fr;
  }

  .drawer-foot {
    align-items: flex-end;
  }

  .foot-note {
    display: none;
  }
}
.workflow-card :deep(.el-steps) {
  margin: 6px 0;
}

.classify-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 10px;
  margin-top: 8px;
}

.classify-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 10px 12px;
  border: 1px solid #ececf1;
  border-radius: 10px;
  background: #fff;
}

.classify-item span {
  color: #8a8a94;
  font-size: 12px;
}

.classify-item strong {
  font-size: 14px;
  color: #2b2b33;
}

.classify-reason {
  margin: 10px 0 0;
  padding: 8px 10px;
  border-radius: 8px;
  background: #f5f8ff;
  color: #5a6478;
  font-size: 12px;
  line-height: 1.6;
}

.workflow-hint {
  margin: 6px 0 0;
  color: #8a8a94;
  font-size: 13px;
  line-height: 1.6;
}

.step-kind {
  margin-left: 6px;
  transform: scale(0.9);
}

.workflow-advance {
  display: flex;
  gap: 8px;
  margin-top: 10px;
}

.workflow-history {
  margin-top: 10px;
  padding-top: 8px;
  border-top: 1px dashed #ececf1;
  color: #8a8a94;
  font-size: 12px;
}

.workflow-history p {
  margin: 3px 0;
  line-height: 1.5;
}
</style>
