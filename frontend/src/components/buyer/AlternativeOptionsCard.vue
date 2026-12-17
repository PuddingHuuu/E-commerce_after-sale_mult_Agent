<script setup lang="ts">
import { computed } from 'vue'
import type { ProposedActionOption } from '@/types/api'
import { formatDateTime } from '@/utils/format'

const props = withDefaults(
  defineProps<{
    options: ProposedActionOption[]
    loadingKey?: string | null
    expiresAt?: string | null
  }>(),
  {
    loadingKey: null,
    expiresAt: null,
  },
)

defineEmits<{
  choose: [key: string]
}>()

const orderedOptions = computed(() =>
  [...props.options].sort(
    (a, b) => Number(Boolean(b.recommended)) - Number(Boolean(a.recommended)),
  ),
)

function kindLabel(option: ProposedActionOption): string {
  if (option.kind === 'guidance') return '操作指引'
  if (option.kind === 'human') return '人工服务'
  return '可执行'
}

function actionText(option: ProposedActionOption): string {
  if (option.kind === 'guidance') return '查看指引'
  if (option.kind === 'human') return '转人工客服'
  return '选择并查看'
}
</script>

<template>
  <section class="alternative-options">
    <div class="options-head">
      <div>
        <p class="eyebrow">STEP 1 · CHOOSE</p>
        <h3>请选择处理方式</h3>
      </div>
      <span class="options-count">{{ options.length }} 个可选方案</span>
    </div>
    <p class="options-subtitle">
      选择后会先展示方案详情、预计退款和处理步骤；确认后才会执行。
    </p>
    <p v-if="expiresAt" class="expiry-hint">
      请在 {{ formatDateTime(expiresAt) }} 前完成选择，超时自动关闭。
    </p>

    <div class="options-grid">
      <article
        v-for="option in orderedOptions"
        :key="option.key"
        class="option-card"
        :class="[`kind-${option.kind}`, { 'is-recommended': option.recommended }]"
      >
        <div class="option-head">
          <div class="option-title">
            <strong>{{ option.label }}</strong>
            <span v-if="option.recommended" class="recommend-chip">推荐</span>
          </div>
          <span class="kind-chip">{{ kindLabel(option) }}</span>
        </div>
        <p class="option-desc">{{ option.description }}</p>
        <div class="option-foot">
          <el-button
            size="small"
            :type="option.recommended ? 'primary' : 'default'"
            :loading="loadingKey === option.key"
            :disabled="Boolean(loadingKey) && loadingKey !== option.key"
            @click="$emit('choose', option.key)"
          >
            {{ actionText(option) }}
          </el-button>
        </div>
      </article>
    </div>
  </section>
</template>

<style scoped>
.alternative-options {
  margin-top: 16px;
  padding-top: 16px;
  border-top: 1px dashed #ebe2d9;
}

.options-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.options-head .eyebrow {
  margin: 0;
  color: #b08970;
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.12em;
}

.options-head h3 {
  margin: 3px 0 0;
  color: #3f3f46;
  font-size: 15px;
  font-weight: 700;
}

.options-count {
  flex: none;
  padding: 3px 9px;
  border-radius: 999px;
  color: #8b7565;
  background: #f4eee8;
  font-size: 11px;
  white-space: nowrap;
}

.options-subtitle {
  margin: 6px 0 0;
  color: #8b8b93;
  font-size: 12px;
  line-height: 1.7;
}

.expiry-hint {
  margin: 8px 0 0;
  color: #a17c5f;
  font-size: 11px;
}

.options-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-top: 14px;
}

.option-card {
  display: flex;
  flex-direction: column;
  padding: 14px;
  border: 1px solid #e9e4de;
  border-radius: 12px;
  background: #fff;
  transition:
    border-color 0.2s ease,
    box-shadow 0.2s ease,
    transform 0.2s ease;
}

.option-card:hover {
  border-color: #d8c7b9;
  box-shadow: 0 6px 18px rgba(120, 90, 60, 0.08);
  transform: translateY(-1px);
}

.option-card.is-recommended {
  border-color: #d8b69d;
  background: #fffaf5;
  box-shadow: 0 4px 14px rgba(160, 105, 70, 0.08);
}

.option-card.kind-guidance {
  background: #fbfdff;
}

.option-card.kind-human {
  background: #fbfbfc;
}

.option-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}

.option-title {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.option-title strong {
  color: #3f3f46;
  font-size: 14px;
  font-weight: 700;
  line-height: 1.5;
}

.recommend-chip {
  padding: 2px 7px;
  border-radius: 999px;
  color: #99664f;
  background: #f4e7de;
  font-size: 11px;
  font-weight: 600;
}

.kind-chip {
  flex: none;
  padding: 2px 7px;
  border: 1px solid transparent;
  border-radius: 6px;
  font-size: 11px;
  line-height: 1.6;
  white-space: nowrap;
}

.kind-execute .kind-chip {
  color: #99664f;
  background: #faf3ed;
  border-color: #efdfd3;
}

.kind-guidance .kind-chip {
  color: #4f6f8f;
  background: #f1f6fb;
  border-color: #dce8f3;
}

.kind-human .kind-chip {
  color: #6b7280;
  background: #f3f4f6;
  border-color: #e5e7eb;
}

.option-desc {
  flex: 1;
  margin: 8px 0 14px;
  color: #6f6f79;
  font-size: 12.5px;
  line-height: 1.75;
}

.option-foot {
  display: flex;
  justify-content: flex-end;
}

.option-card :deep(.el-button) {
  height: 32px;
  padding: 0 14px;
  border-radius: 8px;
  font-size: 12px;
}

@media (max-width: 720px) {
  .options-grid {
    grid-template-columns: 1fr;
  }
}
</style>
