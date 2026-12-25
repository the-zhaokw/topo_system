<template>
  <div class="review-view">
    <div class="review-header">
      <div class="header-left">
        <el-radio-group v-model="dateRangeType" size="default">
          <el-radio-button value="week">本周</el-radio-button>
          <el-radio-button value="month">本月</el-radio-button>
          <el-radio-button value="custom">自定义</el-radio-button>
        </el-radio-group>

        <el-date-picker
          v-if="dateRangeType === 'custom'"
          v-model="customDateRange"
          type="daterange"
          range-separator="至"
          start-placeholder="开始日期"
          end-placeholder="结束日期"
          value-format="YYYY-MM-DD"
          @change="loadReviewData"
        />
      </div>

      <div class="header-right">
        <el-button @click="exportReport('image')">
          <el-icon><Picture /></el-icon>
          导出图片
        </el-button>
        <el-button @click="exportReport('csv')">
          <el-icon><Document /></el-icon>
          导出CSV
        </el-button>
        <el-button @click="exportReport('pdf')" type="primary">
          <el-icon><FolderOpened /></el-icon>
          导出PDF
        </el-button>
      </div>
    </div>

    <div class="review-content">
      <div class="metrics-cards">
        <div class="metric-card">
          <div class="metric-icon blue">
            <el-icon><List /></el-icon>
          </div>
          <div class="metric-info">
            <div class="metric-value">{{ metrics.total }}</div>
            <div class="metric-label">计划任务</div>
          </div>
        </div>

        <div class="metric-card">
          <div class="metric-icon green">
            <el-icon><Check /></el-icon>
          </div>
          <div class="metric-info">
            <div class="metric-value">{{ metrics.completed }}</div>
            <div class="metric-label">已完成</div>
          </div>
        </div>

        <div class="metric-card">
          <div class="metric-icon purple">
            <el-icon><PieChart /></el-icon>
          </div>
          <div class="metric-info">
            <div class="metric-value">{{ metrics.completionRate }}%</div>
            <div class="metric-label">完成率</div>
          </div>
        </div>

        <div class="metric-card">
          <div class="metric-icon orange">
            <el-icon><Clock /></el-icon>
          </div>
          <div class="metric-info">
            <div class="metric-value">{{ metrics.plannedHours }}</div>
            <div class="metric-label">总计划工时</div>
          </div>
        </div>

        <div class="metric-card">
          <div class="metric-icon cyan">
            <el-icon><Timer /></el-icon>
          </div>
          <div class="metric-info">
            <div class="metric-value">{{ metrics.actualHours }}</div>
            <div class="metric-label">实际耗时</div>
          </div>
        </div>

        <div class="metric-card">
          <div class="metric-icon" :class="metrics.deviation >= 0 ? 'green' : 'red'">
            <el-icon><TrendCharts /></el-icon>
          </div>
          <div class="metric-info">
            <div class="metric-value" :class="metrics.deviation >= 0 ? 'positive' : 'negative'">
              {{ metrics.deviation >= 0 ? '+' : '' }}{{ metrics.deviation }}%
            </div>
            <div class="metric-label">偏差</div>
          </div>
        </div>

        <div class="metric-card">
          <div class="metric-icon red">
            <el-icon><Warning /></el-icon>
          </div>
          <div class="metric-info">
            <div class="metric-value">{{ metrics.overdueCount }}</div>
            <div class="metric-label">延期任务</div>
          </div>
        </div>

        <div class="metric-card">
          <div class="metric-icon gray">
            <el-icon><Calendar /></el-icon>
          </div>
          <div class="metric-info">
            <div class="metric-value">{{ metrics.avgOverdueDays }}</div>
            <div class="metric-label">平均延期天数</div>
          </div>
        </div>
      </div>

      <div class="charts-section">
        <div class="chart-card">
          <h3>计划vs实际工时对比</h3>
          <div class="chart-container" ref="barChartRef"></div>
        </div>

        <div class="chart-card">
          <h3>标签耗时占比</h3>
          <div class="chart-container" ref="pieChartRef"></div>
        </div>
      </div>

      <div class="weekly-report-section">
        <div class="section-header">
          <h3>自动生成周报</h3>
          <el-button size="small" @click="copyReport">
            <el-icon><CopyDocument /></el-icon>
            一键复制
          </el-button>
        </div>

        <div class="report-editor">
          <el-input
            v-model="weeklyReport"
            type="textarea"
            :rows="10"
            placeholder="周报内容..."
          />
        </div>

        <div class="report-actions">
          <el-button @click="generateWeeklyReport">
            <el-icon><Refresh /></el-icon>
            重新生成
          </el-button>
          <el-button type="primary" @click="exportMarkdown">
            <el-icon><Download /></el-icon>
            导出Markdown
          </el-button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted, nextTick } from 'vue'
import { ElMessage } from 'element-plus'
import {
  List, Check, PieChart, Clock, Timer, TrendCharts, Warning, Calendar,
  Picture, Document, FolderOpened, CopyDocument, Refresh, Download
} from '@element-plus/icons-vue'
import { apiService } from '@/services/api'

const dateRangeType = ref('week')
const customDateRange = ref([])
const barChartRef = ref(null)
const pieChartRef = ref(null)

const metrics = reactive({
  total: 0,
  completed: 0,
  completionRate: 0,
  plannedHours: 0,
  actualHours: 0,
  deviation: 0,
  overdueCount: 0,
  avgOverdueDays: 0
})

const weeklyReport = ref('')

const tagDistribution = ref([])

const barData = ref({ planned: [], actual: [], labels: [] })

const loadReviewData = async () => {
  try {
    let dateFrom, dateTo

    const formatLocalDate = date => {
      const year = date.getFullYear()
      const month = String(date.getMonth() + 1).padStart(2, '0')
      const day = String(date.getDate()).padStart(2, '0')
      return `${year}-${month}-${day}`
    }

    if (dateRangeType.value === 'week') {
      const now = new Date()
      const dayOfWeek = now.getDay() || 7
      const start = new Date(now)
      start.setDate(now.getDate() - dayOfWeek + 1)
      const end = new Date(start)
      end.setDate(start.getDate() + 6)
      dateFrom = formatLocalDate(start)
      dateTo = formatLocalDate(end)
    } else if (dateRangeType.value === 'month') {
      const now = new Date()
      dateFrom = formatLocalDate(new Date(now.getFullYear(), now.getMonth(), 1))
      dateTo = formatLocalDate(new Date(now.getFullYear(), now.getMonth() + 1, 0))
    } else if (customDateRange.value) {
      dateFrom = customDateRange.value[0]
      dateTo = customDateRange.value[1]
    }

    const data = await apiService.personalPlan.getReviewStats({
      date_from: dateFrom,
      date_to: dateTo
    })

    Object.assign(metrics, {
      total: data.tasks_total ?? data.total ?? 0,
      completed: data.tasks_completed ?? data.completed ?? 0,
      completionRate: data.completionRate ?? data.completion_rate ?? 0,
      plannedHours: data.planned_hours || 0,
      actualHours: data.actual_hours || 0,
      deviation: data.deviation || 0,
      overdueCount: data.overdue_count ?? data.tasks_overdue ?? 0,
      avgOverdueDays: data.avg_overdue_days || 0
    })
    const daily = Array.isArray(data.daily) ? data.daily : []
    barData.value = {
      labels: daily.map(item => item.label || item.date),
      planned: daily.map(item => item.planned_hours || 0),
      actual: daily.map(item => item.actual_hours || 0)
    }
    const byType = data.by_type && typeof data.by_type === 'object' ? data.by_type : {}
    const tags = Object.entries(byType).map(([name, value]) => ({
      name: name || '未分类',
      hours: Math.round(((value.minutes || 0) / 60) * 10) / 10
    })).filter(item => item.hours > 0)
    const totalMinutes = tags.reduce((sum, item) => sum + item.hours, 0)
    tagDistribution.value = tags.map(item => ({
      ...item,
      percentage: totalMinutes ? Math.round(item.hours / totalMinutes * 1000) / 10 : 0
    }))

    generateWeeklyReport()
    await nextTick()
    initCharts()
  } catch (error) {
    console.error('加载复盘数据失败:', error)
    ElMessage.error(error.response?.data?.error || error.response?.data?.message || '加载复盘数据失败')
  }
}

const generateWeeklyReport = () => {
  const completedTasks = metrics.completed
  const totalTasks = metrics.total
  const completionRate = metrics.completionRate

  weeklyReport.value = `工作总结

一、任务完成情况
当前区间计划任务 ${totalTasks} 项，已完成 ${completedTasks} 项，完成率 ${completionRate}%。

二、已完成工作（请补充具体事项）


三、未完成原因（请补充）


四、工时统计
计划工时：${metrics.plannedHours}小时
实际耗时：${metrics.actualHours}小时
偏差：${metrics.deviation >= 0 ? '+' : ''}${metrics.deviation}%

五、下周计划（请补充）


六、风险与问题
${metrics.overdueCount > 0 ? `有 ${metrics.overdueCount} 个任务延期，平均延期 ${metrics.avgOverdueDays} 天，需要加强进度管理。` : '当前筛选区间暂无延期任务。'}
`
}

const copyReport = () => {
  navigator.clipboard.writeText(weeklyReport.value)
  ElMessage.success('已复制到剪贴板')
}

const downloadBlob = (blob, filename) => {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.setAttribute('download', filename)
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  URL.revokeObjectURL(url)
}

const exportReport = (format) => {
  const date = new Date().toISOString().slice(0, 10)
  if (format === 'pdf') {
    window.print()
    return
  }
  if (format === 'csv') {
    const csv = '\uFEFF' + weeklyReport.value.split('\n')
      .map(line => `"${String(line).replace(/"/g, '""')}"`)
      .join('\r\n')
    downloadBlob(new Blob([csv], { type: 'text/csv;charset=utf-8' }), `周报_${date}.csv`)
    ElMessage.success('CSV 已导出')
    return
  }
  if (format === 'image') {
    const lines = weeklyReport.value.split('\n')
    const canvas = document.createElement('canvas')
    const ctx = canvas.getContext('2d')
    const lineHeight = 24
    const padding = 32
    canvas.width = 900
    canvas.height = Math.max(240, lines.length * lineHeight + padding * 2)
    ctx.fillStyle = '#ffffff'
    ctx.fillRect(0, 0, canvas.width, canvas.height)
    ctx.fillStyle = '#1f2937'
    ctx.font = '16px sans-serif'
    lines.forEach((line, index) => {
      ctx.fillText(String(line).slice(0, 110), padding, padding + index * lineHeight)
    })
    canvas.toBlob((blob) => {
      if (blob) {
        downloadBlob(blob, `周报_${date}.png`)
        ElMessage.success('图片已导出')
      }
    }, 'image/png')
  }
}

const exportMarkdown = () => {
  const blob = new Blob([weeklyReport.value], { type: 'text/markdown' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `周报_${new Date().toISOString().split('T')[0]}.md`
  a.click()
  URL.revokeObjectURL(url)
  ElMessage.success('导出成功')
}

const initCharts = () => {
  if (barChartRef.value) {
    const hasBarData = barData.value.planned.some(value => value > 0) ||
      barData.value.actual.some(value => value > 0)
    if (!hasBarData) {
      barChartRef.value.innerHTML = '<div class="chart-empty">当前区间暂无工时数据</div>'
      return
    }
    const maxHours = Math.max(1, ...barData.value.planned, ...barData.value.actual)
    const barHeight = value => Math.max(value > 0 ? 4 : 0, Math.round(value / maxHours * 140))
    barChartRef.value.innerHTML = `
      <div style="display: flex; align-items: flex-end; justify-content: space-around; height: 200px; padding: 20px; overflow-x: auto;">
        ${barData.value.labels.map((label, i) => `
          <div style="display: flex; flex-direction: column; align-items: center; gap: 8px; min-width: 42px;">
            <div style="display: flex; gap: 4px; align-items: flex-end; height: 160px;">
              <div title="计划 ${barData.value.planned[i]} 小时" style="width: 18px; background: #409EFF; border-radius: 4px 4px 0 0; height: ${barHeight(barData.value.planned[i])}px;"></div>
              <div title="实际 ${barData.value.actual[i]} 小时" style="width: 18px; background: #67c23a; border-radius: 4px 4px 0 0; height: ${barHeight(barData.value.actual[i])}px;"></div>
            </div>
            <span style="font-size: 12px; color: #909399;">${label}</span>
          </div>
        `).join('')}
      </div>
      <div style="display: flex; justify-content: center; gap: 24px; margin-top: 12px;">
        <div style="display: flex; align-items: center; gap: 6px;">
          <div style="width: 12px; height: 12px; background: #409EFF; border-radius: 2px;"></div>
          <span style="font-size: 12px; color: #606266;">计划工时</span>
        </div>
        <div style="display: flex; align-items: center; gap: 6px;">
          <div style="width: 12px; height: 12px; background: #67c23a; border-radius: 2px;"></div>
          <span style="font-size: 12px; color: #606266;">实际耗时</span>
        </div>
      </div>
    `
  }

  if (pieChartRef.value) {
    if (tagDistribution.value.length === 0) {
      pieChartRef.value.innerHTML = '<div class="chart-empty">当前区间暂无标签工时</div>'
      return
    }
    const colors = ['#409EFF', '#67c23a', '#e6a23c', '#f56c6c', '#909399']
    let accumulatedPercentage = 0

    pieChartRef.value.innerHTML = `
      <div style="display: flex; align-items: center; padding: 20px; gap: 40px;">
        <div style="width: 140px; height: 140px; border-radius: 50%; background: conic-gradient(
          ${tagDistribution.value.map((tag, i) => {
            const start = accumulatedPercentage
            accumulatedPercentage += tag.percentage
            return `${colors[i % colors.length]} ${start}% ${accumulatedPercentage}%`
          }).join(', ')}
        );"></div>
        <div style="flex: 1; display: flex; flex-direction: column; gap: 8px;">
          ${tagDistribution.value.map((tag, i) => `
            <div style="display: flex; align-items: center; gap: 8px;">
              <div style="width: 12px; height: 12px; background: ${colors[i % colors.length]}; border-radius: 2px;"></div>
              <span style="flex: 1; font-size: 13px; color: #606266;">${tag.name}</span>
              <span style="font-size: 13px; color: #909399;">${tag.hours}小时 (${tag.percentage}%)</span>
            </div>
          `).join('')}
        </div>
      </div>
    `
  }
}

onMounted(() => {
  loadReviewData()
  setTimeout(initCharts, 100)
})
</script>

<style scoped>
.review-view {
  max-width: 1400px;
  margin: 0 auto;
}

.review-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 24px;
  flex-wrap: wrap;
  gap: 16px;
}

.header-left {
  display: flex;
  align-items: center;
  gap: 16px;
}

.header-right {
  display: flex;
  gap: 8px;
}

.metrics-cards {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 16px;
  margin-bottom: 24px;
}

.metric-card {
  background: #fff;
  border-radius: 12px;
  padding: 20px;
  display: flex;
  align-items: center;
  gap: 16px;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.08);
}

.metric-icon {
  width: 48px;
  height: 48px;
  border-radius: 12px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 24px;
  color: #fff;
}

.metric-icon.blue {
  background: linear-gradient(135deg, #7dd3fc 0%, #38bdf8 100%);
}

.metric-icon.green {
  background: linear-gradient(135deg, #67c23a 0%, #85ce61 100%);
}

.metric-icon.purple {
  background: linear-gradient(135deg, #9c27b0 0%, #e040fb 100%);
}

.metric-icon.orange {
  background: linear-gradient(135deg, #e6a23c 0%, #f56c6c 100%);
}

.metric-icon.cyan {
  background: linear-gradient(135deg, #409EFF 0%, #79bbff 100%);
}

.metric-icon.red {
  background: linear-gradient(135deg, #f56c6c 0%, #f78989 100%);
}

.metric-icon.gray {
  background: linear-gradient(135deg, #909399 0%, #c0c4cc 100%);
}

.metric-info {
  flex: 1;
}

.metric-value {
  font-size: 28px;
  font-weight: 600;
  color: #303133;
  line-height: 1;
}

.metric-value.positive {
  color: #67c23a;
}

.metric-value.negative {
  color: #f56c6c;
}

.metric-label {
  font-size: 13px;
  color: #909399;
  margin-top: 4px;
}

.charts-section {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 24px;
  margin-bottom: 24px;
}

.chart-card {
  background: #fff;
  border-radius: 12px;
  padding: 20px;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.08);
}

.chart-card h3 {
  margin: 0 0 16px 0;
  font-size: 16px;
  font-weight: 600;
  color: #303133;
}

.chart-container {
  min-height: 240px;
}

.chart-empty {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 220px;
  color: #909399;
  font-size: 13px;
}

.weekly-report-section {
  background: #fff;
  border-radius: 12px;
  padding: 20px;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.08);
}

.section-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 16px;
}

.section-header h3 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: #303133;
}

.report-editor {
  margin-bottom: 16px;
}

.report-actions {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
}

@media screen and (max-width: 1200px) {
  .metrics-cards {
    grid-template-columns: repeat(2, 1fr);
  }

  .charts-section {
    grid-template-columns: 1fr;
  }
}

@media screen and (max-width: 768px) {
  .metrics-cards {
    grid-template-columns: 1fr;
  }

  .review-header {
    flex-direction: column;
    align-items: flex-start;
  }
}
</style>
