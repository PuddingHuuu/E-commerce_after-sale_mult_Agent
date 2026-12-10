<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { Check, Clock, Close, ShoppingBag } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { MerchantConfirmationListItem } from '@/types/api'
import { merchantApi } from '@/api/merchant'
import { showError } from '@/api/http'
import { formatDateTime } from '@/utils/format'
import { merchantConfirmationStatusLabels } from '@/utils/labels'
import EmptyState from '@/components/common/EmptyState.vue'

type FilterKey = 'pending' | 'accepted' | 'rejected' | 'all'

const confirmations = ref<MerchantConfirmationListItem[]>([])
const loading = ref(true)
const activeFilter = ref<FilterKey>('pending')
const acceptDialogVisible = ref(false)
const activeConfirmation = ref<MerchantConfirmationListItem | null>(null)
const acceptedSpec = ref('')
const acceptedAddress = ref('')
const merchantNote = ref('')
const submitting = ref(false)
let timer: number | null = null

const statusCounts = computed(() => {
  const counts: Record<string, number> = { pending: 0, accepted: 0, rejected: 0 }
  for (const item of confirmations.value) {
    if (item.status in counts) counts[item.status] += 1
  }
  return counts
})

const filters = computed(() => [
  { key: 'pending' as const, label: '待确认', value: statusCounts.value.pending },
  { key: 'accepted' as const, label: '已确认', value: statusCounts.value.accepted },
  { key: 'rejected' as const, label: '已拒绝', value: statusCounts.value.rejected },
  { key: 'all' as const, label: '全部', value: confirmations.value.length },
])

const filtered = computed(() => {
  if (activeFilter.value === 'all') return confirmations.value
  return confirmations.value.filter((item) => item.status === activeFilter.value)
})

const acceptOptions = computed(() => activeConfirmation.value?.available_specs || [])

function optionDisabled(option: { price: string | null }): boolean {
  const current = activeConfirmation.value?.current_price
  return Boolean(current && option.price && option.price !== current)
}

function optionLabel(option: { spec: string | null; price: string | null }): string {
  const label = `${option.spec || '默认规格'} · ¥${option.price || '—'}`
  return optionDisabled(option) ? `${label}（有差价，需人工）` : label
}

function statusLabel(item: MerchantConfirmationListItem): string {
  return merchantConfirmationStatusLabels[item.status] || item.status
}

function deadlineText(item: MerchantConfirmationListItem): string {
  if (item.status !== 'pending') {
    const at = item.responded_at || item.created_at
    return `处理于 ${formatDateTime(at)}`
  }
  if (!item.expires_at) return '等待商家确认'
  const remaining = new Date(item.expires_at).getTime() - Date.now()
  if (remaining <= 0) return '确认已超时'
  const hours = Math.ceil(remaining / 3_600_000)
  return `${hours} 小时内确认 · ${formatDateTime(item.expires_at)}`
}

async function loadConfirmations(silent = false): Promise<void> {
  if (!silent) loading.value = true
  try {
    confirmations.value = await merchantApi.listConfirmations()
  } catch (error) {
    if (!silent) showError(error)
  } finally {
    loading.value = false
  }
}

function openAccept(item: MerchantConfirmationListItem): void {
  activeConfirmation.value = item
  const requested = (item.requested_spec || '').trim()
  acceptedSpec.value =
    item.change_type === 'address'
      ? ''
      : item.available_specs.some((option) => option.spec === requested)
        ? requested
        : ''
  acceptedAddress.value = item.change_type === 'address' ? item.requested_address || '' : ''
  merchantNote.value = ''
  acceptDialogVisible.value = true
}

function isAddressChange(item: MerchantConfirmationListItem | null): boolean {
  return item?.change_type === 'address'
}

async function submitAccept(): Promise<void> {
  if (!activeConfirmation.value || submitting.value) return
  const addressChange = isAddressChange(activeConfirmation.value)
  const spec = acceptedSpec.value.trim()
  const address = acceptedAddress.value.trim()
  if (addressChange && !address) {
    ElMessage.warning('请填写新的收货地址')
    return
  }
  if (!addressChange && !spec) {
    ElMessage.warning('请填写可以提供的商品规格')
    return
  }
  submitting.value = true
  try {
    if (addressChange) {
      await merchantApi.acceptConfirmation(activeConfirmation.value.id, {
        accepted_address: address,
        note: merchantNote.value.trim() || null,
      })
      ElMessage.success('已确认修改收货地址')
    } else {
      await merchantApi.acceptConfirmation(activeConfirmation.value.id, {
        accepted_spec: spec,
        note: merchantNote.value.trim() || null,
      })
      ElMessage.success('已确认换货，订单规格已更新')
    }
    acceptDialogVisible.value = false
    await loadConfirmations(true)
  } catch (error) {
    showError(error)
  } finally {
    submitting.value = false
  }
}

async function reject(item: MerchantConfirmationListItem): Promise<void> {
  let note = ''
  try {
    const result = await ElMessageBox.prompt('请填写拒绝原因，买家会在售后详情中看到。', '拒绝换货申请', {
      confirmButtonText: '确认拒绝',
      cancelButtonText: '取消',
      inputPlaceholder: '例如：该规格暂时缺货',
      inputType: 'textarea',
      customClass: 'merchant-message-box',
    })
    note = result.value || ''
  } catch {
    return
  }

  try {
    await merchantApi.rejectConfirmation(item.id, { note: note.trim() || null })
    ElMessage.success('已拒绝该确认请求')
    await loadConfirmations(true)
  } catch (error) {
    showError(error)
  }
}

onMounted(async () => {
  await loadConfirmations()
  timer = window.setInterval(() => void loadConfirmations(true), 5000)
})

onBeforeUnmount(() => {
  if (timer) window.clearInterval(timer)
})
</script>

<template>
  <div class="merchant-page">
    <header class="merchant-page-head">
      <div>
        <p class="eyebrow">MERCHANT CONFIRMATION</p>
        <h1>商家确认</h1>
        <p>
          未发货订单的换货/改规格申请会发送到这里。您只能看到订单商品与规格信息，
          确认后系统会自动修改订单，无需买家寄回商品。
        </p>
      </div>
      <div class="merchant-badge">
        <span><el-icon><ShoppingBag /></el-icon></span>
        <div>
          <strong>{{ statusCounts.pending }}</strong>
          <small>个待确认</small>
        </div>
      </div>
    </header>

    <section class="confirmation-toolbar">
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

    <section v-loading="loading" class="confirmation-list">
      <EmptyState
        v-if="!loading && filtered.length === 0"
        title="暂无待处理的确认请求"
        description="买家提交未发货订单的换货/改规格申请后会出现在这里。"
      />

      <article v-for="item in filtered" :key="item.id" class="confirmation-card">
        <div class="card-head">
          <div>
            <h2>{{ isAddressChange(item) ? '收货地址修改' : item.product_name || '订单商品' }}</h2>
            <p>
              {{ item.order_no || '关联订单' }}
              <template v-if="!isAddressChange(item)"> · ×{{ item.quantity ?? 1 }}</template>
            </p>
          </div>
          <span class="status-chip" :class="`is-${item.status}`">{{ statusLabel(item) }}</span>
        </div>

        <div v-if="isAddressChange(item)" class="address-row">
          <div>
            <small>当前收货信息</small>
            <strong>{{ item.current_address || '—' }}</strong>
          </div>
          <span class="spec-arrow">→</span>
          <div>
            <small>{{ item.accepted_address ? '确认新地址' : '申请新地址' }}</small>
            <strong>{{ item.accepted_address || item.requested_address || '未填写' }}</strong>
          </div>
        </div>
        <div v-else class="spec-row">
          <div>
            <small>当前规格</small>
            <strong>{{ item.current_spec || '默认规格' }}</strong>
          </div>
          <span class="spec-arrow">→</span>
          <div>
            <small>{{ item.accepted_spec ? '确认规格' : '申请规格' }}</small>
            <strong>{{ item.accepted_spec || item.requested_spec || '未填写' }}</strong>
          </div>
        </div>

        <p v-if="item.buyer_note" class="note-line is-buyer">买家备注：{{ item.buyer_note }}</p>
        <p v-if="item.merchant_note" class="note-line">商家备注：{{ item.merchant_note }}</p>

        <div class="card-foot">
          <span class="deadline"><el-icon><Clock /></el-icon>{{ deadlineText(item) }}</span>
          <div v-if="item.status === 'pending'" class="card-actions">
            <el-button size="small" :icon="Close" @click="reject(item)">拒绝</el-button>
            <el-button size="small" type="primary" :icon="Check" @click="openAccept(item)">
              {{ isAddressChange(item) ? '接受并改地址' : '接受并改规格' }}
            </el-button>
          </div>
        </div>
      </article>
    </section>

    <el-dialog
      v-model="acceptDialogVisible"
      :title="isAddressChange(activeConfirmation) ? '确认修改收货地址' : '确认换货规格'"
      width="480px"
      append-to-body
      class="accept-dialog"
    >
      <div v-if="activeConfirmation" class="accept-body">
        <p class="accept-product">
          <template v-if="isAddressChange(activeConfirmation)">
            {{ activeConfirmation.order_no }}
          </template>
          <template v-else>
            {{ activeConfirmation.product_name }} · {{ activeConfirmation.order_no }}
          </template>
        </p>
        <div v-if="isAddressChange(activeConfirmation)" class="accept-specs">
          <span>当前收货信息：{{ activeConfirmation.current_address || '—' }}</span>
          <span>买家申请：{{ activeConfirmation.requested_address || '未填写' }}</span>
        </div>
        <div v-else class="accept-specs">
          <span>当前：{{ activeConfirmation.current_spec || '默认规格' }}</span>
          <span>申请：{{ activeConfirmation.requested_spec || activeConfirmation.accepted_spec || '未填写' }}</span>
        </div>
        <el-form label-position="top">
          <el-form-item v-if="isAddressChange(activeConfirmation)" label="确认新的收货信息" required>
            <el-input
              v-model="acceptedAddress"
              type="textarea"
              :rows="3"
              maxlength="500"
              placeholder="省市区 + 详细地址，可包含收货人和电话"
            />
          </el-form-item>
          <el-form-item v-else label="您可以提供的规格" required>
            <el-select
              v-if="acceptOptions.length"
              v-model="acceptedSpec"
              class="full-width"
              filterable
              placeholder="请选择商品目录中的规格"
            >
              <el-option
                v-for="option in acceptOptions"
                :key="option.sku_id"
                :value="option.spec || ''"
                :label="optionLabel(option)"
                :disabled="optionDisabled(option)"
              />
            </el-select>
            <el-input
              v-else
              v-model="acceptedSpec"
              maxlength="200"
              placeholder="历史订单无商品目录，请手动填写规格"
            />
          </el-form-item>
          <el-form-item label="商家备注（选填）">
            <el-input
              v-model="merchantNote"
              type="textarea"
              :rows="2"
              maxlength="500"
              placeholder="例如：该颜色有现货，会按新规格发货"
            />
          </el-form-item>
        </el-form>
        <p class="accept-hint">
          <template v-if="isAddressChange(activeConfirmation)">
            确认后系统会将订单收货地址更新为以上地址，订单仍按原计划发货。
          </template>
          <template v-else>
            只能选择商品目录中的规格；同价规格可直接确认，有差价的规格需转平台人工处理。
          </template>
        </p>
      </div>
      <template #footer>
        <el-button @click="acceptDialogVisible = false">取消</el-button>
        <el-button
          type="primary"
          :loading="submitting"
          :disabled="
            isAddressChange(activeConfirmation)
              ? !acceptedAddress.trim()
              : !acceptedSpec.trim()
          "
          @click="submitAccept"
        >
          确认接受
        </el-button>
      </template>
    </el-dialog>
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
  max-width: 720px;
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

.confirmation-toolbar {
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
  transition:
    border-color 0.2s ease,
    background 0.2s ease;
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

.confirmation-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-height: 240px;
}

.confirmation-card {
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
  font-size: 16px;
  font-weight: 650;
}

.card-head p {
  margin-top: 4px;
  color: #93a096;
  font-size: 12px;
}

.status-chip {
  flex: 0 0 auto;
  padding: 4px 10px;
  border-radius: 999px;
  font-size: 11px;
}

.status-chip.is-pending {
  color: #987123;
  background: #fffaf0;
}

.status-chip.is-accepted {
  color: #2c7a58;
  background: #eef8f2;
}

.status-chip.is-rejected {
  color: #b45454;
  background: #fdf1f1;
}

.status-chip.is-cancelled,
.status-chip.is-expired {
  color: #8b968f;
  background: #f5f8f6;
}

.spec-row,
.address-row {
  display: flex;
  align-items: center;
  gap: 14px;
  margin-top: 14px;
  padding: 12px 14px;
  border-radius: 10px;
  background: #f8fbf9;
}

.spec-row > div,
.address-row > div {
  display: flex;
  flex-direction: column;
  gap: 3px;
  flex: 1;
  min-width: 0;
}

.spec-row small,
.address-row small {
  color: #9aa79d;
  font-size: 11px;
}

.spec-row strong,
.address-row strong {
  color: #45564a;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.6;
}

.spec-arrow {
  color: #a8baac;
  font-size: 15px;
}

.note-line {
  margin-top: 10px;
  color: #7c8d80;
  font-size: 12px;
  line-height: 1.65;
}

.note-line.is-buyer {
  color: #8d7c66;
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

.accept-product {
  color: #45564a;
  font-size: 14px;
  font-weight: 600;
}

.accept-specs {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin: 10px 0 16px;
  padding: 10px 12px;
  border-radius: 8px;
  background: #f8fbf9;
  color: #7c8d80;
  font-size: 12px;
}

.full-width {
  width: 100%;
}

.accept-hint {
  margin-top: 4px;
  color: #a0aa9f;
  font-size: 11px;
  line-height: 1.6;
}

@media (max-width: 860px) {
  .merchant-page-head {
    align-items: flex-start;
    flex-direction: column;
    gap: 10px;
  }

  .merchant-page-head h1 {
    font-size: 23px;
  }

  .merchant-badge {
    display: none;
  }

  .confirmation-toolbar {
    align-items: flex-start;
    flex-direction: column;
  }
}
</style>
