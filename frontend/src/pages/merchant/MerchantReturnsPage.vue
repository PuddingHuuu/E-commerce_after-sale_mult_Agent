<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { Check, Clock, Close, ShoppingBag } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { MerchantReturnExecution } from '@/types/api'
import { merchantApi } from '@/api/merchant'
import { showError } from '@/api/http'
import { usePolling } from '@/composables/usePolling'
import { formatAmount, formatDateTime } from '@/utils/format'
import StatusTag from '@/components/common/StatusTag.vue'
import EmptyState from '@/components/common/EmptyState.vue'

type FilterKey = 'all' | 'awaiting_intercept' | 'return_in_transit' | 'intercept_failed' | 'completed'

const returns = ref<MerchantReturnExecution[]>([])
const loading = ref(true)
const activeFilter = ref<FilterKey>('all')
const submittingId = ref<number | null>(null)
const polling = usePolling(() => loadReturns(true), 5000)

const counts = computed(() => {
  const result: Record<string, number> = {
    all: returns.value.length,
    awaiting_intercept: 0,
    return_in_transit: 0,
    intercept_failed: 0,
    completed: 0,
  }
  for (const item of returns.value) {
    if (item.status in result) result[item.status] += 1
  }
  return result
})

const filters = computed(() => [
  { key: 'all' as const, label: '全部', value: counts.value.all },
  { key: 'awaiting_intercept' as const, label: '待拦截', value: counts.value.awaiting_intercept },
  { key: 'return_in_transit' as const, label: '退货运输中', value: counts.value.return_in_transit },
  { key: 'intercept_failed' as const, label: '拦截失败', value: counts.value.intercept_failed },
  { key: 'completed' as const, label: '已完成', value: counts.value.completed },
])

const filtered = computed(() => {
  if (activeFilter.value === 'all') return returns.value
  return returns.value.filter((item) => item.status === activeFilter.value)
})

function itemsText(item: MerchantReturnExecution): string {
  return item.items
    .map((row) => `${row.product_name}${row.sku_spec ? `（${row.sku_spec}）` : ''} ×${row.quantity}`)
    .join('、')
}

async function loadReturns(silent = false): Promise<void> {
  if (!silent) loading.value = true
  try {
    returns.value = await merchantApi.listReturnExecutions()
  } catch (error) {
    if (!silent) showError(error)
  } finally {
    loading.value = false
  }
}

async function markIntercepted(item: MerchantReturnExecution): Promise<void> {
  try {
    await ElMessageBox.confirm('确认已成功拦截快递？确认后等待买家拒收/包裹退回。', '拦截成功', {
      confirmButtonText: '确认已拦截',
      cancelButtonText: '取消',
      type: 'success',
    })
  } catch {
    return
  }
  submittingId.value = item.id
  try {
    await merchantApi.interceptReturnExecution(item.id, { success: true })
    ElMessage.success('已标记拦截成功')
    await loadReturns(true)
  } catch (error) {
    showError(error)
  } finally {
    submittingId.value = null
  }
}

async function markInterceptFailed(item: MerchantReturnExecution): Promise<void> {
  let note = ''
  try {
    const result = await ElMessageBox.prompt(
      '拦截失败后买家会看到“请拒收包裹”的提示，包裹退回后可继续确认收货。',
      '标记拦截失败',
      {
        confirmButtonText: '确认失败',
        cancelButtonText: '取消',
        inputPlaceholder: '拦截失败原因（选填）',
        inputType: 'textarea',
      },
    )
    note = result.value || ''
  } catch {
    return
  }
  submittingId.value = item.id
  try {
    await merchantApi.interceptReturnExecution(item.id, { success: false, note: note || null })
    ElMessage.success('已标记拦截失败，买家将看到拒收提示')
    await loadReturns(true)
  } catch (error) {
    showError(error)
  } finally {
    submittingId.value = null
  }
}

async function confirmReceipt(item: MerchantReturnExecution): Promise<void> {
  try {
    await ElMessageBox.confirm(
      `确认已收到退回商品？确认后系统将自动退款 ${
        item.planned_refund_amount ? formatAmount(item.planned_refund_amount) : ''
      }。`,
      '确认收货并退款',
      {
        confirmButtonText: '确认收货并退款',
        cancelButtonText: '取消',
        type: 'warning',
      },
    )
  } catch {
    return
  }
  submittingId.value = item.id
  try {
    await merchantApi.confirmReturnExecutionReceipt(item.id, { received: true })
    ElMessage.success('已确认收货，退款已完成')
    await loadReturns(true)
  } catch (error) {
    showError(error)
  } finally {
    submittingId.value = null
  }
}

onMounted(async () => {
  await loadReturns()
  polling.start()
})
</script>

<template>
  <div class="merchant-page">
    <header class="merchant-page-head">
      <div>
        <p class="eyebrow">MERCHANT RETURNS</p>
        <h1>退货处理</h1>
        <p>
          在途退货退款会先由商家拦截快递；拦截成功或买家拒收后，包裹退回商家。
          确认收到退货后系统会自动退款。
        </p>
      </div>
      <div class="merchant-badge">
        <span><el-icon><ShoppingBag /></el-icon></span>
        <div>
          <strong>{{ counts.awaiting_intercept }}</strong>
          <small>个待拦截</small>
        </div>
      </div>
    </header>

    <section class="return-toolbar">
      <div class="filter-chips">
        <button
          v-for="item in filters"
          :key="item.key"
          type="button"
          class="filter-chip"
          :class="{ 'is-active': activeFilter === item.key }"
          @click="activeFilter = item.key"
        >
          {{ item.label }}
          <em>{{ item.value }}</em>
        </button>
      </div>
      <span class="sync-hint"><i /> 每 5 秒自动刷新</span>
    </section>

    <section v-loading="loading" class="return-list">
      <EmptyState
        v-if="!loading && filtered.length === 0"
        title="暂无退货处理任务"
        description="买家对在途订单申请退货退款后会出现在这里。"
      />

      <article v-for="item in filtered" :key="item.id" class="return-card">
        <div class="card-head">
          <div>
            <h2>{{ itemsText(item) }}</h2>
            <p>{{ item.order_no }} · 售后单 {{ item.ticket_no }}</p>
          </div>
          <StatusTag kind="execution" :value="item.status" />
        </div>

        <div class="return-meta">
          <div>
            <small>计划退款</small>
            <strong>{{ item.planned_refund_amount ? formatAmount(item.planned_refund_amount) : '—' }}</strong>
          </div>
          <div>
            <small>原物流</small>
            <strong>
              {{ item.logistics_company || '—' }}
              {{ item.tracking_no || '' }}
            </strong>
          </div>
          <div>
            <small>申请时间</small>
            <strong>{{ formatDateTime(item.requested_at) }}</strong>
          </div>
        </div>

        <p v-if="item.buyer_note" class="note-line">买家备注：{{ item.buyer_note }}</p>
        <p v-if="item.failed_reason" class="note-line is-error">失败原因：{{ item.failed_reason }}</p>

        <div class="card-foot">
          <span class="deadline">
            <el-icon><Clock /></el-icon>
            {{ item.status === 'awaiting_intercept' ? '等待拦截结果' : '按退货状态继续处理' }}
          </span>
          <div class="card-actions">
            <template v-if="item.status === 'awaiting_intercept'">
              <el-button
                size="small"
                :icon="Close"
                :loading="submittingId === item.id"
                @click="markInterceptFailed(item)"
              >
                拦截失败
              </el-button>
              <el-button
                size="small"
                type="primary"
                :icon="Check"
                :loading="submittingId === item.id"
                @click="markIntercepted(item)"
              >
                拦截成功
              </el-button>
            </template>
            <el-button
              v-else-if="['return_in_transit', 'intercept_failed', 'pending_receipt'].includes(item.status)"
              size="small"
              type="primary"
              :icon="Check"
              :loading="submittingId === item.id"
              @click="confirmReceipt(item)"
            >
              确认收到退货并退款
            </el-button>
          </div>
        </div>
      </article>
    </section>
  </div>
</template>

<style scoped>
.merchant-page {
  height: 100%;
}

.merchant-page-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 24px;
  margin-bottom: 18px;
}

.merchant-page-head h1 {
  margin-top: 4px;
  color: #2f3d34;
  font-size: 27px;
  font-weight: 750;
  letter-spacing: -0.03em;
}

.merchant-page-head p:last-child {
  max-width: 760px;
  margin-top: 8px;
  color: #8b9c90;
  font-size: 14px;
  line-height: 1.7;
}

.merchant-badge {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 8px 12px;
  border: 1px solid #dce7df;
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.72);
}

.merchant-badge > span {
  display: grid;
  place-items: center;
  width: 29px;
  height: 29px;
  border-radius: 8px;
  color: #66816d;
  background: #eef5ef;
  font-size: 14px;
}

.merchant-badge > div {
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.merchant-badge strong {
  color: #3f5147;
  font-family: 'DIN Alternate', 'Bahnschrift', sans-serif;
  font-size: 17px;
  line-height: 1;
}

.merchant-badge small {
  color: #8b9c90;
  font-size: 11px;
}

.return-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 13px;
}

.filter-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
}

.filter-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 34px;
  padding: 0 13px;
  border: 1px solid #dce7df;
  border-radius: 9px;
  color: #66816d;
  background: rgba(255, 255, 255, 0.72);
  font-size: 13px;
  cursor: pointer;
}

.filter-chip em {
  display: grid;
  place-items: center;
  min-width: 20px;
  height: 20px;
  padding: 0 5px;
  border-radius: 6px;
  color: #8b9c90;
  background: #f1f6f2;
  font-size: 11px;
  font-style: normal;
}

.filter-chip.is-active {
  border-color: #b9d2c0;
  color: #3f5a47;
  background: #eef5ef;
}

.filter-chip.is-active em {
  color: #fff;
  background: #7d9b84;
}

.sync-hint {
  display: flex;
  align-items: center;
  gap: 5px;
  color: #9aa79d;
  font-size: 11px;
}

.sync-hint i {
  width: 4px;
  height: 4px;
  border-radius: 50%;
  background: #15b87b;
}

.return-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-height: 240px;
}

.return-card {
  padding: 17px 19px;
  border: 1px solid #dce7df;
  border-radius: 14px;
  background: #fff;
  box-shadow: 0 8px 26px rgba(92, 116, 99, 0.05);
}

.card-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.card-head h2 {
  color: #33463a;
  font-size: 15px;
  font-weight: 650;
  line-height: 1.6;
}

.card-head p {
  margin-top: 4px;
  color: #93a096;
  font-size: 12px;
}

.return-meta {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
  margin-top: 14px;
  padding: 12px 14px;
  border-radius: 10px;
  background: #f8fbf9;
}

.return-meta > div {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.return-meta small {
  color: #9aa79d;
  font-size: 11px;
}

.return-meta strong {
  color: #45564a;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.6;
}

.note-line {
  margin-top: 10px;
  color: #7c8d80;
  font-size: 12px;
  line-height: 1.65;
}

.note-line.is-error {
  color: #b45454;
}

.card-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px dashed #e6eee8;
}

.deadline {
  display: flex;
  align-items: center;
  gap: 5px;
  color: #9aa79d;
  font-size: 11px;
}

.card-actions {
  display: flex;
  gap: 7px;
}

@media (max-width: 860px) {
  .merchant-page-head {
    align-items: flex-start;
    flex-direction: column;
    gap: 10px;
  }

  .merchant-badge {
    display: none;
  }

  .return-toolbar {
    align-items: flex-start;
    flex-direction: column;
  }

  .return-meta {
    grid-template-columns: 1fr;
  }
}
</style>
