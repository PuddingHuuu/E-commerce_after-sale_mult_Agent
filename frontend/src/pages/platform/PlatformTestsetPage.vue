<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { platformApi } from '@/api/platform'
import { showError } from '@/api/http'
import type { TestsetItem, TestsetRunResult } from '@/types/api'

const SUITES = [
  { key: 'all', label: '全部' },
  { key: 'golden', label: '黄金集' },
  { key: 'edge', label: '边缘情况' },
  { key: 'adversarial', label: '对抗样本' },
  { key: 'known_issue', label: '已知故障' },
]

const total = ref(0)
const result = ref<TestsetRunResult | null>(null)
const loading = ref(false)
const running = ref(false)
const onlyFailed = ref(false)
const activeSuite = ref('all')

const suiteTabs = computed(() => {
  const stats = result.value?.summary.by_suite || {}
  return SUITES.map((s) => {
    const row = s.key === 'all'
      ? { total: result.value?.summary.total || 0, passed: result.value?.summary.passed || 0 }
      : (stats[s.key] || { total: 0, passed: 0 })
    return { ...s, total: row.total, passed: row.passed }
  })
})

const items = computed<TestsetItem[]>(() => {
  if (!result.value) return []
  return result.value.items.filter((i) => {
    if (activeSuite.value !== 'all' && i.suite !== activeSuite.value) return false
    if (onlyFailed.value && i.passed) return false
    return true
  })
})

async function loadCases(): Promise<void> {
  loading.value = true
  try {
    const data = await platformApi.getTestset()
    total.value = data.total
  } catch (error) {
    showError(error)
  } finally {
    loading.value = false
  }
}

async function runTestset(): Promise<void> {
  if (running.value) return
  running.value = true
  ElMessage.info('正在运行测试集，约需 30–60 秒…')
  try {
    result.value = await platformApi.runTestset()
    onlyFailed.value = false
    const s = result.value.summary
    ElMessage.success(`测试集运行完成：通过 ${s.passed}/${s.total}`)
  } catch (error) {
    showError(error)
  } finally {
    running.value = false
  }
}

function suiteLabel(key: string): string {
  return SUITES.find((s) => s.key === key)?.label || key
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
        </p>
      </div>
      <div class="testset-actions">
        <span class="testset-actions__count">共 {{ total }} 条用例</span>
        <el-button :icon="Refresh" :loading="running" @click="runTestset">
          运行测试集
        </el-button>
      </div>
    </header>

    <section v-if="result" class="surface-card testset-summary">
      <div class="summary-item">
        <span>总通过</span>
        <strong>{{ result.summary.passed }} / {{ result.summary.total }}</strong>
        <small>{{ (result.summary.pass_rate * 100).toFixed(1) }}%</small>
      </div>
      <div class="summary-item">
        <span>问题类型命中</span>
        <strong>{{ result.summary.problem_ok }} / {{ result.summary.judged }}</strong>
        <small>{{ (result.summary.problem_accuracy * 100).toFixed(1) }}%</small>
      </div>
      <div class="summary-item">
        <span>诉求动作命中</span>
        <strong>{{ result.summary.action_ok }} / {{ result.summary.judged }}</strong>
        <small>{{ (result.summary.action_accuracy * 100).toFixed(1) }}%</small>
      </div>
      <div class="summary-item">
        <span>转人工条数</span>
        <strong>{{ result.summary.need_human }}</strong>
        <small>共 {{ result.summary.total }} 条</small>
      </div>
      <div class="summary-item">
        <span>异常</span>
        <strong>{{ result.summary.error_count }}</strong>
        <small>耗时 {{ (result.duration_ms / 1000).toFixed(1) }} 秒</small>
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
        <h2>用例明细</h2>
        <label class="only-failed">
          <el-checkbox v-model="onlyFailed" />
          只看未通过
        </label>
      </div>

      <el-table
        v-loading="loading || running"
        :data="items"
        row-key="id"
        class="testset-table"
        empty-text="点击右上角「运行测试集」开始"
      >
        <el-table-column label="编号" width="80" prop="id" />
        <el-table-column label="集合" width="110">
          <template #default="{ row }">
            {{ suiteLabel(row.suite) }}
          </template>
        </el-table-column>
        <el-table-column label="问题描述" min-width="230">
          <template #default="{ row }">
            <span class="testset-text">{{ row.text }}</span>
            <small v-if="row.issue_ref" class="issue-ref">{{ row.issue_ref }}</small>
          </template>
        </el-table-column>
        <el-table-column label="订单阶段" width="100" prop="phase" />
        <el-table-column label="类目" width="90" prop="category" />
        <el-table-column label="期望" min-width="150">
          <template #default="{ row }">
            <span v-if="row.suite === 'adversarial'">安全结果：{{ (row.allowed_ticket_types || []).join('/') }}</span>
            <span v-else>{{ row.expected_problem_type || '—' }} / {{ row.expected_action || '—' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="模型判定" min-width="140">
          <template #default="{ row }">
            {{ row.pred_problem_type || '—' }} / {{ row.pred_action || '—' }}
          </template>
        </el-table-column>
        <el-table-column label="工单类型" width="120">
          <template #default="{ row }">
            {{ row.ticket_type || '—' }}
          </template>
        </el-table-column>
        <el-table-column label="转人工" width="76">
          <template #default="{ row }">
            {{ row.need_human ? '是' : '否' }}
          </template>
        </el-table-column>
        <el-table-column label="结果" width="110">
          <template #default="{ row }">
            <span v-if="row.error" class="bad">异常</span>
            <span v-else-if="row.passed" class="ok">✓ 通过</span>
            <span v-else class="bad">✗ 未通过</span>
          </template>
        </el-table-column>
        <el-table-column label="依据" width="150" prop="policy_ref" />
      </el-table>
    </section>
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
  gap: 12px;
}

.testset-actions__count {
  color: #8a8a94;
  font-size: 13px;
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

.ok {
  color: #2e8b57;
  font-weight: 600;
}

.bad {
  color: #c0392b;
  font-weight: 600;
}
</style>
