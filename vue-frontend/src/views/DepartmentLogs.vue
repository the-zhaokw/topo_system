<template>
  <div class="department-logs">
    <div class="page-header animate-fade-in-down">
      <div class="header-content">
        <div class="header-left">
          <el-button @click="$router.push('/dashboard')" class="btn-back">
            <el-icon><ArrowLeft /></el-icon>
            返回个人工作台
          </el-button>
        </div>
        <div class="header-title">
          <div class="title-icon-wrapper">
            <el-icon class="title-icon"><Document /></el-icon>
          </div>
          <div class="title-text">
            <h1>部门日志</h1>
            <p class="subtitle">按员工查看工作日志</p>
          </div>
        </div>
      </div>
    </div>

    <div class="stats-row animate-fade-in-up delay-100">
      <div class="stat-card">
        <div class="stat-icon-wrapper stat-icon-users"><el-icon><User /></el-icon></div>
        <div class="stat-content">
          <div class="stat-value">{{ totalUsers }}</div>
          <div class="stat-label">员工人数</div>
        </div>
      </div>
      <div class="stat-card">
        <div class="stat-icon-wrapper stat-icon-logs"><el-icon><Document /></el-icon></div>
        <div class="stat-content">
          <div class="stat-value">{{ totalLogs }}</div>
          <div class="stat-label">日志总数</div>
        </div>
      </div>
    </div>

    <div class="content-section animate-fade-in-up delay-200">
      <el-card class="glass-card" shadow="hover">
        <template #header>
          <div class="card-header">
            <div class="card-title">
              <el-icon><List /></el-icon>
              <h3>员工日志</h3>
            </div>
            <div class="header-actions">
              <el-input
                v-model="filters.keyword"
                placeholder="搜索员工姓名"
                prefix-icon="Search"
                clearable
                class="filter-input"
                @keyup.enter="loadLogs"
              />
              <el-select v-model="filters.work_type" placeholder="工作类型" clearable class="filter-select">
                <el-option label="日报" value="daily" />
                <el-option label="周报" value="weekly" />
                <el-option label="月报" value="monthly" />
                <el-option label="项目总结" value="project_summary" />
                <el-option label="其他" value="other" />
              </el-select>
              <el-select v-model="filters.status" placeholder="状态" clearable class="filter-select">
                <el-option label="草稿" value="draft" />
                <el-option label="已完成" value="completed" />
              </el-select>
              <el-button type="primary" @click="loadLogs" :loading="loading">
                <el-icon><Search /></el-icon>
                查询
              </el-button>
            </div>
          </div>
        </template>

        <div v-loading="loading">
          <el-collapse v-model="activeNames">
            <el-collapse-item
              v-for="group in groups"
              :key="group.user_id"
              :name="String(group.user_id)"
            >
              <template #title>
                <div class="group-title">
                  <el-avatar :size="32" class="group-avatar">{{ (group.user_name || '?').slice(0, 1) }}</el-avatar>
                  <span class="group-name">{{ group.user_name }}</span>
                  <span class="group-meta">{{ group.department || '未设置部门' }}</span>
                  <el-tag type="primary" size="small" effect="light">{{ group.total }} 篇日志</el-tag>
                </div>
              </template>

              <el-table :data="group.logs" stripe class="group-table">
                <el-table-column prop="title" label="日志标题" min-width="220">
                  <template #default="{ row }">
                    <el-button type="primary" link @click="viewLog(row)">{{ row.title }}</el-button>
                  </template>
                </el-table-column>
                <el-table-column label="类型" width="110" align="center">
                  <template #default="{ row }">{{ workTypeText(row.work_type) }}</template>
                </el-table-column>
                <el-table-column label="状态" width="100" align="center">
                  <template #default="{ row }">
                    <el-tag :type="row.status === 'completed' ? 'success' : 'warning'" size="small" effect="light">
                      {{ statusText(row.status) }}
                    </el-tag>
                  </template>
                </el-table-column>
                <el-table-column label="日期" width="130" align="center">
                  <template #default="{ row }">{{ formatDate(row.log_date) }}</template>
                </el-table-column>
                <el-table-column label="工时" width="90" align="center">
                  <template #default="{ row }">{{ row.hours_spent || 0 }}h</template>
                </el-table-column>
                <el-table-column label="操作" width="90" align="center" fixed="right">
                  <template #default="{ row }">
                    <el-button size="small" @click="viewLog(row)">查看</el-button>
                  </template>
                </el-table-column>
              </el-table>
            </el-collapse-item>
          </el-collapse>

          <el-empty v-if="!loading && groups.length === 0" description="暂无部门日志" />
        </div>
      </el-card>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  ArrowLeft, Document, User, List, Search
} from '@element-plus/icons-vue'
import { apiService } from '@/services/api'
import { parseUTCDate } from '@/utils/dateUtils'

const router = useRouter()
const loading = ref(false)
const groups = ref([])
const totalUsers = ref(0)
const totalLogs = ref(0)
const activeNames = ref([])
const filters = reactive({
  keyword: '',
  work_type: '',
  status: ''
})

const loadLogs = async () => {
  loading.value = true
  try {
    const params = {}
    if (filters.keyword) params.keyword = filters.keyword
    if (filters.work_type) params.work_type = filters.work_type
    if (filters.status) params.status = filters.status
    const response = await apiService.workLogs.getDepartmentLogs(params)
    groups.value = response?.groups || []
    totalUsers.value = response?.total_users || 0
    totalLogs.value = response?.total_logs || 0
    activeNames.value = groups.value.slice(0, 3).map(group => String(group.user_id))
  } catch (error) {
    console.error('加载部门日志失败:', error)
    ElMessage.error('加载部门日志失败')
    groups.value = []
    totalUsers.value = 0
    totalLogs.value = 0
  } finally {
    loading.value = false
  }
}

const viewLog = (row) => {
  router.push(`/work-logs/${row.id}`)
}

const formatDate = (dateStr) => {
  if (!dateStr) return '-'
  return parseUTCDate(dateStr).toLocaleDateString('zh-CN')
}

const workTypeText = (type) => {
  const map = {
    daily: '日报',
    weekly: '周报',
    monthly: '月报',
    project_summary: '项目总结',
    other: '其他'
  }
  return map[type] || type || '-'
}

const statusText = (status) => {
  const map = { draft: '草稿', completed: '已完成' }
  return map[status] || status || '-'
}

onMounted(loadLogs)
</script>

<style scoped>
@import '@/styles/design-system.css';

.department-logs {
  padding: 0;
  min-height: 100%;
  background: linear-gradient(135deg, #f8fafc 0%, #f1f5f9 50%, #e2e8f0 100%);
}

.page-header {
  padding: 16px 24px;
  background: linear-gradient(135deg, #eef2ff 0%, #e0e7ff 100%);
  border-bottom: 1px solid rgba(148, 163, 184, 0.2);
}

.header-content {
  max-width: 1400px;
  margin: 0 auto;
}

.header-title {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-top: 10px;
}

.title-icon-wrapper {
  width: 44px;
  height: 44px;
  border-radius: 12px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(255, 255, 255, 0.7);
  color: #4f46e5;
}

.title-icon {
  font-size: 22px;
}

.title-text h1 {
  margin: 0;
  font-size: 21px;
  font-weight: 700;
  color: #1e293b;
}

.subtitle {
  margin: 2px 0 0;
  font-size: 12px;
  color: #64748b;
}

.stats-row,
.content-section {
  max-width: 1400px;
  margin: 0 auto;
  padding: 14px 24px 0;
}

.stats-row {
  display: flex;
  gap: 12px;
}

.stat-card {
  flex: 1;
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 12px 16px;
  background: rgba(255, 255, 255, 0.9);
  border: 1px solid rgba(226, 232, 240, 0.7);
  border-radius: 12px;
}

.stat-icon-wrapper {
  width: 38px;
  height: 38px;
  border-radius: 11px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 19px;
}

.stat-icon-users {
  background: #e0e7ff;
  color: #4f46e5;
}

.stat-icon-logs {
  background: #dcfce7;
  color: #059669;
}

.stat-value {
  font-size: 22px;
  font-weight: 700;
  color: #1e293b;
  line-height: 1.2;
}

.stat-label {
  font-size: 12px;
  color: #64748b;
}

.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.card-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
  color: #1e293b;
}

.card-title h3 {
  margin: 0;
  font-size: 15px;
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.filter-input {
  width: 180px;
}

.filter-select {
  width: 130px;
}

.group-title {
  display: flex;
  align-items: center;
  gap: 10px;
}

.group-avatar {
  background: linear-gradient(135deg, #6366f1, #818cf8);
  color: #fff;
  font-weight: 600;
}

.group-name {
  font-weight: 600;
  color: #1e293b;
}

.group-meta {
  font-size: 12px;
  color: #94a3b8;
}

.group-table {
  margin: 4px 0 10px;
}

:deep(.el-collapse-item__header) {
  height: 48px;
}
</style>
