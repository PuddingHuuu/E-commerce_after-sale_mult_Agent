<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { Box, MagicStick, Plus } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import type { Order, Ticket } from '@/types/api'
import { buyerApi } from '@/api/buyer'
import { showError } from '@/api/http'
import { afterSaleEligibleStatuses } from '@/utils/labels'
import { formatAmount } from '@/utils/format'
import StatusTag from '@/components/common/StatusTag.vue'

const props = defineProps<{
  modelValue: boolean
  initialOrderId?: number | null
  initialOrderItemIds?: number[]
}>()

const emit = defineEmits<{
  'update:modelValue': [value: boolean]
  created: [ticket: Ticket]
}>()

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})

const loadingOrders = ref(false)
const submitting = ref(false)
const hydrating = ref(false)
const orders = ref<Order[]>([])
const form = reactive({
  order_id: null as number | null,
  order_item_ids: [] as number[],
  item_quantities: {} as Record<number, number>,
  description: '',
  expected_resolution: '',
})

const eligibleOrders = computed(() =>
  orders.value.filter((order) => afterSaleEligibleStatuses.has(order.order_status)),
)
const selectedOrder = computed(() => orders.value.find((order) => order.id === form.order_id) ?? null)
const orderLocked = computed(() => props.initialOrderId != null)
const currentOrderEligible = computed(() =>
  selectedOrder.value ? afterSaleEligibleStatuses.has(selectedOrder.value.order_status) : false,
)
const canSubmit = computed(() => Boolean(selectedOrder.value && currentOrderEligible.value))
const selectedOrderItems = computed(() => selectedOrder.value?.items ?? [])
const selectableItems = computed(() =>
  selectedOrderItems.value.filter((item) => !isRefunded(item)),
)
const allSelected = computed(
  () =>
    selectableItems.value.length > 0 &&
    selectableItems.value.every(
      (item) =>
        form.order_item_ids.includes(item.id) &&
        selectedQuantity(item) >= maxQuantity(item),
    ),
)
const partiallySelected = computed(
  () => form.order_item_ids.length > 0 && !allSelected.value,
)
const selectedUnitCount = computed(() =>
  form.order_item_ids.reduce((total, itemId) => {
    const item = selectedOrderItems.value.find((entry) => entry.id === itemId)
    return total + (item ? selectedQuantity(item) : 0)
  }, 0),
)
const selectedEstimatedAmount = computed(() => {
  let total = 0
  for (const item of selectedOrderItems.value) {
    if (!form.order_item_ids.includes(item.id)) continue
    const totalQty = Number(item.quantity || 0)
    if (totalQty <= 0) continue
    total += (Number(item.pay_amount || 0) * selectedQuantity(item)) / totalQty
  }
  return total
})

function isRefunded(item: { refund_quantity: number; quantity: number }): boolean {
  return item.refund_quantity >= item.quantity
}

function maxQuantity(item: { refund_quantity: number; quantity: number }): number {
  return Math.max(0, Number(item.quantity || 0) - Number(item.refund_quantity || 0))
}

function selectedQuantity(item: { id: number; refund_quantity: number; quantity: number }): number {
  const max = maxQuantity(item)
  if (max <= 0) return 0
  const value = Number(form.item_quantities[item.id] ?? max)
  return Math.min(max, Math.max(1, Number.isFinite(value) ? value : max))
}

function isItemSelected(itemId: number): boolean {
  return form.order_item_ids.includes(itemId)
}

function orderOptionLabel(order: Order): string {
  return `${order.order_no} · ${order.items.length} 件商品`
}

function orderProductSummary(order: Order): string {
  return order.items.map((item) => item.product_name).join('、') || '订单商品'
}

function initialItemIdsFor(order: Order | null): number[] {
  if (!order) return []
  const selectable = order.items.filter((item) => !isRefunded(item))
  if (!selectable.length) return []
  if (props.initialOrderId === order.id && props.initialOrderItemIds?.length) {
    const wanted = new Set(props.initialOrderItemIds)
    const matched = selectable
      .filter((item) => wanted.has(item.id))
      .map((item) => item.id)
    if (matched.length) return matched
  }
  return selectable.map((item) => item.id)
}

function applyOrderItemSelection(order: Order | null): void {
  const ids = initialItemIdsFor(order)
  form.order_item_ids = ids
  const quantities: Record<number, number> = {}
  for (const item of order?.items ?? []) {
    if (ids.includes(item.id)) {
      quantities[item.id] = maxQuantity(item)
    }
  }
  form.item_quantities = quantities
}

function toggleAll(value: boolean | string | number): void {
  if (Boolean(value)) {
    form.order_item_ids = selectableItems.value.map((item) => item.id)
    const quantities: Record<number, number> = {}
    for (const item of selectableItems.value) {
      quantities[item.id] = maxQuantity(item)
    }
    form.item_quantities = quantities
  } else {
    form.order_item_ids = []
    form.item_quantities = {}
  }
}

function toggleItem(
  item: { id: number; refund_quantity: number; quantity: number },
  checked: boolean,
): void {
  if (isRefunded(item)) return
  if (checked) {
    if (!form.order_item_ids.includes(item.id)) {
      form.order_item_ids = [...form.order_item_ids, item.id]
    }
    form.item_quantities = {
      ...form.item_quantities,
      [item.id]: form.item_quantities[item.id] ?? maxQuantity(item),
    }
  } else {
    form.order_item_ids = form.order_item_ids.filter((id) => id !== item.id)
    const next = { ...form.item_quantities }
    delete next[item.id]
    form.item_quantities = next
  }
}

function updateQuantity(item: { id: number }, value: number | undefined): void {
  const quantity = Number(value ?? 1)
  if (!Number.isFinite(quantity) || quantity < 1) return
  form.item_quantities = {
    ...form.item_quantities,
    [item.id]: quantity,
  }
}

async function loadOrders(): Promise<void> {
  loadingOrders.value = true
  hydrating.value = true
  try {
    const page = await buyerApi.getOrders({ tab: 'all', page: 1, page_size: 50 })
    let loaded = page.items
    if (props.initialOrderId && !loaded.some((order) => order.id === props.initialOrderId)) {
      try {
        const order = await buyerApi.getOrder(props.initialOrderId)
        loaded = [order, ...loaded]
      } catch {
        // 订单不存在或无权访问时忽略，退回列表第一单
      }
    }
    orders.value = loaded
    if (orderLocked.value) {
      // 从订单/订单项进入时，关联订单固定为当前订单，不可切换。
      form.order_id = props.initialOrderId ?? null
    } else if (props.initialOrderId && eligibleOrders.value.some((order) => order.id === props.initialOrderId)) {
      form.order_id = props.initialOrderId
    } else if (!form.order_id || !eligibleOrders.value.some((order) => order.id === form.order_id)) {
      form.order_id = eligibleOrders.value[0]?.id ?? null
    }
    applyOrderItemSelection(selectedOrder.value)
  } catch (error) {
    showError(error)
  } finally {
    loadingOrders.value = false
    hydrating.value = false
  }
}

watch(
  () => props.modelValue,
  (open) => {
    if (!open) return
    form.description = ''
    form.expected_resolution = ''
    form.order_id = props.initialOrderId ?? null
    form.order_item_ids = []
    form.item_quantities = {}
    void loadOrders()
  },
)

watch(
  () => form.order_id,
  (value, previous) => {
    if (hydrating.value || value === previous) return
    applyOrderItemSelection(selectedOrder.value)
  },
)

async function submit(): Promise<void> {
  if (!form.order_id) {
    ElMessage.warning('请选择关联订单')
    return
  }
  if (!selectedOrder.value) {
    ElMessage.warning('未找到关联订单')
    return
  }
  if (!currentOrderEligible.value) {
    ElMessage.warning('当前订单状态暂不支持申请售后')
    return
  }
  if (!form.order_item_ids.length) {
    ElMessage.warning('请至少选择一个需要售后的商品')
    return
  }
  const items = form.order_item_ids
    .map((itemId) => selectedOrderItems.value.find((item) => item.id === itemId))
    .filter((item): item is NonNullable<typeof item> => Boolean(item))
    .map((item) => ({
      order_item_id: item.id,
      quantity: selectedQuantity(item),
    }))
  if (items.some((item) => item.quantity <= 0)) {
    ElMessage.warning('请检查所选商品的退货数量')
    return
  }
  if (items.some((item) => {
    const orderItem = selectedOrderItems.value.find((entry) => entry.id === item.order_item_id)
    return orderItem ? item.quantity > maxQuantity(orderItem) : true
  })) {
    ElMessage.warning('退货数量不能超过可退数量')
    return
  }
  if (form.description.trim().length < 2) {
    ElMessage.warning('请至少用 2 个字描述问题')
    return
  }
  submitting.value = true
  try {
    const ticket = await buyerApi.createTicket({
      order_id: form.order_id,
      order_item_ids: form.order_item_ids,
      items,
      description: form.description.trim(),
      expected_resolution: form.expected_resolution.trim() || null,
    })
    ElMessage.success('售后申请已提交，AI 正在处理')
    visible.value = false
    emit('created', ticket)
  } catch (error) {
    showError(error)
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <el-dialog
    v-model="visible"
    class="after-sale-dialog"
    width="620px"
    :close-on-click-modal="false"
    append-to-body
  >
    <template #header>
      <div class="dialog-head">
        <span class="dialog-head__icon"><el-icon><MagicStick /></el-icon></span>
        <div>
          <h2>申请售后</h2>
          <p>请提交完整问题信息，AI 会先核对订单并生成处理建议。</p>
        </div>
      </div>
    </template>

    <div class="dialog-tip">
      <span><el-icon><MagicStick /></el-icon></span>
      <p>
        AI 处理完成后，如果结果没有解决您的问题，可以在售后详情中点击「不满意，转人工」，
        之后才会开放人工聊天窗口。
      </p>
    </div>

    <el-form label-position="top" class="after-sale-form">
      <el-form-item label="关联订单" required>
        <div v-if="orderLocked" class="locked-order">
          <span class="order-option__icon"><el-icon><Box /></el-icon></span>
          <span class="order-option__copy">
            <strong>{{ selectedOrder?.order_no || `订单 #${form.order_id ?? '—'}` }}</strong>
            <small class="order-option__products">
              {{ selectedOrder ? orderProductSummary(selectedOrder) : '正在加载订单信息…' }}
            </small>
            <small v-if="selectedOrder">
              {{ selectedOrder.items.length }} 件商品 · {{ formatAmount(selectedOrder.payable_amount) }}
            </small>
          </span>
          <StatusTag v-if="selectedOrder" kind="order" :value="selectedOrder.order_status" />
        </div>
        <el-select
          v-else
          v-model="form.order_id"
          class="full-width"
          popper-class="after-sale-order-popper"
          :loading="loadingOrders"
          filterable
          placeholder="请选择需要售后的订单"
        >
          <el-option
            v-for="order in eligibleOrders"
            :key="order.id"
            :value="order.id"
            :label="orderOptionLabel(order)"
          >
            <div class="order-option">
              <span class="order-option__icon"><el-icon><Box /></el-icon></span>
              <span class="order-option__copy">
                <strong>{{ order.order_no }}</strong>
                <small class="order-option__products">{{ orderProductSummary(order) }}</small>
                <small>{{ order.items.length }} 件商品 · {{ formatAmount(order.payable_amount) }}</small>
              </span>
              <StatusTag kind="order" :value="order.order_status" />
            </div>
          </el-option>
        </el-select>
        <p v-if="orderLocked && !selectedOrder && !loadingOrders" class="warning">
          未找到当前订单信息，请返回订单页重试。
        </p>
        <p v-else-if="orderLocked && selectedOrder && !currentOrderEligible" class="warning">
          当前订单状态暂不支持申请售后。
        </p>
        <p v-else-if="!orderLocked && !loadingOrders && eligibleOrders.length === 0" class="warning">
          当前没有可申请售后的订单。
        </p>
        <p v-if="orderLocked" class="locked-order__hint">从订单进入时，关联订单固定为当前订单，不可更换。</p>
      </el-form-item>

      <el-form-item label="涉及商品" required>
        <div class="item-picker">
          <div class="item-picker__head">
            <el-checkbox
              :model-value="allSelected"
              :indeterminate="partiallySelected"
              :disabled="selectableItems.length === 0"
              @change="toggleAll"
            >
              全选
            </el-checkbox>
            <span>仅可选择当前订单中的商品</span>
          </div>
          <div class="item-picker__list">
            <div
              v-for="item in selectedOrderItems"
              :key="item.id"
              class="item-picker__row"
              :class="{ 'is-selected': isItemSelected(item.id), 'is-refunded': isRefunded(item) }"
            >
              <el-checkbox
                :model-value="isItemSelected(item.id)"
                :disabled="isRefunded(item)"
                @change="(value: string | number | boolean) => toggleItem(item, Boolean(value))"
              />
              <div class="item-picker__main">
                <div class="item-picker__title">
                  <span class="item-picker__name">{{ item.product_name }}</span>
                  <span class="item-picker__spec">{{ item.sku_spec || '默认规格' }}</span>
                </div>
                <div class="item-picker__meta">
                  <span>共 {{ item.quantity }} 件</span>
                  <span>可退 {{ maxQuantity(item) }} 件</span>
                  <span>{{ formatAmount(item.pay_amount) }}</span>
                </div>
              </div>
              <div v-if="isItemSelected(item.id)" class="item-picker__qty">
                <span>本次退</span>
                <el-input-number
                  :model-value="selectedQuantity(item)"
                  :min="1"
                  :max="maxQuantity(item)"
                  :step="1"
                  step-strictly
                  size="small"
                  controls-position="right"
                  @change="(value: number | undefined) => updateQuantity(item, value)"
                />
                <span>件</span>
              </div>
              <span v-if="isRefunded(item)" class="item-picker__refunded">已退款</span>
            </div>
          </div>
          <p v-if="!selectedOrder" class="warning">请先选择关联订单。</p>
          <p v-else-if="selectedOrderItems.length === 0" class="warning">当前订单暂无商品。</p>
          <p v-else-if="selectableItems.length === 0" class="warning">当前订单商品均已退款。</p>
        </div>
      </el-form-item>

      <el-form-item label="问题描述" required>
        <el-input
          v-model="form.description"
          type="textarea"
          :rows="5"
          maxlength="1200"
          show-word-limit
          placeholder="请描述商品问题、发生时间、当前状态和期望的处理方式，至少 2 个字；换货请写明希望更换的颜色/尺码/型号"
        />
      </el-form-item>

      <!-- 该字段暂未参与决策，先隐藏，保留代码以便后续启用 -->
      <el-form-item v-if="false" label="期望处理方式（选填）">
        <el-input
          v-model="form.expected_resolution"
          maxlength="200"
          placeholder="例如：退货退款、换货、维修"
        />
      </el-form-item>
    </el-form>

    <p v-if="selectedOrder" class="spec-hint">
      换货或改规格请在问题描述中写明希望更换的颜色、尺码或型号，便于系统核实商品规格。
    </p>

    <p v-if="selectedOrder" class="selected-note">
      当前选择：{{ selectedOrder.order_no }} · 已选 {{ form.order_item_ids.length }} 个商品项，共
      {{ selectedUnitCount }} 件 · 预计商品金额 {{ formatAmount(selectedEstimatedAmount) }}
    </p>

    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button
        type="primary"
        :loading="submitting"
        :disabled="!canSubmit"
        :icon="Plus"
        @click="submit"
      >
        提交售后申请
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.dialog-head {
  display: flex;
  align-items: flex-start;
  gap: 11px;
}

.dialog-head__icon {
  display: grid;
  place-items: center;
  flex: 0 0 44px;
  width: 44px;
  height: 44px;
  border-radius: 12px;
  color: #a8755f;
  background: #f7f1ec;
  font-size: 20px;
}

.dialog-head h2 {
  color: #2e2e34;
  font-size: 18px;
  font-weight: 700;
}

.dialog-head p {
  margin-top: 4px;
  color: #9b9ba4;
  font-size: 12px;
}

.dialog-tip {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  margin-bottom: 16px;
  padding: 12px 13px;
  border: 1px solid #ead9cf;
  border-radius: 9px;
  color: #7c675c;
  background: #faf6f2;
}

.dialog-tip > span {
  margin-top: 1px;
  color: #a8755f;
}

.dialog-tip p {
  font-size: 13px;
  line-height: 1.75;
}

.after-sale-form :deep(.el-form-item__label) {
  padding-bottom: 6px;
  color: #6f6f78;
  font-size: 13px;
}

.after-sale-form :deep(.el-input__wrapper),
.after-sale-form :deep(.el-select__wrapper) {
  min-height: 38px;
  border-radius: 8px;
}

.after-sale-form :deep(.el-select__wrapper),
.after-sale-form :deep(.el-input__inner) {
  font-size: 13px;
}

.after-sale-form :deep(.el-form-item) {
  margin-bottom: 15px;
}

.full-width {
  width: 100%;
}

.order-option {
  display: flex;
  align-items: center;
  gap: 9px;
  min-height: 44px;
  padding: 6px 0;
}

:global(.after-sale-order-popper .el-select-dropdown__item) {
  height: auto;
  min-height: 56px;
  padding: 6px 12px;
  line-height: 1.4;
}

:global(.after-sale-order-popper .el-select-dropdown__wrap) {
  max-height: 340px;
}

:global(.after-sale-order-popper .order-option) {
  display: flex;
  align-items: center;
  gap: 9px;
  padding: 2px 0;
}

:global(.after-sale-order-popper .order-option__copy) {
  display: flex;
  flex-direction: column;
  gap: 2px;
  flex: 1;
  min-width: 0;
}

:global(.after-sale-order-popper .order-option__copy strong) {
  overflow: hidden;
  color: #4f4742;
  font-size: 13px;
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}

:global(.after-sale-order-popper .order-option__copy small) {
  overflow: hidden;
  color: #9a9089;
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

:global(.after-sale-order-popper .order-option .status-tag) {
  flex: 0 0 auto;
  height: 22px;
  font-size: 11px;
}

.order-option__icon {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  border-radius: 7px;
  color: #a8755f;
  background: #f7f1ec;
  font-size: 14px;
}

.order-option__copy {
  display: flex;
  flex-direction: column;
  gap: 1px;
  flex: 1;
  min-width: 0;
}

.order-option__copy strong {
  overflow: hidden;
  color: #505058;
  font-size: 12px;
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.order-option__copy small {
  color: #a4a4ac;
  font-size: 11px;
}

.warning {
  margin-top: 5px;
  color: #c2861a;
  font-size: 12px;
}

.spec-hint {
  margin-top: 5px;
  color: #a4a4ac;
  font-size: 11px;
  line-height: 1.5;
}

.locked-order {
  display: flex;
  align-items: center;
  gap: 9px;
  width: 100%;
  padding: 8px 12px;
  border: 1px solid #ececf1;
  border-radius: 8px;
  background: #fbfbfc;
}

.locked-order .order-option__products {
  color: #7c7c86;
}

.locked-order__hint {
  margin-top: 5px;
  color: #a4a4ac;
  font-size: 11px;
}

.item-picker {
  width: 100%;
  padding: 8px 12px;
  border: 1px solid #ececf1;
  border-radius: 9px;
  background: #fbfbfc;
}

.item-picker__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 6px;
  border-bottom: 1px dashed #ececf1;
}

.item-picker__head > span {
  color: #a4a4ac;
  font-size: 11px;
}

.item-picker__list {
  display: flex;
  flex-direction: column;
  gap: 2px;
  max-height: 220px;
  padding-top: 4px;
  overflow-y: auto;
}

.item-picker__row {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 8px 4px;
  border-radius: 8px;
  transition: background 0.2s ease;
}

.item-picker__row.is-selected {
  background: #fff9f4;
}

.item-picker__row.is-refunded {
  opacity: 0.65;
}

.item-picker__row > :deep(.el-checkbox) {
  flex: none;
  height: auto;
  margin-right: 0;
}

.item-picker__main {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.item-picker__title {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 8px;
  min-width: 0;
}

.item-picker__name {
  color: #505058;
  font-size: 12px;
  font-weight: 550;
}

.item-picker__spec {
  color: #a4a4ac;
  font-size: 11px;
}

.item-picker__meta {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 10px;
  color: #8a8a93;
  font-size: 11px;
}

.item-picker__qty {
  display: flex;
  flex: none;
  align-items: center;
  gap: 5px;
  color: #8a8a93;
  font-size: 11px;
  white-space: nowrap;
}

.item-picker__qty :deep(.el-input-number) {
  width: 84px;
}

.item-picker__refunded {
  flex: none;
  color: #b07d62;
  font-size: 11px;
}

:global(.after-sale-order-popper .order-option__products) {
  color: #8b8b94;
}

.selected-note {
  padding: 8px 10px;
  border-radius: 7px;
  color: #9c9ca5;
  background: #f8f8fa;
  font-size: 12px;
}

:global(.after-sale-dialog .el-dialog__footer .el-button) {
  height: 36px;
  padding: 0 18px;
  border-radius: 8px;
  font-size: 13px;
}

@media (max-width: 620px) {
  .dialog-tip {
    margin-top: 4px;
  }
}
</style>
