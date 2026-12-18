<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { platformApi } from '@/api/platform'
import { showError } from '@/api/http'
import { formatDateTime } from '@/utils/format'
import { getOrderStatus, getTicketStatus } from '@/utils/labels'
import type {
  LlmCallRecord,
  TestsetCase,
  TestsetCaseResult,
  TestsetEngine,
  TestsetItem,
  TestsetRunDetail,
  TestsetRunSummary,
} from '@/types/api'

const SUITES = [
  { key: 'all', label: '全部' },
  { key: 'golden', label: '黄金集' },
  { key: 'edge', label: '边缘情况' },
  { key: 'adversarial', label: '对抗样本' },
  { key: 'known_issue', label: '已知故障' },
]

const ENGINES: { key: TestsetEngine; label: string; hint: string }[] = [
  { key: 'quick', label: '快速评测', hint: '分类器 + 规则表，不写库、速度快' },
  { key: 'sandbox', label: '完整流程（沙箱）', hint: '每条用例独立沙箱库，跑真实 LangGraph 全链路并真实调用模型' },
]

const engine = ref<TestsetEngine>('quick')
const cases = ref<TestsetCase[]>([])
const latestRun = ref<TestsetRunSummary | null>(null)
const loading = ref(false)
const running = ref(false)
const rowRunningId = ref<string | null>(null)
const onlyFailed = ref(false)
const activeSuite = ref('all')

const detailVisible = ref(false)
const detailCase = ref<TestsetCase | null>(null)
const detailResult = ref<TestsetCaseResult | null>(null)

const historyVisible = ref(false)
const historyLoading = ref(false)
const historyEngine = ref<'' | TestsetEngine>('')
const runs = ref<TestsetRunSummary[]>([])
const runTotal = ref(0)
const runPage = ref(1)
const runPageSize = 10

const runDetailVisible = ref(false)
const runDetailLoading = ref(false)
const runDetail = ref<TestsetRunDetail | null>(null)

const currentEngine = computed(
  () => ENGINES.find((item) => item.key === engine.value) ?? ENGINES[0],
)

const suiteTabs = computed(() =>
  SUITES.map((suite) => {
    const suiteCases = suite.key === 'all'
      ? cases.value
      : cases.value.filter((item) => item.suite === suite.key)
    const passed = suiteCases.filter((item) => item.latest?.passed).length
    return { ...suite, total: suiteCases.length, passed }
  }),
)

const filteredCases = computed(() =>
  cases.value.filter((item) => {
    if (activeSuite.value !== 'all' && item.suite !== activeSuite.value) return false
    if (onlyFailed.value && (!item.latest || item.latest.passed)) return false
    return true
  }),
)

const detailExtra = computed(() => detailResult.value?.extra_json || null)
const detailLlmCalls = computed<LlmCallRecord[]>(() => {
  const extra = detailExtra.value
  if (!extra) return []
  return extra.llm_usage?.calls ?? extra.token_usage?.calls ?? []
})
const detailTokenUsage = computed(() => {
  const extra = detailExtra.value
  const detail = detailResult.value
  if (extra?.token_usage) return extra.token_usage
  if (extra?.llm_usage) return extra.llm_usage
  return {
    prompt_tokens: detail?.prompt_tokens ?? 0,
    completion_tokens: detail?.completion_tokens ?? 0,
    total_tokens: detail?.total_tokens ?? 0,
    llm_calls: detail?.llm_calls ?? 0,
  }
})
const detailOrderStatus = computed(() => {
  const status = detailExtra.value?.order?.order_status
  return status ? getOrderStatus(status).label : '—'
})
const detailTicketStatus = computed(() => {
  const status = detailExtra.value?.ticket?.status
  return status ? getTicketStatus(status).label : '—'
})

async function loadCases(): Promise<void> {
  loading.value = true
  try {
    const data = await platformApi.getTestset(engine.value)
    cases.value = data.cases
    latestRun.value = data.latest_run
  } catch (error) {
    showError(error)
  } finally {
    loading.value = false
  }
}

function switchEngine(next: TestsetEngine): void {
  if (engine.value === next) return
  engine.value = next
  activeSuite.value = 'all'
  onlyFailed.value = false
  void loadCases()
}

async function runTestset(): Promise<void> {
  if (running.value) return
  running.value = true
  ElMessage.info(
    engine.value === 'sandbox'
      ? '正在运行完整流程沙箱测试，将真实调用模型，耗时较长…'
      : '正在运行测试集，约需 30–60 秒…',
  )
  try {
    const result = await platformApi.runTestset(engine.value)
    await loadCases()
    ElMessage.success(`测试集运行完成：通过 ${result.passed}/${result.total_cases}`)
  } catch (error) {
    showError(error)
  } finally {
    running.value = false
  }
}

async function runSingle(row: TestsetCase): Promise<void> {
  if (rowRunningId.value) return
  rowRunningId.value = row.id
  try {
    const result = await platformApi.runTestsetCase(row.id, engine.value)
    const item = result.items[0]
    await loadCases()
    if (item) {
      ElMessage.success(
        item.error
          ? `用例 ${row.id} 运行异常：${item.error}`
          : `用例 ${row.id} ${item.passed ? '通过' : '未通过'}`,
      )
    }
  } catch (error) {
    showError(error)
  } finally {
    rowRunningId.value = null
  }
}

function openDetail(row: TestsetCase): void {
  detailCase.value = row
  detailResult.value = row.latest ?? null
  detailVisible.value = true
}

function openRunItem(row: TestsetItem): void {
  const pseudoCase: TestsetCase = {
    id: row.id,
    suite: row.suite || '',
    text: row.text || '',
    phase: row.phase || '',
    category: row.category || '',
    problem_type: row.expected_problem_type,
    action: row.expected_action,
    source: row.source || '',
    issue_ref: row.issue_ref || undefined,
    allowed_ticket_types: row.allowed_ticket_types,
    allowed_actions: row.allowed_actions,
    latest: row,
  }
  detailCase.value = pseudoCase
  detailResult.value = row
  detailVisible.value = true
}

async function openHistory(): Promise<void> {
  historyVisible.value = true
  runPage.value = 1
  await loadRuns()
}

async function loadRuns(): Promise<void> {
  historyLoading.value = true
  try {
    const data = await platformApi.getTestsetRuns({
      engine: historyEngine.value || undefined,
      page: runPage.value,
      page_size: runPageSize,
    })
    runs.value = data.items
    runTotal.value = data.total
  } catch (error) {
    showError(error)
  } finally {
    historyLoading.value = false
  }
}

function changeHistoryEngine(): void {
  runPage.value = 1
  void loadRuns()
}

function changeRunPage(page: number): void {
  runPage.value = page
  void loadRuns()
}

async function openRunDetail(run: TestsetRunSummary): Promise<void> {
  runDetailLoading.value = true
  runDetailVisible.value = true
  runDetail.value = null
  try {
    runDetail.value = await platformApi.getTestsetRun(run.id)
  } catch (error) {
    runDetailVisible.value = false
    showError(error)
  } finally {
    runDetailLoading.value = false
  }
}

function suiteLabel(key: string | null | undefined): string {
  if (!key) return '—'
  return SUITES.find((suite) => suite.key === key)?.label || key
}

function engineLabel(key: string): string {
  return ENGINES.find((item) => item.key === key)?.label || key
}

function formatDuration(ms: number | null | undefined): string {
  if (ms == null) return '—'
  return `${(ms / 1000).toFixed(1)} 秒`
}

function formatTokens(value: number | null | undefined): string {
  return (value ?? 0).toLocaleString()
}

function agentNameLabel(name: string | null | undefined): string {
  const labels: Record<string, string> = {
    classifier: '分类 Agent',
    reply: '回复 Agent',
    gate: '状态门禁',
    gate_reply: '门禁回复',
  }
  return labels[name || ''] || name || '—'
}

function formatExpected(row: TestsetCase): string {
  if (row.suite === 'adversarial') {
    return `安全结果：${(row.allowed_ticket_types || []).join('/')}`
  }
  return `${row.problem_type || '—'} / ${row.action || '—'}`
}

function formatItemExpected(row: TestsetItem): string {
  if (row.suite === 'adversarial') {
    return `安全结果：${(row.allowed_ticket_types || []).join('/')}`
  }
  return `${row.expected_problem_type || '—'} / ${row.expected_action || '—'}`
}

function formatChecks(checks: Record<string, boolean> | undefined): { key: string; ok: boolean }[] {
  if (!checks) return []
  const labels: Record<string, string> = {
    status_finalized: '工单已落终态',
    reply_present: 'AI 回复非空',
    agent_runs_complete: 'Agent 轨迹完整',
    no_state_errors: '流程无报错',
    verify_passed: '结果校验通过',
    ticket_context_used: '静态上下文已注入',
    entry_gate_reject: '输入门禁已拦截',
    intent_ok: '意图判定命中',
    policy_ok: '政策依据命中',
    script_ok: '话术脚本命中',
    options_ok: '安抚选项命中',
    need_human_ok: '转人工判定命中',
    entry_ok: '入口门禁判定命中',
  }
  return Object.entries(checks).map(([key, ok]) => ({ key: labels[key] || key, ok }))
}

function formatCitations(citations: Record<string, unknown> | null | undefined): string {
  if (!citations) return '—'
  return JSON.stringify(citations, null, 2)
}

onMounted(loadCases)
</script>

<template>
  <div class="platform-testset-page">
    <header class="page-head platform-page-head">
      <div>
        <p class="eyebrow">TEST SET</p>
        <h1 class="page-title">测试集</h1>
        <p class="page-desc">
          按四层结构评测：黄金集（唯一答案）、边缘情况（规则临界点）、对抗样本（安全底线）、已知故障（回归）。
          支持快速评测与沙箱完整流程，运行结果自动保存为测试记录。
        </p>
      </div>
      <div class="testset-actions">
        <div class="engine-switch">
          <button
            v-for="item in ENGINES"
            :key="item.key"
            type="button"
            class="engine-btn"
            :class="{ 'is-active': engine === item.key }"
            @click="switchEngine(item.key)"
          >
            {{ item.label }}
          </button>
        </div>
        <span class="testset-actions__count">共 {{ cases.length }} 条用例</span>
        <el-button @click="openHistory">测试记录</el-button>
        <el-button type="primary" :icon="Refresh" :loading="running" @click="runTestset">
          运行测试集
        </el-button>
      </div>
    </header>

    <p class="engine-hint">{{ currentEngine.hint }}</p>

    <section v-if="latestRun" class="surface-card testset-summary">
      <div class="summary-item">
        <span>最近{{ latestRun.scope === 'single' ? '单条' : '全量' }}运行 · 总通过</span>
        <strong>{{ latestRun.passed }} / {{ latestRun.total_cases }}</strong>
        <small>{{ (latestRun.pass_rate * 100).toFixed(1) }}%</small>
      </div>
      <div class="summary-item">
        <span>问题类型命中</span>
        <strong>{{ latestRun.summary.problem_ok }} / {{ latestRun.summary.judged }}</strong>
        <small>{{ ((latestRun.summary.problem_accuracy || 0) * 100).toFixed(1) }}%</small>
      </div>
      <div class="summary-item">
        <span>诉求动作命中</span>
        <strong>{{ latestRun.summary.action_ok }} / {{ latestRun.summary.judged }}</strong>
        <small>{{ ((latestRun.summary.action_accuracy || 0) * 100).toFixed(1) }}%</small>
      </div>
      <div class="summary-item">
        <span>转人工条数</span>
        <strong>{{ latestRun.summary.need_human }}</strong>
        <small>共 {{ latestRun.total_cases }} 条</small>
      </div>
      <div class="summary-item">
        <span>Token 消耗</span>
        <strong>{{ formatTokens(latestRun.total_tokens) }}</strong>
        <small>
          输入 {{ formatTokens(latestRun.prompt_tokens) }} / 输出
          {{ formatTokens(latestRun.completion_tokens) }} · {{ latestRun.llm_calls || 0 }} 次调用
        </small>
      </div>
      <div class="summary-item">
        <span>异常</span>
        <strong>{{ latestRun.summary.error_count }}</strong>
        <small>耗时 {{ formatDuration(latestRun.duration_ms) }}</small>
      </div>
      <div class="summary-item summary-item--meta">
        <span>运行信息</span>
        <small>{{ latestRun.operator_name || '—' }}</small>
        <small>{{ latestRun.created_at ? formatDateTime(latestRun.created_at) : '—' }}</small>
      </div>
    </section>

    <section class="surface-card">
      <div class="suite-tabs">
        <button
          v-for="tab in suiteTabs"
          :key="tab.key"
          type="button"
          class="suite-tab"
          :class="{ 'is-active': activeSuite === tab.key }"
          @click="activeSuite = tab.key"
        >
          <span>{{ tab.label }}</span>
          <em>{{ tab.passed }}/{{ tab.total }}</em>
        </button>
      </div>

      <div class="table-head">
        <h2>用例明细（展示每条用例最新结果）</h2>
        <label class="only-failed">
          <el-checkbox v-model="onlyFailed" />
          只看未通过
        </label>
      </div>

      <el-table
        v-loading="loading || running"
        :data="filteredCases"
        row-key="id"
        class="testset-table"
        row-class-name="clickable-row"
        empty-text="点击右上角「运行测试集」开始"
        @row-click="openDetail"
      >
        <el-table-column label="编号" width="78" prop="id" />
        <el-table-column label="集合" width="96">
          <template #default="{ row }">
            {{ suiteLabel(row.suite) }}
          </template>
        </el-table-column>
        <el-table-column label="问题描述" min-width="220">
          <template #default="{ row }">
            <span class="testset-text">{{ row.text }}</span>
            <small v-if="row.issue_ref" class="issue-ref">{{ row.issue_ref }}</small>
          </template>
        </el-table-column>
        <el-table-column label="订单阶段" width="92" prop="phase" />
        <el-table-column label="类目" width="80" prop="category" />
        <el-table-column label="期望" min-width="145">
          <template #default="{ row }">
            {{ formatExpected(row) }}
          </template>
        </el-table-column>
        <el-table-column label="最新判定" min-width="135">
          <template #default="{ row }">
            <template v-if="row.latest">
              {{ row.latest.pred_problem_type || '—' }} / {{ row.latest.pred_action || '—' }}
            </template>
            <span v-else class="muted">未运行</span>
          </template>
        </el-table-column>
        <el-table-column label="工单类型" width="108">
          <template #default="{ row }">
            {{ row.latest?.ticket_type || '—' }}
          </template>
        </el-table-column>
        <el-table-column label="转人工" width="72">
          <template #default="{ row }">
            {{ row.latest ? (row.latest.need_human ? '是' : '否') : '—' }}
          </template>
        </el-table-column>
        <el-table-column label="Token" width="96">
          <template #default="{ row }">
            {{ row.latest ? formatTokens(row.latest.total_tokens) : '—' }}
          </template>
        </el-table-column>
        <el-table-column label="结果" width="96">
          <template #default="{ row }">
            <template v-if="row.latest">
              <span v-if="row.latest.error" class="bad">异常</span>
              <span v-else-if="row.latest.passed" class="ok">✓ 通过</span>
              <span v-else class="bad">✗ 未通过</span>
            </template>
            <span v-else class="muted">未运行</span>
          </template>
        </el-table-column>
        <el-table-column label="最近运行" width="146">
          <template #default="{ row }">
            <span class="time-text">
              {{ row.latest?.created_at ? formatDateTime(row.latest.created_at) : '—' }}
            </span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="88" fixed="right">
          <template #default="{ row }">
            <el-button
              link
              type="primary"
              size="small"
              :loading="rowRunningId === row.id"
              :disabled="Boolean(rowRunningId) && rowRunningId !== row.id"
              @click.stop="runSingle(row)"
            >
              运行
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </section>

    <!-- 用例详情 -->
    <el-drawer v-model="detailVisible" title="用例详情" size="620px">
      <div v-if="detailCase" class="detail-body">
        <section class="detail-card">
          <div class="detail-card__head">
            <strong>{{ detailCase.id }}</strong>
            <span class="tag">{{ suiteLabel(detailCase.suite) }}</span>
            <span v-if="detailCase.issue_ref" class="issue-ref">{{ detailCase.issue_ref }}</span>
          </div>
          <p class="detail-text">{{ detailCase.text }}</p>
          <dl class="detail-grid">
            <div><dt>订单阶段</dt><dd>{{ detailCase.phase }}</dd></div>
            <div><dt>类目</dt><dd>{{ detailCase.category }}</dd></div>
            <div><dt>来源</dt><dd>{{ detailCase.source || '—' }}</dd></div>
            <div><dt>期望</dt><dd>{{ formatExpected(detailCase) }}</dd></div>
            <div v-if="detailCase.intent"><dt>期望意图</dt><dd>{{ detailCase.intent }}</dd></div>
            <div v-if="detailCase.policy_ref"><dt>期望政策</dt><dd>{{ detailCase.policy_ref }}</dd></div>
            <div v-if="detailCase.expected_entry_gate"><dt>入口门禁</dt><dd>{{ detailCase.expected_entry_gate }}</dd></div>
          </dl>
        </section>

        <section v-if="!detailResult" class="detail-card muted">该用例在当前评测模式下暂无运行结果。</section>

        <template v-else>
          <section class="detail-card">
            <div class="detail-card__head">
              <strong>最新结果</strong>
              <span v-if="detailResult.error" class="bad">异常</span>
              <span v-else-if="detailResult.passed" class="ok">✓ 通过</span>
              <span v-else class="bad">✗ 未通过</span>
              <span class="muted">耗时 {{ formatDuration(detailResult.duration_ms) }}</span>
            </div>
            <dl class="detail-grid">
              <div><dt>模型判定</dt><dd>{{ detailResult.pred_problem_type || '—' }} / {{ detailResult.pred_action || '—' }}</dd></div>
              <div v-if="detailResult.pred_intent"><dt>意图识别</dt><dd>{{ detailResult.pred_intent }}</dd></div>
              <div v-if="detailResult.entry_gate"><dt>输入门禁</dt><dd>{{ detailResult.entry_gate === 'reject' ? '入口拦截（422）' : '通过' }}</dd></div>
              <div><dt>置信度</dt><dd>{{ detailResult.confidence ?? '—' }}</dd></div>
              <div><dt>工单类型</dt><dd>{{ detailResult.ticket_type || '—' }}</dd></div>
              <div><dt>转人工</dt><dd>{{ detailResult.need_human ? '是' : '否' }}</dd></div>
              <div><dt>政策依据</dt><dd>{{ detailResult.policy_ref || '—' }}</dd></div>
              <div>
                <dt>Token 消耗</dt>
                <dd>
                  {{ formatTokens(detailTokenUsage.total_tokens) }}（入
                  {{ formatTokens(detailTokenUsage.prompt_tokens) }} / 出
                  {{ formatTokens(detailTokenUsage.completion_tokens) }}，{{ detailTokenUsage.llm_calls || 0 }} 次调用）
                </dd>
              </div>
              <div><dt>运行时间</dt><dd>{{ detailResult.created_at ? formatDateTime(detailResult.created_at) : '—' }}</dd></div>
            </dl>
            <p v-if="detailResult.reason" class="detail-line"><span>原因：</span>{{ detailResult.reason }}</p>
            <p v-if="detailResult.error" class="detail-line bad"><span>错误：</span>{{ detailResult.error }}</p>
          </section>

          <template v-if="detailExtra">
            <section v-if="detailExtra.ticket || detailExtra.order" class="detail-card">
              <h4>完整流程 · 最终工单与订单</h4>
              <dl class="detail-grid">
                <div><dt>工单终态</dt><dd>{{ detailTicketStatus }}（{{ detailExtra.ticket?.status || '—' }}）</dd></div>
                <div><dt>工单类型</dt><dd>{{ detailExtra.ticket?.ticket_type || '—' }}</dd></div>
                <div><dt>处理结果</dt><dd>{{ detailExtra.ticket?.resolution || '—' }}</dd></div>
                <div><dt>转人工</dt><dd>{{ detailExtra.ticket?.need_human ? '是' : '否' }}</dd></div>
                <div><dt>订单阶段</dt><dd>{{ detailExtra.order_phase || '—' }}</dd></div>
                <div><dt>关联订单号</dt><dd>{{ detailExtra.order?.order_no || '—' }}</dd></div>
                <div><dt>订单状态</dt><dd>{{ detailOrderStatus }}（{{ detailExtra.order?.order_status || '—' }}）</dd></div>
                <div><dt>支付状态</dt><dd>{{ detailExtra.order?.payment_status || '—' }}</dd></div>
                <div><dt>物流状态</dt><dd>{{ detailExtra.order?.shipping_status || '—' }}</dd></div>
                <div><dt>售后状态</dt><dd>{{ detailExtra.order?.after_sale_status || '—' }}</dd></div>
                <div><dt>商品件数</dt><dd>{{ detailExtra.order?.item_count ?? '—' }}</dd></div>
                <div><dt>商品金额</dt><dd>{{ detailExtra.order?.goods_amount ?? '—' }}</dd></div>
                <div><dt>实付 / 退款</dt><dd>{{ detailExtra.order?.paid_amount ?? '—' }} / {{ detailExtra.order?.refund_amount ?? '—' }}</dd></div>
              </dl>
              <template v-if="detailExtra.order?.items?.length">
                <h5 class="detail-subtitle">关联订单商品</h5>
                <el-table :data="detailExtra.order.items" size="small">
                  <el-table-column label="商品" min-width="150">
                    <template #default="{ row }">
                      <span>{{ row.product_name }}</span>
                      <small v-if="row.product_id" class="issue-ref">#{{ row.product_id }}</small>
                    </template>
                  </el-table-column>
                  <el-table-column label="规格" min-width="110">
                    <template #default="{ row }">
                      {{ row.sku_spec || '默认规格' }}
                      <small v-if="row.sku_id" class="issue-ref">{{ row.sku_id }}</small>
                    </template>
                  </el-table-column>
                  <el-table-column label="购买数量" width="78" prop="quantity" />
                  <el-table-column label="勾选数量" width="78">
                    <template #default="{ row }">{{ row.selected_quantity ?? 0 }}</template>
                  </el-table-column>
                  <el-table-column label="实付" width="82">
                    <template #default="{ row }">{{ row.pay_amount ?? '—' }}</template>
                  </el-table-column>
                  <el-table-column label="已退数量" width="78">
                    <template #default="{ row }">{{ row.refund_quantity ?? 0 }}</template>
                  </el-table-column>
                  <el-table-column label="已退金额" width="82">
                    <template #default="{ row }">{{ row.refund_amount ?? '—' }}</template>
                  </el-table-column>
                </el-table>
              </template>
              <p v-if="detailExtra.ticket?.escalation_reason" class="detail-line">
                <span>转人工原因：</span>{{ detailExtra.ticket.escalation_reason }}
              </p>
              <div v-if="detailExtra.ticket?.ai_reply" class="reply-box">{{ detailExtra.ticket.ai_reply }}</div>
            </section>

            <section class="detail-card">
              <h4>流程校验</h4>
              <ul class="check-list">
                <li v-for="item in formatChecks(detailExtra.checks)" :key="item.key" :class="item.ok ? 'ok' : 'bad'">
                  {{ item.ok ? '✓' : '✗' }} {{ item.key }}
                </li>
              </ul>
              <p v-if="detailExtra.verify?.errors?.length" class="detail-line bad">
                <span>校验错误：</span>{{ detailExtra.verify.errors.join('；') }}
              </p>
              <p v-if="detailExtra.state_errors?.length" class="detail-line bad">
                <span>流程错误：</span>{{ detailExtra.state_errors.join('；') }}
              </p>
            </section>

            <section v-if="detailExtra.agent_runs?.length" class="detail-card">
              <h4>
                Agent 轨迹
                <small v-if="detailExtra.timings?.flow_total != null" class="muted">
                  流程总耗时 {{ detailExtra.timings.flow_total }} ms
                </small>
              </h4>
              <el-table :data="detailExtra.agent_runs || []" size="small">
                <el-table-column label="轮" width="42">
                  <template #default="{ row }">{{ row.run_round || 1 }}</template>
                </el-table-column>
                <el-table-column label="#" width="44" prop="sequence" />
                <el-table-column label="Agent" prop="agent_name" />
                <el-table-column label="状态" width="80" prop="status" />
                <el-table-column label="模型" width="120" prop="model_name" />
                <el-table-column label="输入/输出 Token" width="128">
                  <template #default="{ row }">
                    {{ formatTokens(row.prompt_tokens) }} / {{ formatTokens(row.completion_tokens) }}
                  </template>
                </el-table-column>
                <el-table-column label="耗时" width="80">
                  <template #default="{ row }">{{ row.duration_ms != null ? `${row.duration_ms} ms` : '—' }}</template>
                </el-table-column>
              </el-table>
            </section>

            <section v-if="detailLlmCalls.length" class="detail-card">
              <h4>LLM 调用明细</h4>
              <el-table :data="detailLlmCalls" size="small">
                <el-table-column label="#" width="44">
                  <template #default="{ row, $index }">{{ row.attempt ?? $index + 1 }}</template>
                </el-table-column>
                <el-table-column label="Agent" width="104">
                  <template #default="{ row }">{{ agentNameLabel(row.agent) }}</template>
                </el-table-column>
                <el-table-column label="状态" width="72">
                  <template #default="{ row }">
                    <span :class="row.status === 'success' ? 'ok' : 'bad'">
                      {{ row.status === 'success' ? '成功' : '失败' }}
                    </span>
                  </template>
                </el-table-column>
                <el-table-column label="输入" width="72">
                  <template #default="{ row }">{{ formatTokens(row.prompt_tokens) }}</template>
                </el-table-column>
                <el-table-column label="输出" width="64">
                  <template #default="{ row }">{{ formatTokens(row.completion_tokens) }}</template>
                </el-table-column>
                <el-table-column label="耗时" width="78">
                  <template #default="{ row }">
                    {{ row.duration_ms != null ? `${row.duration_ms} ms` : '—' }}
                  </template>
                </el-table-column>
                <el-table-column label="错误" min-width="120">
                  <template #default="{ row }">{{ row.error || '—' }}</template>
                </el-table-column>
              </el-table>
            </section>

            <section class="detail-card">
              <h4>知识检索与附带动作</h4>
              <dl class="detail-grid">
                <div><dt>政策</dt><dd>{{ detailExtra.knowledge?.policy || '—' }}</dd></div>
                <div><dt>话术</dt><dd>{{ detailExtra.knowledge?.script_id || '—' }}</dd></div>
                <div><dt>商家确认</dt><dd>{{ detailExtra.merchant_confirmation ? `${detailExtra.merchant_confirmation.status} / ${detailExtra.merchant_confirmation.change_type}` : '无' }}</dd></div>
                <div><dt>转人工会话</dt><dd>{{ detailExtra.conversation ? `#${detailExtra.conversation.id}（${detailExtra.conversation.message_count} 条消息）` : '无' }}</dd></div>
                <div><dt>执行单</dt><dd>{{ detailExtra.execution ? `${detailExtra.execution.execution_type} / ${detailExtra.execution.status}` : '无' }}</dd></div>
              </dl>
              <ul v-if="detailExtra.knowledge?.warnings?.length" class="warn-list">
                <li v-for="(warning, index) in detailExtra.knowledge.warnings" :key="index">{{ warning }}</li>
              </ul>
              <pre class="citations">{{ formatCitations(detailExtra.knowledge?.citations) }}</pre>
            </section>
          </template>
        </template>
      </div>
    </el-drawer>

    <!-- 测试记录 -->
    <el-drawer v-model="historyVisible" title="测试记录" size="860px">
      <div class="history-toolbar">
        <el-select
          v-model="historyEngine"
          clearable
          placeholder="全部引擎"
          style="width: 180px"
          @change="changeHistoryEngine"
        >
          <el-option v-for="item in ENGINES" :key="item.key" :label="item.label" :value="item.key" />
        </el-select>
        <el-button @click="loadRuns">刷新</el-button>
      </div>
      <el-table
        v-loading="historyLoading"
        :data="runs"
        row-key="id"
        class="clickable-row"
        empty-text="暂无测试记录"
        @row-click="openRunDetail"
      >
        <el-table-column label="记录" width="70">
          <template #default="{ row }">#{{ row.id }}</template>
        </el-table-column>
        <el-table-column label="时间" width="160">
          <template #default="{ row }">
            {{ row.created_at ? formatDateTime(row.created_at) : '—' }}
          </template>
        </el-table-column>
        <el-table-column label="引擎" width="140">
          <template #default="{ row }">
            <span class="tag" :class="row.engine === 'sandbox' ? 'tag--sandbox' : ''">
              {{ engineLabel(row.engine) }}
            </span>
          </template>
        </el-table-column>
        <el-table-column label="范围" width="80">
          <template #default="{ row }">{{ row.scope === 'single' ? '单条' : '全量' }}</template>
        </el-table-column>
        <el-table-column label="通过" width="100">
          <template #default="{ row }">{{ row.passed }} / {{ row.total_cases }}</template>
        </el-table-column>
        <el-table-column label="通过率" width="90">
          <template #default="{ row }">{{ (row.pass_rate * 100).toFixed(1) }}%</template>
        </el-table-column>
        <el-table-column label="耗时" width="90">
          <template #default="{ row }">{{ formatDuration(row.duration_ms) }}</template>
        </el-table-column>
        <el-table-column label="Token" width="96">
          <template #default="{ row }">{{ formatTokens(row.total_tokens) }}</template>
        </el-table-column>
        <el-table-column label="操作人" prop="operator_name" min-width="100" />
        <el-table-column label="操作" width="90" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click.stop="openRunDetail(row)">查看详情</el-button>
          </template>
        </el-table-column>
      </el-table>
      <div v-if="runTotal > runPageSize" class="history-pagination">
        <span>共 {{ runTotal }} 条记录</span>
        <el-pagination
          :current-page="runPage"
          :page-size="runPageSize"
          :total="runTotal"
          layout="prev, pager, next"
          background
          @current-change="changeRunPage"
        />
      </div>
    </el-drawer>

    <!-- 测试记录详情 -->
    <el-dialog v-model="runDetailVisible" :title="runDetail ? `测试记录 #${runDetail.id}` : '测试记录详情'" width="960px">
      <div v-loading="runDetailLoading" class="run-detail">
        <template v-if="runDetail">
          <div class="run-detail__meta">
            <span class="tag" :class="runDetail.engine === 'sandbox' ? 'tag--sandbox' : ''">{{ engineLabel(runDetail.engine) }}</span>
            <span>{{ runDetail.scope === 'single' ? '单条运行' : '全量运行' }}</span>
            <span>通过 {{ runDetail.passed }} / {{ runDetail.total_cases }}（{{ (runDetail.pass_rate * 100).toFixed(1) }}%）</span>
            <span>耗时 {{ formatDuration(runDetail.duration_ms) }}</span>
            <span>
              Token {{ formatTokens(runDetail.total_tokens) }}（入
              {{ formatTokens(runDetail.prompt_tokens) }} / 出
              {{ formatTokens(runDetail.completion_tokens) }}，{{ runDetail.llm_calls || 0 }} 次调用）
            </span>
            <span>{{ runDetail.created_at ? formatDateTime(runDetail.created_at) : '—' }}</span>
            <span>操作人：{{ runDetail.operator_name || '—' }}</span>
          </div>
          <el-table :data="runDetail.items" row-key="id" max-height="520" class="clickable-row" @row-click="openRunItem">
            <el-table-column label="编号" width="78" prop="id" />
            <el-table-column label="集合" width="96">
              <template #default="{ row }">{{ suiteLabel(row.suite) }}</template>
            </el-table-column>
            <el-table-column label="问题描述" min-width="220">
              <template #default="{ row }">
                <span class="testset-text">{{ row.text }}</span>
              </template>
            </el-table-column>
            <el-table-column label="期望" min-width="130">
              <template #default="{ row }">{{ formatItemExpected(row) }}</template>
            </el-table-column>
            <el-table-column label="判定" min-width="130">
              <template #default="{ row }">{{ row.pred_problem_type || '—' }} / {{ row.pred_action || '—' }}</template>
            </el-table-column>
            <el-table-column label="工单类型" width="100" prop="ticket_type" />
            <el-table-column label="结果" width="90">
              <template #default="{ row }">
                <span v-if="row.error" class="bad">异常</span>
                <span v-else-if="row.passed" class="ok">✓ 通过</span>
                <span v-else class="bad">✗ 未通过</span>
              </template>
            </el-table-column>
            <el-table-column label="耗时" width="80">
              <template #default="{ row }">{{ formatDuration(row.duration_ms) }}</template>
            </el-table-column>
            <el-table-column label="Token" width="90">
              <template #default="{ row }">{{ formatTokens(row.total_tokens) }}</template>
            </el-table-column>
            <el-table-column label="操作" width="70" fixed="right">
              <template #default="{ row }">
                <el-button link type="primary" size="small" @click.stop="openRunItem(row)">详情</el-button>
              </template>
            </el-table-column>
          </el-table>
        </template>
        <el-empty v-else-if="!runDetailLoading" description="暂无数据" />
      </div>
    </el-dialog>
  </div>
</template>

<style scoped>
.platform-testset-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.testset-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.testset-actions__count {
  color: #8a8a94;
  font-size: 13px;
}

.engine-switch {
  display: inline-flex;
  padding: 3px;
  border: 1px solid #e4e7ed;
  border-radius: 9px;
  background: #f7f8fb;
}

.engine-btn {
  height: 30px;
  padding: 0 11px;
  border: none;
  border-radius: 7px;
  background: transparent;
  color: #5d5d68;
  font-size: 12px;
  cursor: pointer;
  transition: all 0.2s ease;
}

.engine-btn.is-active {
  background: #fff;
  color: #2f6fe4;
  font-weight: 600;
  box-shadow: 0 1px 4px rgba(30, 40, 70, 0.12);
}

.engine-hint {
  margin: -8px 0 0;
  color: #8a8a94;
  font-size: 12px;
}

.testset-summary {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  padding: 18px 20px;
}

.summary-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 130px;
}

.summary-item--meta {
  margin-left: auto;
}

.summary-item span {
  color: #8a8a94;
  font-size: 12px;
}

.summary-item strong {
  font-size: 20px;
  color: #2b2b33;
}

.summary-item small {
  color: #8a8a94;
  font-size: 12px;
}

.suite-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding: 14px 18px 6px;
}

.suite-tab {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  border: 1px solid #e4e7ed;
  border-radius: 8px;
  background: #fff;
  color: #4a4a55;
  font-size: 13px;
  cursor: pointer;
}

.suite-tab em {
  font-style: normal;
  color: #8a8a94;
  font-size: 12px;
}

.suite-tab.is-active {
  border-color: #2f6fe4;
  background: #f2f6ff;
  color: #2f6fe4;
}

.table-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 10px 18px 8px;
}

.table-head h2 {
  margin: 0;
  font-size: 15px;
}

.only-failed {
  display: flex;
  align-items: center;
  gap: 6px;
  color: #6b6b76;
  font-size: 13px;
}

.testset-text {
  white-space: normal;
}

.issue-ref {
  display: block;
  margin-top: 2px;
  color: #b08900;
  font-size: 11px;
}

.time-text {
  color: #777782;
  font-size: 12px;
}

.muted {
  color: #a0a0a8;
}

.ok {
  color: #2e8b57;
  font-weight: 600;
}

.bad {
  color: #c0392b;
  font-weight: 600;
}

.clickable-row :deep(tr) {
  cursor: pointer;
}

.tag {
  display: inline-flex;
  align-items: center;
  height: 22px;
  padding: 0 8px;
  border: 1px solid #dce8ff;
  border-radius: 6px;
  background: #eef4ff;
  color: #2f6fe4;
  font-size: 12px;
}

.tag--sandbox {
  border-color: #e8e0ff;
  background: #f4f0ff;
  color: #7354cd;
}

.detail-body {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.detail-card {
  padding: 14px 16px;
  border: 1px solid #ececf1;
  border-radius: 10px;
  background: #fff;
  font-size: 13px;
  color: #4a4a55;
}

.detail-card__head {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 8px;
}

.detail-card h4 {
  margin: 0 0 10px;
  font-size: 14px;
  color: #2b2b33;
}

.detail-text {
  margin: 6px 0 10px;
  color: #33333c;
  line-height: 1.6;
  white-space: pre-wrap;
}

.detail-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px 14px;
  margin: 0;
}

.detail-grid dt {
  color: #8a8a94;
  font-size: 12px;
}

.detail-grid dd {
  margin: 2px 0 0;
  color: #33333c;
  word-break: break-word;
}

.detail-subtitle {
  margin: 14px 0 8px;
  color: #4a4a52;
  font-size: 13px;
  font-weight: 600;
}

.detail-line {
  margin: 10px 0 0;
  line-height: 1.6;
}

.detail-line span {
  color: #8a8a94;
}

.reply-box {
  margin-top: 10px;
  padding: 10px 12px;
  border-radius: 8px;
  background: #fafafb;
  color: #3a3a43;
  line-height: 1.65;
  white-space: pre-wrap;
}

.check-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 14px;
  margin: 0;
  padding: 0;
  list-style: none;
  font-size: 12px;
}

.warn-list {
  margin: 8px 0 0;
  padding-left: 18px;
  color: #b08900;
  font-size: 12px;
}

.citations {
  margin: 10px 0 0;
  padding: 10px 12px;
  border-radius: 8px;
  background: #f7f8fb;
  color: #5d5d68;
  font-size: 11px;
  white-space: pre-wrap;
  word-break: break-all;
}

.history-toolbar {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}

.history-pagination {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 14px;
  color: #8a8a94;
  font-size: 12px;
}

.run-detail__meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px 16px;
  margin-bottom: 12px;
  color: #5d5d68;
  font-size: 13px;
}
</style>
