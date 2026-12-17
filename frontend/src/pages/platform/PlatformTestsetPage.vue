<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { platformApi } from '@/api/platform'
import { showError } from '@/api/http'
import type { TestsetRunResult } from '@/types/api'

const total = ref(0)
const result = ref<TestsetRunResult | null>(null)
const loading = ref(false)
const running = ref(false)
const onlyFailed = ref(false)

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
    ElMessage.success(`测试集运行完成：问题类型 ${s.problem_ok}/${s.total}`)
  } catch (error) {
    showError(error)
  } finally {
    running.value = false
  }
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
          用固定用例跑「分类器 → 规则表」，查看问题类型与诉求动作的命中情况。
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
        <span>问题类型命中</span>
        <strong>{{ result.summary.problem_ok }} / {{ result.summary.total }}</strong>
        <small>{{ (result.summary.problem_accuracy * 100).toFixed(1) }}%</small>
      </div>
      <div class="summary-item">
        <span>诉求动作命中</span>
        <strong>{{ result.summary.action_ok }} / {{ result.summary.total }}</strong>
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
      <div class="summary-item summary-item--wide">
        <span>工单类型分布</span>
        <div class="type-dist">
          <em v-for="(count, key) in result.summary.ticket_type_counts" :key="key">
            {{ key }}：{{ count }}
          </em>
        </div>
      </div>
    </section>

    <section class="surface-card">
      <div class="table-head">
        <h2>用例明细</h2>
        <label class="only-failed">
          <el-checkbox v-model="onlyFailed" />
          只看未命中
        </label>
      </div>

      <el-table
        v-loading="loading || running"
        :data="result ? (onlyFailed ? result.items.filter((i) => !i.problem_ok || !i.action_ok) : result.items) : []"
        row-key="id"
        class="testset-table"
        empty-text="点击右上角「运行测试集」开始"
      >
        <el-table-column label="编号" width="80" prop="id" />
        <el-table-column label="问题描述" min-width="220">
          <template #default="{ row }">
            <span class="testset-text">{{ row.text }}</span>
          </template>
        </el-table-column>
        <el-table-column label="订单阶段" width="110" prop="phase" />
        <el-table-column label="类目" width="100" prop="category" />
        <el-table-column label="期望" min-width="140">
          <template #default="{ row }">
            {{ row.expected_problem_type }} / {{ row.expected_action }}
          </template>
        </el-table-column>
        <el-table-column label="模型判定" min-width="140">
          <template #default="{ row }">
            {{ row.pred_problem_type || '—' }} / {{ row.pred_action || '—' }}
          </template>
        </el-table-column>
        <el-table-column label="工单类型" width="130">
          <template #default="{ row }">
            {{ row.ticket_type || '—' }}
          </template>
        </el-table-column>
        <el-table-column label="转人工" width="80">
          <template #default="{ row }">
            {{ row.need_human ? '是' : '否' }}
          </template>
        </el-table-column>
        <el-table-column label="结果" width="110">
          <template #default="{ row }">
            <span v-if="row.error" class="bad">异常</span>
            <span v-else-if="row.problem_ok && row.action_ok" class="ok">✓ 命中</span>
            <span v-else class="bad">✗ 未命中</span>
          </template>
        </el-table-column>
        <el-table-column label="依据" width="160" prop="policy_ref" />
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

.summary-item--wide {
  flex-basis: 100%;
}

.type-dist {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.type-dist em {
  font-style: normal;
  padding: 2px 8px;
  border-radius: 6px;
  background: #f5f8ff;
  color: #3b5c9a;
  font-size: 12px;
}

.table-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 14px 18px 8px;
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

.ok {
  color: #2e8b57;
  font-weight: 600;
}

.bad {
  color: #c0392b;
  font-weight: 600;
}
</style>
