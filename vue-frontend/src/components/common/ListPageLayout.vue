<!--
  ListPageLayout - 列表页统一布局骨架
  统一「页头 + 统计区 + 筛选区 + 内容区 + 分页区」的间距与信息层级，
  业务内容通过插槽注入，不改变各页面既有表格与交互逻辑。
-->
<template>
  <div class="list-page" :class="{ 'is-dense': dense }">
    <header class="lp-header">
      <div class="lp-header-left">
        <el-button v-if="back" text class="lp-back" @click="$emit('back')">
          <el-icon><ArrowLeft /></el-icon>
          {{ backText }}
        </el-button>
        <div v-if="$slots.icon" class="lp-icon">
          <slot name="icon" />
        </div>
        <div class="lp-heading">
          <h2 class="lp-title">{{ title }}</h2>
          <p v-if="subtitle" class="lp-subtitle">{{ subtitle }}</p>
        </div>
      </div>
      <div v-if="$slots.actions" class="lp-actions">
        <slot name="actions" />
      </div>
    </header>

    <section v-if="$slots.stats" class="lp-block lp-stats">
      <slot name="stats" />
    </section>

    <section v-if="$slots.filters" class="lp-block lp-filters">
      <slot name="filters" />
    </section>

    <section class="lp-block lp-content">
      <slot />
    </section>

    <footer v-if="$slots.pagination" class="lp-pagination">
      <slot name="pagination" />
    </footer>
  </div>
</template>

<script setup>
import { ArrowLeft } from '@element-plus/icons-vue'

defineProps({
  title: { type: String, default: '' },
  subtitle: { type: String, default: '' },
  back: { type: Boolean, default: false },
  backText: { type: String, default: '返回' },
  dense: { type: Boolean, default: false }
})

defineEmits(['back'])
</script>

<style scoped>
.list-page {
  display: flex;
  flex-direction: column;
  gap: var(--space-4, 16px);
  width: 100%;
  min-width: 0;
}

.list-page.is-dense {
  gap: var(--space-3, 12px);
}

.lp-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-4, 16px);
  flex-wrap: wrap;
}

.lp-header-left {
  display: flex;
  align-items: center;
  gap: var(--space-3, 12px);
  min-width: 0;
}

.lp-back {
  padding-left: 0;
  padding-right: var(--space-2, 8px);
}

.lp-icon {
  width: 38px;
  height: 38px;
  border-radius: var(--radius-md, 10px);
  display: flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, var(--primary-50, #f0f9ff) 0%, var(--primary-100, #e0f2fe) 100%);
  border: 1px solid var(--primary-100, #e0f2fe);
  color: var(--primary-600, #0284c7);
  font-size: 20px;
  flex-shrink: 0;
}

.lp-heading {
  min-width: 0;
}

.lp-title {
  margin: 0;
  font-size: 18px;
  font-weight: 600;
  line-height: 1.4;
  color: var(--text-primary, #0f172a);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.lp-subtitle {
  margin: 2px 0 0;
  font-size: 12px;
  line-height: 1.5;
  color: var(--text-tertiary, #94a3b8);
}

.lp-actions {
  display: flex;
  align-items: center;
  gap: var(--space-2, 8px);
  flex-wrap: wrap;
}

.lp-block {
  width: 100%;
  min-width: 0;
}

.lp-pagination {
  display: flex;
  justify-content: flex-end;
}

@media (max-width: 768px) {
  .lp-header {
    align-items: flex-start;
  }

  .lp-actions {
    width: 100%;
  }

  .lp-pagination {
    justify-content: center;
  }
}
</style>
