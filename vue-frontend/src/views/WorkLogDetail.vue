<template>
  <div class="worklog-detail-page">
    <div class="page-header animate-fade-in-down">
      <div class="header-content">
        <div class="header-title">
          <el-button class="back-btn" :icon="ArrowLeft" circle @click="goBack" />
          <div>
            <h1>{{ projectId ? '项目日志详情' : '工作日志详情' }}</h1>
            <p>{{ log.title || '加载中...' }}</p>
          </div>
        </div>
        <div class="header-actions">
          <el-button :icon="Download" :loading="downloading" @click="downloadMarkdown">下载 Markdown</el-button>
          <el-button :icon="Printer" @click="printPage">打印 / 导出 PDF</el-button>
          <el-button v-if="!isProjectLog" type="primary" class="btn-gradient" :icon="Edit" @click="editLog">编辑</el-button>
        </div>
      </div>
    </div>

    <div v-loading="loading" class="detail-body">
      <template v-if="log.id">
        <el-card class="glass-card meta-card" shadow="hover">
          <el-descriptions :column="3" border>
            <el-descriptions-item label="标题" :span="2">{{ log.title }}</el-descriptions-item>
            <el-descriptions-item label="来源">
              <el-tag :type="isProjectLog ? 'warning' : 'primary'" size="small" effect="light">
                {{ isProjectLog ? '项目日志' : '工作日志' }}
              </el-tag>
            </el-descriptions-item>
            <el-descriptions-item label="作者">{{ log.user_name || log.creator_name || '-' }}</el-descriptions-item>
            <el-descriptions-item label="日志日期">{{ formatDate(log.log_date) }}</el-descriptions-item>
            <el-descriptions-item label="工作类型">{{ workTypeText(log.work_type) }}</el-descriptions-item>
            <el-descriptions-item label="工时">{{ log.hours_spent || 0 }} 小时</el-descriptions-item>
            <el-descriptions-item label="状态">
              <el-tag :type="statusType(log.status)" size="small" effect="light">{{ statusText(log.status) }}</el-tag>
            </el-descriptions-item>
            <el-descriptions-item label="关联项目">{{ log.project_name || '无' }}</el-descriptions-item>
            <el-descriptions-item label="关联文章" :span="2">
              <el-link v-if="log.article_id" type="primary" :underline="false" @click="goToArticle(log.article_id)">
                {{ log.article_title || `文章 #${log.article_id}` }}
              </el-link>
              <span v-else>无</span>
            </el-descriptions-item>
            <el-descriptions-item label="创建时间">{{ formatDateTime(log.created_at) }}</el-descriptions-item>
            <el-descriptions-item label="更新时间">{{ formatDateTime(log.updated_at) }}</el-descriptions-item>
            <el-descriptions-item v-if="log.start_date" label="开始时间">{{ formatDateTime(log.start_date) }}</el-descriptions-item>
            <el-descriptions-item v-if="log.end_date" label="结束时间">{{ formatDateTime(log.end_date) }}</el-descriptions-item>
          </el-descriptions>
        </el-card>

        <el-card class="glass-card content-card worklog-print" shadow="hover">
          <template #header>
            <div class="card-header">
              <span class="card-title"><el-icon><Document /></el-icon> 日志内容（Markdown）</span>
              <el-tag type="info" size="small" effect="plain">预览模式</el-tag>
            </div>
          </template>
          <div class="print-header">
            <h2>{{ log.title }}</h2>
            <p>
              作者：{{ log.user_name || log.creator_name || '-' }} ｜
              日期：{{ formatDate(log.log_date) }} ｜
              类型：{{ workTypeText(log.work_type) }} ｜
              工时：{{ log.hours_spent || 0 }} 小时
            </p>
          </div>
          <MarkdownEditor :model-value="log.content || ''" preview-only />
        </el-card>
      </template>

      <el-empty v-else-if="!loading" description="日志不存在或无权限查看" />
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { ArrowLeft, Download, Printer, Edit, Document } from '@element-plus/icons-vue'
import { apiService } from '@/services/api'
import { parseUTCDate } from '@/utils/dateUtils'
import MarkdownEditor from '@/components/MarkdownEditor.vue'

const route = useRoute()
const router = useRouter()
const loading = ref(false)
const downloading = ref(false)
const log = ref({})
const originalTitle = typeof document !== 'undefined' ? document.title : 'TOPO系统'

const logId = computed(() => route.params.logId || route.params.id)
const projectId = computed(() => route.params.projectId || null)
const isProjectLog = computed(() => log.value.log_source === 'project_log')
const listPath = computed(() => projectId.value ? `/projects/${projectId.value}/logs` : '/work-logs')
const editPath = computed(() => projectId.value
  ? `/projects/${projectId.value}/logs/${logId.value}/edit`
  : `/work-logs/${logId.value}/edit`)

const workTypeText = (type) => ({
  daily: '日报', weekly: '周报', monthly: '月报',
  project: '项目日志', other: '其他'
}[type] || type || '-')
const statusText = (status) => ({ draft: '草稿', completed: '已完成', published: '已发布' }[status] || status || '-')
const statusType = (status) => ({ draft: 'warning', completed: 'success', published: 'success' }[status] || 'info')
const formatDate = (value) => value ? parseUTCDate(value).toLocaleDateString('zh-CN') : '-'
const formatDateTime = (value) => value ? parseUTCDate(value).toLocaleString('zh-CN') : '-'

const loadDetail = async () => {
  loading.value = true
  try {
    const data = await apiService.workLogs.getById(logId.value)
    log.value = data || {}
  } catch (error) {
    ElMessage.error('加载日志详情失败：' + (error.message || error.response?.data?.error || ''))
  } finally {
    loading.value = false
  }
}

const markdownContent = () => {
  const item = log.value
  return [
    `# ${item.title || '工作日志'}`,
    '',
    `> 作者：${item.user_name || item.creator_name || '-'}`,
    `> 日期：${formatDate(item.log_date)}`,
    `> 类型：${workTypeText(item.work_type)}`,
    `> 工时：${item.hours_spent || 0} 小时`,
    `> 状态：${statusText(item.status)}`,
    item.project_name ? `> 项目：${item.project_name}` : null,
    item.article_title ? `> 关联文章：${item.article_title}` : null,
    '',
    '---',
    '',
    item.content || '',
    '',
  ].filter((line) => line !== null).join('\n')
}

const safeFileName = () => String(log.value.title || '工作日志')
  .replace(/[\\/:*?"<>|]/g, '_')
  .trim()
  .slice(0, 80) || '工作日志'

const downloadMarkdown = async () => {
  if (!log.value.id) return
  downloading.value = true
  try {
    const blob = new Blob([markdownContent()], { type: 'text/markdown;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `${safeFileName()}.md`
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    URL.revokeObjectURL(url)
    ElMessage.success('Markdown 文件已下载')
  } catch (error) {
    ElMessage.error('下载失败：' + error.message)
  } finally {
    downloading.value = false
  }
}

const restoreTitle = () => {
  document.title = originalTitle
  window.removeEventListener('afterprint', restoreTitle)
}

const printPage = () => {
  // 浏览器“另存为 PDF”默认用 document.title 作为文件名，打印时临时改为日志标题
  document.title = safeFileName()
  window.addEventListener('afterprint', restoreTitle)
  window.print()
  // 部分浏览器不触发 afterprint，兜底恢复标题
  setTimeout(restoreTitle, 1500)
}

const editLog = () => router.push(editPath.value)
const goToArticle = (articleId) => router.push(`/knowledge/articles/${articleId}`)
const goBack = () => router.push(listPath.value)

onMounted(loadDetail)
</script>

<style scoped>
.worklog-detail-page {
  padding: 20px;
  min-height: calc(100vh - 120px);
  background: linear-gradient(180deg, #f5f8ff 0%, #f8fafc 40%, #f5f7fa 100%);
}

.page-header {
  position: relative;
  overflow: hidden;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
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

.meta-card,
.content-card {
  border-radius: 14px;
  border: 1px solid rgba(226, 232, 240, 0.9);
  margin-bottom: 16px;
}

.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.card-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 650;
  color: #1e293b;
}

.print-header {
  display: none;
}

@media (max-width: 768px) {
  .worklog-detail-page { padding: 12px; }
  .page-header { padding: 18px; border-radius: 14px; }
  .header-title h1 { font-size: 18px; }
}
</style>

<style>
@page {
  size: A4;
  margin: 14mm 12mm;
}

@media print {
  html, body {
    background: #fff !important;
    -webkit-print-color-adjust: exact !important;
    print-color-adjust: exact !important;
  }

  body * { visibility: hidden !important; }
  .worklog-print, .worklog-print * { visibility: visible !important; }

  .worklog-print {
    position: absolute !important;
    left: 0 !important;
    top: 0 !important;
    width: 100% !important;
    margin: 0 !important;
    padding: 0 !important;
    box-shadow: none !important;
    border: none !important;
    background: #fff !important;
    color: #000 !important;
    font-size: 11.5pt !important;
    line-height: 1.75 !important;
  }

  .worklog-print .el-card__header {
    padding: 0 0 8pt 0 !important;
    border-bottom: 2px solid #000 !important;
  }

  .worklog-print .el-card__body {
    padding: 12pt 0 0 0 !important;
  }

  .worklog-print .card-title,
  .worklog-print .el-tag {
    color: #000 !important;
    background: #fff !important;
    border-color: #666 !important;
    font-size: 11pt !important;
  }

  .worklog-print .print-header {
    display: block !important;
    margin: 0 0 12pt 0;
    padding-bottom: 10pt;
    border-bottom: 1px solid #999;
  }

  .worklog-print .print-header h2 {
    margin: 0 0 6pt 0;
    font-size: 18pt !important;
    font-weight: 700 !important;
    line-height: 1.4 !important;
    color: #000 !important;
  }

  .worklog-print .print-header p {
    margin: 0;
    font-size: 10.5pt !important;
    color: #222 !important;
  }

  .worklog-print .md-preview {
    max-height: none !important;
    overflow: visible !important;
    padding: 0 !important;
    border: none !important;
    background: #fff !important;
    color: #000 !important;
    font-size: 11.5pt !important;
    line-height: 1.8 !important;
  }

  .worklog-print .md-preview h1,
  .worklog-print .md-preview h2,
  .worklog-print .md-preview h3,
  .worklog-print .md-preview h4,
  .worklog-print .md-preview p,
  .worklog-print .md-preview li,
  .worklog-print .md-preview strong,
  .worklog-print .md-preview td,
  .worklog-print .md-preview th {
    color: #000 !important;
    font-weight: 600 !important;
  }

  .worklog-print .md-preview h1 { font-size: 16pt !important; }
  .worklog-print .md-preview h2 { font-size: 14pt !important; }
  .worklog-print .md-preview h3 { font-size: 12.5pt !important; }

  .worklog-print .md-preview blockquote {
    margin: 8pt 0;
    padding: 6pt 10pt;
    background: #fff !important;
    border-left: 3px solid #000 !important;
    color: #000 !important;
  }

  .worklog-print .md-preview code {
    padding: 1pt 3pt;
    background: #f2f2f2 !important;
    border: 1px solid #ccc !important;
    color: #000 !important;
    font-size: 10.5pt !important;
  }

  .worklog-print .md-preview pre {
    margin: 8pt 0;
    padding: 8pt 10pt;
    background: #fff !important;
    border: 1px solid #999 !important;
    color: #000 !important;
    white-space: pre-wrap !important;
    word-break: break-word !important;
  }

  .worklog-print .md-preview pre code {
    padding: 0;
    background: transparent !important;
    border: none !important;
    color: #000 !important;
  }

  .worklog-print .md-preview table,
  .worklog-print .md-preview th,
  .worklog-print .md-preview td {
    border: 1px solid #999 !important;
  }

  .worklog-print .md-preview th { background: #f2f2f2 !important; }
}
</style>
