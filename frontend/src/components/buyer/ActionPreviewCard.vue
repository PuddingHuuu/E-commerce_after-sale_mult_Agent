<script setup lang="ts">
import type { ActionPreview } from '@/types/api'
import { formatAmount, formatDateTime } from '@/utils/format'

defineProps<{
  preview: ActionPreview
  loading?: boolean
}>()

defineEmits<{
  confirm: []
  back: []
}>()
</script>

<template>
  <section class="action-preview">
    <div class="preview-head">
      <div>
        <p class="eyebrow">STEP 2 · CONFIRM</p>
        <h3>确认执行方案</h3>
      </div>
      <span class="preview-chip">待确认</span>
    </div>

    <h4>{{ preview.title }}</h4>
    <p class="summary">{{ preview.summary }}</p>

    <div class="preview-meta">
      <div>
        <small>关联订单</small>
        <strong>{{ preview.order_no || '—' }}</strong>
      </div>
      <div>
        <small>预计退款</small>
        <strong>
          {{ preview.planned_refund_amount ? formatAmount(preview.planned_refund_amount) : '不涉及' }}
        </strong>
      </div>
    </div>

    <div v-if="preview.items.length" class="preview-items">
      <span v-for="(item, index) in preview.items" :key="index">
        {{ item.product_name }}{{ item.sku_spec ? `（${item.sku_spec}）` : '' }} ×{{ item.quantity }}
      </span>
    </div>

    <div class="preview-section">
      <strong>处理步骤</strong>
      <ol>
        <li v-for="(step, index) in preview.steps" :key="index">{{ step }}</li>
      </ol>
    </div>

    <div v-if="preview.warnings.length" class="preview-warnings">
      <strong>请确认以下信息</strong>
      <p v-for="(warning, index) in preview.warnings" :key="index">{{ warning }}</p>
    </div>

    <p v-if="preview.expires_at" class="preview-expiry">
      请在 {{ formatDateTime(preview.expires_at) }} 前确认，超时自动关闭。
    </p>

    <p class="preview-note">确认前不会修改订单；点击“确认执行”后系统才会处理。</p>

    <div class="preview-actions">
      <el-button @click="$emit('back')">返回重选</el-button>
      <el-button type="primary" :loading="loading" @click="$emit('confirm')">
        确认执行
      </el-button>
    </div>
  </section>
</template>

<style scoped>
.action-preview {
  margin-top: 14px;
  padding: 14px 15px;
  border: 1px solid #e7d8ce;
  border-radius: 11px;
  background: #fdfaf7;
}

.preview-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.preview-head h3 {
  margin-top: 2px;
  color: #3f3f46;
  font-size: 14px;
  font-weight: 700;
}

.preview-chip {
  padding: 3px 8px;
  border-radius: 999px;
  color: #99664f;
  background: #f7f1ec;
  font-size: 11px;
}

.preview-head + h4 {
  margin-top: 12px;
  color: #3f3f46;
  font-size: 14px;
  font-weight: 650;
}

.summary {
  margin-top: 5px;
  color: #7c7c86;
  font-size: 12px;
  line-height: 1.7;
}

.preview-meta {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
  margin-top: 12px;
  padding: 10px 12px;
  border-radius: 8px;
  background: #fff;
}

.preview-meta > div {
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.preview-meta small {
  color: #a4a4ac;
  font-size: 11px;
}

.preview-meta strong {
  color: #4d4d55;
  font-size: 13px;
  font-weight: 600;
}

.preview-items {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 10px;
}

.preview-items span {
  padding: 4px 8px;
  border-radius: 6px;
  color: #7c7c86;
  background: #fff;
  font-size: 12px;
}

.preview-section {
  margin-top: 12px;
}

.preview-section strong,
.preview-warnings strong {
  color: #5e5e66;
  font-size: 12px;
  font-weight: 650;
}

.preview-section ol {
  margin: 6px 0 0;
  padding-left: 20px;
  color: #777782;
  font-size: 12px;
  line-height: 1.9;
}

.preview-warnings {
  margin-top: 12px;
  padding: 10px 12px;
  border-radius: 8px;
  background: #fffaf0;
}

.preview-warnings p {
  margin-top: 4px;
  color: #987123;
  font-size: 12px;
  line-height: 1.7;
}

.preview-expiry {
  margin-top: 10px;
  color: #a17c5f;
  font-size: 11px;
}

.preview-note {
  margin-top: 10px;
  color: #8b8b93;
  font-size: 12px;
  line-height: 1.6;
}

.preview-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 14px;
}
</style>
