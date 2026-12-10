<script setup lang="ts">
import type { ProposedActionOption } from '@/types/api'
import { formatDateTime } from '@/utils/format'

withDefaults(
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

function actionText(option: ProposedActionOption): string {
  if (option.kind === 'guidance') return '选择此指引'
  if (option.kind === 'human') return '转人工客服'
  return '选择此方案'
}
</script>

<template>
  <div class="alternative-options">
    <p v-if="expiresAt" class="expiry-hint">
      请在 {{ formatDateTime(expiresAt) }} 前完成选择，超时自动关闭。
    </p>
    <article
      v-for="option in options"
      :key="option.key"
      class="option-card"
      :class="{ 'is-recommended': option.recommended }"
    >
      <div class="option-head">
        <strong>{{ option.label }}</strong>
        <span v-if="option.recommended" class="recommend-chip">推荐</span>
      </div>
      <p>{{ option.description }}</p>
      <el-button
        size="small"
        :type="option.recommended ? 'primary' : 'default'"
        :loading="loadingKey === option.key"
        :disabled="Boolean(loadingKey) && loadingKey !== option.key"
        @click="$emit('choose', option.key)"
      >
        {{ actionText(option) }}
      </el-button>
    </article>
  </div>
</template>

<style scoped>
.alternative-options {
  display: grid;
  gap: 10px;
  margin-top: 14px;
}

.expiry-hint {
  margin: 0;
  color: #a17c5f;
  font-size: 11px;
}

.option-card {
  padding: 13px 14px;
  border: 1px solid #ececf1;
  border-radius: 10px;
  background: #fbfbfc;
}

.option-card.is-recommended {
  border-color: #e7d8ce;
  background: #fdfaf7;
}

.option-head {
  display: flex;
  align-items: center;
  gap: 8px;
}

.option-head strong {
  color: #3f3f46;
  font-size: 13px;
  font-weight: 650;
}

.recommend-chip {
  padding: 2px 7px;
  border-radius: 999px;
  color: #99664f;
  background: #f7f1ec;
  font-size: 11px;
}

.option-card p {
  margin: 6px 0 10px;
  color: #7c7c86;
  font-size: 12px;
  line-height: 1.7;
}

.option-card :deep(.el-button) {
  height: 30px;
  padding: 0 13px;
  border-radius: 7px;
  font-size: 12px;
}
</style>
