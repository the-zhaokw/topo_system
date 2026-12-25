<template>
  <div class="article-edit-page">
    <el-card class="edit-card glass-card" v-loading="loading">
      <template #header>
        <div class="edit-header">
          <div class="header-left">
            <el-button link @click="goBack">
              <el-icon><ArrowLeft /></el-icon>
              返回
            </el-button>
            <span class="header-title">
              <el-icon><EditPen /></el-icon>
              {{ isEdit ? '编辑文章' : '新建文章' }}
            </span>
          </div>
          <el-tag v-if="isEdit && article" type="info" effect="light">
            ID: {{ article.id }}
          </el-tag>
        </div>
      </template>

      <ArticleForm
        v-if="!loading"
        :key="route.fullPath"
        :article="article"
        :categories="categories"
        @save="handleSave"
        @cancel="goBack"
        @refresh-categories="loadCategories"
      />
    </el-card>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ArrowLeft, EditPen } from '@element-plus/icons-vue'
import ArticleForm from '@/components/knowledge/ArticleForm.vue'

const route = useRoute()
const router = useRouter()

const article = ref(null)
const categories = ref([])
const loading = ref(true)
const saving = ref(false)

const isEdit = computed(() => !!route.params.id)

const apiRequest = async (url, options = {}) => {
  const token = localStorage.getItem('token')
  const headers = {
    ...options.headers,
    ...(token ? { Authorization: `Bearer ${token}` } : {})
  }
  const response = await fetch(url, { ...options, headers })
  if (!response.ok) {
    let message = `HTTP error! status: ${response.status}`
    try {
      const body = await response.json()
      message = body.error || body.message || message
    } catch (error) {
      // 非 JSON 错误响应，保留状态码
    }
    throw new Error(message)
  }
  return response.json()
}

const loadCategories = async () => {
  try {
    const response = await apiRequest('/api/knowledge/categories')
    categories.value = response.data || []
  } catch (error) {
    console.error('加载分类失败:', error)
  }
}

const loadArticle = async () => {
  if (!isEdit.value) return
  try {
    const response = await apiRequest(`/api/knowledge/articles/${route.params.id}`)
    article.value = response.data || response
  } catch (error) {
    console.error('加载文章失败:', error)
    ElMessage.error(error.message || '加载文章失败')
  }
}

const handleSave = async (articleData) => {
  if (saving.value) return
  saving.value = true
  try {
    const url = isEdit.value
      ? `/api/knowledge/articles/${route.params.id}`
      : '/api/knowledge/articles'
    const response = await apiRequest(url, {
      method: isEdit.value ? 'PUT' : 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(articleData)
    })
    const newId = response.data?.id || route.params.id
    ElMessage.success(isEdit.value ? '文章已更新' : '文章已创建')
    router.replace(`/knowledge/articles/${newId}`)
  } catch (error) {
    console.error('保存文章失败:', error)
    ElMessage.error(error.message || '保存文章失败')
  } finally {
    saving.value = false
  }
}

const goBack = () => {
  if (isEdit.value) {
    router.push(`/knowledge/articles/${route.params.id}`)
  } else {
    router.push('/knowledge')
  }
}

const initialize = async () => {
  loading.value = true
  article.value = null
  await Promise.all([loadCategories(), loadArticle()])
  loading.value = false
}

onMounted(initialize)

watch(() => route.params.id, () => {
  initialize()
})
</script>

<style scoped>
.article-edit-page {
  padding: 0;
  min-height: 100%;
}

.edit-card {
  border-radius: var(--radius-lg, 12px);
}

.edit-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.header-left {
  display: flex;
  align-items: center;
  gap: 12px;
}

.header-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 18px;
  font-weight: 600;
  color: var(--text-primary, #1f2937);
}
</style>
