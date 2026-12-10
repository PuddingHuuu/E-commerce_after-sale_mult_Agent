<script setup lang="ts">
import { computed, ref } from 'vue'
import { Box } from '@element-plus/icons-vue'
import type { TicketExecution } from '@/types/api'
import { executionStatusLabels } from '@/utils/labels'
import { formatDateTime } from '@/utils/format'

const props = withDefaults(
  defineProps<{
    execution: TicketExecution
    submittingReturn?: boolean
  }>(),
  {
    submittingReturn: false,
  },
)

const isInTransit = computed(() => props.execution.execution_type === 'in_transit_refund')

const emit = defineEmits<{
  'submit-return': [carrier: string, tracking: string]
}>()

const returnCarrier = ref('')
const returnTracking = ref('')

function submitReturn(): void {
  emit('submit-return', returnCarrier.value, returnTracking.value)
}
</script>

<template>
  <section class="surface-card execution-card">
    <div class="section-heading">
      <div>
        <span class="section-icon"><el-icon><Box /></el-icon></span>
        <div>
          <p class="eyebrow">AFTER-SALE EXECUTION</p>
          <h2>售后执行</h2>
        </div>
      </div>
    </div>
    <p class="execution-status" :class="`is-${execution.status}`">
      当前状态：{{ executionStatusLabels[execution.status] || execution.status }}
    </p>
    <p v-if="execution.return_deadline && !isInTransit" class="execution-hint">
      请在 {{ formatDateTime(execution.return_deadline) }} 前寄回商品。
    </p>
    <p v-if="execution.return_tracking_no && !isInTransit" class="execution-hint">
      退回物流：{{ execution.return_carrier }} {{ execution.return_tracking_no }}
    </p>
    <p v-if="execution.failed_reason" class="execution-error">
      {{ execution.failed_reason }}
    </p>

    <template v-if="isInTransit">
      <p v-if="execution.status === 'awaiting_intercept'" class="execution-hint">
        已提交拦截申请，等待商家确认拦截结果。
      </p>
      <p v-else-if="execution.status === 'return_in_transit'" class="execution-hint">
        商家已拦截成功，货物退回中；商家确认收到退货后会自动退款。
      </p>
      <p v-else-if="execution.status === 'intercept_failed'" class="execution-hint">
        拦截未成功，请拒收包裹；包裹退回商家后将自动为您退款。
      </p>
      <p v-else-if="execution.status === 'pending_receipt'" class="execution-hint">
        等待商家确认收到退回商品。
      </p>
      <p v-else-if="execution.status === 'completed'" class="execution-hint">
        已收到退货，退款已完成。
      </p>
    </template>
    <template v-else>
      <div v-if="execution.status === 'awaiting_return'" class="return-form">
        <el-input v-model="returnCarrier" placeholder="物流公司，如顺丰" />
        <el-input v-model="returnTracking" placeholder="退回物流单号" />
        <el-button type="primary" :loading="submittingReturn" @click="submitReturn">
          提交退回物流
        </el-button>
      </div>
      <p v-else-if="execution.status === 'return_in_transit'" class="execution-hint">
        已提交退回物流，等待平台确认收货。
      </p>
      <p v-else-if="execution.status === 'completed'" class="execution-hint">
        执行已完成，订单结果已更新。
      </p>
    </template>
  </section>
</template>

<style scoped>
.execution-card {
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

.section-heading h2 {
  margin-top: 2px;
  color: #3f3f46;
  font-size: 14px;
  font-weight: 650;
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

.execution-status {
  margin: 4px 0 10px;
  color: #2f6fe4;
  font-weight: 600;
}

.execution-status.is-completed {
  color: #2c7a58;
}

.execution-status.is-failed {
  color: #b45454;
}

.execution-status.is-cancelled {
  color: #8b968f;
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
</style>
