<!--
  PageState - 统一页面状态组件
  统一「加载 / 空 / 错误 / 内容」四态，复用全局设计令牌，保证跨页面视觉一致。
  用法：
    <PageState :loading="loading" :error="error" :empty="!loading && !list.length">
      <template #action><el-button>新建</el-button></template>
      <your-content />
    </PageState>
-->
<template>
  <div class="page-state" :class="[`is-${state}`, { 'is-compact': compact }]">
    <!-- 加载态 -->
    <div v-if="state === 'loading'" class="ps-body">
      <div v-if="skeleton" class="ps-skeleton">
        <div
          v-for="i in skeletonRows"
          :key="i"
          class="ps-skeleton-row"
          :class="{ 'is-short': i % 3 === 0 }"
        ></div>
      </div>
      <div v-else class="ps-loading">
        <span class="ps-spinner"></span>
        <span class="ps-loading-text">{{ loadingText }}</span>
      </div>
    </div>

    <!-- 错误态 -->
    <div v-else-if="state === 'error'" class="ps-body">
      <div class="ps-icon ps-icon-error">
        <el-icon><WarningFilled /></el-icon>
      </div>
      <div class="ps-title">{{ errorTitle }}</div>
      <div v-if="resolvedError" class="ps-desc">{{ resolvedError }}</div>
      <div class="ps-actions">
        <el-button type="primary" plain @click="$emit('retry')">
          <el-icon><RefreshRight /></el-icon>
          <span>重新加载</span>
        </el-button>
      </div>
    </div>

    <!-- 空态 -->
    <div v-else-if="state === 'empty'" class="ps-body">
      <div class="ps-icon ps-icon-empty">
        <el-icon><component :is="emptyIcon" /></el-icon>
      </div>
      <div class="ps-title">{{ emptyTitle }}</div>
      <div v-if="emptyDescription" class="ps-desc">{{ emptyDescription }}</div>
      <div v-if="$slots.action" class="ps-actions">
        <slot name="action" />
      </div>
    </div>

    <!-- 内容 -->
    <div v-else class="ps-content">
      <slot />
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { WarningFilled, RefreshRight, Box } from '@element-plus/icons-vue'

const props = defineProps({
  loading: { type: Boolean, default: false },
  error: { type: [String, Object], default: null },
  empty: { type: Boolean, default: false },
  compact: { type: Boolean, default: false },
  skeleton: { type: Boolean, default: false },
  skeletonRows: { type: Number, default: 4 },
  loadingText: { type: String, default: '正在加载…' },
  emptyTitle: { type: String, default: '暂无数据' },
  emptyDescription: { type: String, default: '' },
  emptyIcon: { type: [String, Object], default: () => Box },
  errorTitle: { type: String, default: '加载失败' }
})

defineEmits(['retry'])

const state = computed(() => {
  if (props.loading) return 'loading'
  if (props.error) return 'error'
  if (props.empty) return 'empty'
  return 'content'
})

const resolvedError = computed(() => {
  const err = props.error
  if (!err) return ''
  if (typeof err === 'string') return err
  return err.response?.data?.error || err.response?.data?.message || err.message || '请稍后重试'
})
</script>

<style scoped>
.page-state {
  width: 100%;
}

.ps-body {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: var(--space-10, 40px) var(--space-6, 24px);
  text-align: center;
}

.page-state.is-compact .ps-body {
  padding: var(--space-5, 20px) var(--space-4, 16px);
}

.ps-icon {
  width: 64px;
  height: 64px;
  border-radius: var(--radius-xl, 20px);
  display: flex;
  align-items: center;
  justify-content: center;
  margin-bottom: var(--space-4, 16px);
}

.page-state.is-compact .ps-icon {
  width: 48px;
  height: 48px;
  border-radius: var(--radius-lg, 16px);
  margin-bottom: var(--space-3, 12px);
}

.ps-icon .el-icon {
  font-size: 30px;
}

.page-state.is-compact .ps-icon .el-icon {
  font-size: 24px;
}

.ps-icon-empty {
  color: var(--primary-500, #0ea5e9);
  background: linear-gradient(135deg, var(--primary-50, #f0f9ff) 0%, var(--primary-100, #e0f2fe) 100%);
  border: 1px solid var(--primary-100, #e0f2fe);
}

.ps-icon-error {
  color: var(--danger-500, #f43f5e);
  background: linear-gradient(135deg, var(--danger-50, #fff1f2) 0%, var(--danger-100, #ffe4e6) 100%);
  border: 1px solid var(--danger-100, #ffe4e6);
}

.ps-title {
  font-size: 15px;
  font-weight: 600;
  color: var(--text-secondary, #475569);
  line-height: 1.5;
}

.ps-desc {
  margin-top: var(--space-2, 8px);
  max-width: 420px;
  font-size: 13px;
  line-height: 1.6;
  color: var(--text-tertiary, #94a3b8);
}

.ps-actions {
  margin-top: var(--space-5, 20px);
  display: flex;
  align-items: center;
  justify-content: center;
  gap: var(--space-3, 12px);
}

/* 加载 */
.ps-loading {
  display: flex;
  align-items: center;
  gap: var(--space-3, 12px);
  color: var(--text-tertiary, #94a3b8);
  font-size: 13px;
}

.ps-spinner {
  width: 20px;
  height: 20px;
  border-radius: 50%;
  border: 2px solid var(--primary-100, #e0f2fe);
  border-top-color: var(--primary-500, #0ea5e9);
  animation: ps-spin 0.8s linear infinite;
}

@keyframes ps-spin {
  to { transform: rotate(360deg); }
}

.ps-skeleton {
  width: 100%;
  max-width: 640px;
  margin: 0 auto;
}

.ps-skeleton-row {
  height: 14px;
  border-radius: var(--radius-sm, 6px);
  margin-bottom: var(--space-3, 12px);
  background: linear-gradient(90deg, #f1f5f9 0%, #e2e8f0 50%, #f1f5f9 100%);
  background-size: 200% 100%;
  animation: ps-shimmer 1.5s ease-in-out infinite;
}

.ps-skeleton-row.is-short {
  width: 45%;
}

@keyframes ps-shimmer {
  0% { background-position: 200% 0; }
  100% { background-position: -200% 0; }
}

.ps-content {
  width: 100%;
}

@media (prefers-reduced-motion: reduce) {
  .ps-spinner,
  .ps-skeleton-row {
    animation: none;
  }
}
</style>
