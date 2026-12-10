<script setup lang="ts">
import { Box } from '@element-plus/icons-vue'
import type { MerchantConfirmation } from '@/types/api'
import { formatDateTime } from '@/utils/format'
import StatusTag from '@/components/common/StatusTag.vue'

withDefaults(
  defineProps<{
    confirmation: MerchantConfirmation
    targetSpec?: string | null
    targetAddress?: string | null
  }>(),
  {
    targetSpec: null,
    targetAddress: null,
  },
)
</script>

<template>
  <section class="surface-card merchant-confirmation-card">
    <div class="section-heading">
      <div>
        <span class="section-icon"><el-icon><Box /></el-icon></span>
        <div>
          <p class="eyebrow">MERCHANT CONFIRMATION</p>
          <h2>商家确认</h2>
        </div>
      </div>
      <StatusTag kind="merchant_confirmation" :value="confirmation.status" />
    </div>

    <dl class="issue-detail">
      <template v-if="confirmation.change_type === 'address'">
        <div class="is-full">
          <dt>当前收货信息</dt>
          <dd>{{ confirmation.current_address || '—' }}</dd>
        </div>
        <div class="is-full">
          <dt>{{ confirmation.accepted_address ? '确认新地址' : '申请新地址' }}</dt>
          <dd>
            {{
              confirmation.accepted_address ||
              confirmation.requested_address ||
              targetAddress ||
              '未填写'
            }}
          </dd>
        </div>
      </template>
      <template v-else>
        <div>
          <dt>当前规格</dt>
          <dd>{{ confirmation.current_spec || '默认规格' }}</dd>
        </div>
        <div>
          <dt>{{ confirmation.accepted_spec ? '确认规格' : '申请规格' }}</dt>
          <dd>
            {{
              confirmation.accepted_spec ||
              confirmation.requested_spec ||
              targetSpec ||
              '未填写'
            }}
          </dd>
        </div>
      </template>
      <div v-if="confirmation.buyer_note">
        <dt>买家备注</dt>
        <dd>{{ confirmation.buyer_note }}</dd>
      </div>
      <div v-if="confirmation.merchant_note">
        <dt>商家备注</dt>
        <dd>{{ confirmation.merchant_note }}</dd>
      </div>
      <div v-if="confirmation.responded_at">
        <dt>商家响应</dt>
        <dd>{{ formatDateTime(confirmation.responded_at) }}</dd>
      </div>
    </dl>

    <p v-if="confirmation.status === 'pending'" class="execution-hint">
      商家确认时限：{{ confirmation.expires_at ? formatDateTime(confirmation.expires_at) : '—' }}。
      <template v-if="confirmation.change_type === 'address'">
        确认后系统会自动更新订单收货地址，无需您再操作。
      </template>
      <template v-else>
        确认后系统会自动修改订单商品规格，无需您再操作。
      </template>
    </p>
    <p v-else-if="confirmation.status === 'accepted'" class="execution-hint">
      <template v-if="confirmation.change_type === 'address'">
        商家已确认，订单将按新收货地址发货。
      </template>
      <template v-else>
        商家已确认，订单将按新规格继续发货。
      </template>
    </p>
    <p v-else-if="confirmation.status === 'expired'" class="execution-hint">
      商家未在时限内确认，已转平台人工客服继续处理。
    </p>
  </section>
</template>

<style scoped>
.merchant-confirmation-card {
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

.issue-detail {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 14px 18px;
  margin: 14px 0 0;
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

.execution-hint {
  margin: 12px 0 0;
  color: #6b7280;
}
</style>
