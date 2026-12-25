<template>
  <div class="worklog-edit-page">
    <div class="page-header animate-fade-in-down">
      <div class="header-content">
        <div class="header-title">
          <el-button class="back-btn" :icon="ArrowLeft" circle @click="goBack" />
          <div>
            <h1>{{ isEdit ? `编辑${projectId ? '项目' : '工作'}日志` : `新增${projectId ? '项目' : '工作'}日志` }}</h1>
            <p>{{ isEdit ? '修改日志信息并保存更新' : '记录工作内容，支持 Markdown 格式' }}</p>
          </div>
        </div>
        <div class="header-actions">
          <el-button @click="goBack">取消</el-button>
          <el-button type="primary" class="btn-gradient" :icon="Check" :loading="saving" @click="submit">保存日志</el-button>
        </div>
      </div>
    </div>

    <el-card class="glass-card form-card" shadow="hover" v-loading="loading">
      <el-form ref="formRef" :model="form" :rules="rules" label-width="110px" class="edit-form">
        <el-row :gutter="20">
          <el-col :xs="24" :md="16">
            <el-form-item label="标题" prop="title">
              <el-input v-model="form.title" placeholder="请输入日志标题" maxlength="200" show-word-limit />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :md="8">
            <el-form-item label="工作类型" prop="work_type">
              <el-select v-model="form.work_type" placeholder="请选择" style="width:100%">
                <el-option label="日报" value="daily" />
                <el-option label="周报" value="weekly" />
                <el-option label="月报" value="monthly" />
                <el-option label="项目总结" value="project_summary" />
                <el-option label="其他" value="other" />
              </el-select>
            </el-form-item>
          </el-col>
        </el-row>

        <el-row :gutter="20">
          <el-col :xs="24" :md="8">
            <el-form-item label="工作日期" prop="log_date">
              <el-date-picker v-model="form.log_date" type="date" value-format="YYYY-MM-DD" placeholder="选择日期" style="width:100%" />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :md="8">
            <el-form-item label="开始时间">
              <el-date-picker v-model="form.start_date" type="date" value-format="YYYY-MM-DD" placeholder="选择开始日期" style="width:100%" />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :md="8">
            <el-form-item label="结束时间">
              <el-date-picker v-model="form.end_date" type="date" value-format="YYYY-MM-DD" placeholder="选择结束日期" style="width:100%" />
            </el-form-item>
          </el-col>
        </el-row>

        <el-row :gutter="20">
          <el-col :xs="24" :md="8">
            <el-form-item label="工时(小时)">
              <el-input-number v-model="form.hours_spent" :min="0" :max="999" :precision="1" style="width:100%" />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :md="8">
            <el-form-item label="关联项目">
              <el-select v-model="form.project_id" clearable filterable :disabled="Boolean(projectId)" placeholder="请选择关联项目" style="width:100%">
                <el-option v-for="project in projects" :key="project.id" :label="project.name" :value="project.id" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :xs="24" :md="8">
            <el-form-item label="状态">
              <el-radio-group v-model="form.status">
                <el-radio label="draft">草稿</el-radio>
                <el-radio label="completed">已完成</el-radio>
              </el-radio-group>
            </el-form-item>
          </el-col>
        </el-row>

        <el-row :gutter="20">
          <el-col :xs="24" :md="16">
            <el-form-item label="关联文章">
              <el-select
                v-model="form.article_id"
                clearable
                filterable
                remote
                reserve-keyword
                :remote-method="loadArticleCandidates"
                :loading="articleLoading"
                @focus="loadArticleCandidates"
                placeholder="搜索并选择知识库文章"
                style="width:100%">
                <el-option
                  v-for="article in articleCandidates"
                  :key="article.id"
                  :label="article.title"
                  :value="article.id">
                  <div class="article-option">
                    <span class="article-option-title">{{ article.title }}</span>
                    <span v-if="article.category_name" class="article-option-meta">{{ article.category_name }}</span>
                  </div>
                </el-option>
              </el-select>
            </el-form-item>
          </el-col>
        </el-row>

        <el-form-item label="内容" prop="content">
          <MarkdownEditor
            v-model="form.content"
            :rows="18"
            placeholder="使用 Markdown 编写日志，例如：# 标题、**重点**、- 列表"
            :maxlength="5000"
            show-word-limit />
        </el-form-item>

        <div class="form-footer">
          <el-button @click="goBack">返回列表</el-button>
          <el-button type="primary" class="btn-gradient" :icon="Check" :loading="saving" @click="submit">保存日志</el-button>
        </div>
      </el-form>
    </el-card>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ArrowLeft, Check } from '@element-plus/icons-vue'
import { apiService } from '@/services/api'
import MarkdownEditor from '@/components/MarkdownEditor.vue'

const route = useRoute()
const router = useRouter()
const formRef = ref(null)
const loading = ref(false)
const saving = ref(false)
const projects = ref([])
const articleCandidates = ref([])
const articleLoading = ref(false)

const logId = computed(() => route.params.logId || route.params.id)
const projectId = computed(() => route.params.projectId || null)
const isEdit = computed(() => Boolean(logId.value))
const listPath = computed(() => projectId.value ? `/projects/${projectId.value}/logs` : '/work-logs')

const blankForm = () => ({
  title: '',
  content: '',
  log_date: new Date().toISOString().split('T')[0],
  work_type: 'daily',
  project_id: null,
  article_id: null,
  hours_spent: 0,
  status: 'draft',
  start_date: null,
  end_date: null,
})
const form = reactive(blankForm())
const rules = {
  title: [{ required: true, message: '请输入标题', trigger: 'blur' }],
  content: [{ required: true, message: '请输入内容', trigger: 'blur' }],
  log_date: [{ required: true, message: '请选择日期', trigger: 'change' }],
  work_type: [{ required: true, message: '请选择工作类型', trigger: 'change' }],
}

const dateOnly = (value) => value ? String(value).slice(0, 10) : ''

const calculateDateRange = (workType) => {
  const today = new Date()
  if (workType === 'weekly') {
    const dayOfWeek = today.getDay() || 7
    const start = new Date(today)
    start.setDate(today.getDate() - dayOfWeek + 1)
    const end = new Date(start)
    end.setDate(start.getDate() + 6)
    form.start_date = dateOnly(start.toISOString())
    form.end_date = dateOnly(end.toISOString())
  } else if (workType === 'monthly') {
    form.start_date = dateOnly(new Date(today.getFullYear(), today.getMonth(), 1).toISOString())
    form.end_date = dateOnly(new Date(today.getFullYear(), today.getMonth() + 1, 0).toISOString())
  } else if (workType !== 'project_summary') {
    form.start_date = null
    form.end_date = null
  }
}

watch(() => form.work_type, (value) => calculateDateRange(value))

const loadProjects = async () => {
  try {
    const response = await apiService.projects.getList({ per_page: 100 })
    projects.value = response.projects || []
  } catch (error) {
    console.error('获取项目列表失败:', error)
  }
}

const loadArticleCandidates = async (keyword = '') => {
  articleLoading.value = true
  try {
    const data = await apiService.workLogs.getArticleCandidates({ keyword: typeof keyword === 'string' ? keyword : '' })
    articleCandidates.value = data?.articles || []
  } catch (error) {
    console.error('获取候选文章失败:', error)
  } finally {
    articleLoading.value = false
  }
}

const loadLog = async () => {
  if (!isEdit.value) return
  loading.value = true
  try {
    const data = await apiService.workLogs.getById(logId.value)
    Object.assign(form, {
      ...blankForm(),
      title: data.title || '',
      content: data.content || '',
      log_date: dateOnly(data.log_date),
      work_type: data.work_type || 'daily',
      project_id: projectId.value ? Number(projectId.value) : (data.project_id || null),
      article_id: data.article_id || null,
      hours_spent: Number(data.hours_spent || 0),
      status: data.status || 'draft',
      start_date: dateOnly(data.start_date),
      end_date: dateOnly(data.end_date),
    })
  } catch (error) {
    ElMessage.error('加载日志失败：' + (error.message || error.response?.data?.error || ''))
  } finally {
    loading.value = false
  }
}

const submit = async () => {
  await formRef.value.validate()
  saving.value = true
  try {
    const payload = {
      ...form,
      project_id: projectId.value ? Number(projectId.value) : form.project_id,
    }
    if (isEdit.value) {
      await apiService.workLogs.update(logId.value, payload)
      ElMessage.success(projectId.value ? '项目日志更新成功' : '工作日志更新成功')
    } else {
      await apiService.workLogs.create(payload)
      ElMessage.success(projectId.value ? '项目日志创建成功' : '工作日志创建成功')
    }
    router.push(listPath.value)
  } catch (error) {
    ElMessage.error('保存失败：' + (error.message || error.response?.data?.error || ''))
  } finally {
    saving.value = false
  }
}

const goBack = () => router.push(listPath.value)

onMounted(() => {
  if (projectId.value && !isEdit.value) {
    form.project_id = Number(projectId.value)
  }
  loadProjects()
  loadArticleCandidates()
  loadLog()
})
</script>

<style scoped>
.worklog-edit-page {
  padding: 20px;
  min-height: calc(100vh - 120px);
  background: linear-gradient(180deg, #f5f8ff 0%, #f8fafc 40%, #f5f7fa 100%);
}

.page-header {
  position: relative;
  overflow: hidden;
  display: flex;
  align-items: center;
  padding: 22px 26px;
  margin-bottom: 18px;
  border-radius: 18px;
  color: #fff;
  background: linear-gradient(120deg, #1d4ed8 0%, #2563eb 45%, #7c3aed 100%);
  box-shadow: 0 18px 40px -18px rgba(37, 99, 235, 0.65);
}

.header-content {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
  width: 100%;
  position: relative;
  z-index: 1;
}

.header-title {
  display: flex;
  align-items: center;
  gap: 14px;
}

.header-title h1 {
  margin: 0;
  font-size: 22px;
}

.header-title p {
  margin: 5px 0 0;
  color: rgba(255, 255, 255, 0.85);
  font-size: 13px;
}

.header-actions {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
}

.back-btn {
  border: 1px solid rgba(255, 255, 255, 0.4);
  background: rgba(255, 255, 255, 0.18);
  color: #fff;
}

.form-card {
  border-radius: 14px;
  border: 1px solid rgba(226, 232, 240, 0.9);
}

.edit-form {
  padding: 8px 4px;
}

.form-footer {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  padding-top: 12px;
  border-top: 1px solid #eef2f7;
}

.article-option {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  width: 100%;
}

.article-option-title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.article-option-meta {
  flex-shrink: 0;
  font-size: 12px;
  color: #94a3b8;
}

@media (max-width: 768px) {
  .worklog-edit-page { padding: 12px; }
  .page-header { padding: 18px; border-radius: 14px; }
  .header-title h1 { font-size: 18px; }
  .form-footer { flex-wrap: wrap; }
}
</style>
