<template>
  <div class="erp-page">
    <div class="erp-page-header animate-fade-in-down">
      <div class="erp-header-title">
        <div class="erp-header-icon"><el-icon><DataBoard /></el-icon></div>
        <div>
          <h1>物料管理工作台</h1>
          <p>采购 · 库存 · 销售 全链路经营概览</p>
        </div>
      </div>
      <div class="erp-header-actions">
        <el-button @click="loadData" :loading="loading"><el-icon><Refresh /></el-icon> 刷新</el-button>
        <el-button type="primary" class="btn-gradient" @click="$router.push('/materials/list')">
          <el-icon><Goods /></el-icon> 物料主数据
        </el-button>
      </div>
    </div>

    <div class="erp-stats animate-fade-in-up">
      <el-row :gutter="14">
        <el-col v-for="card in cards" :key="card.label" :xs="12" :sm="8" :md="6" :lg="4">
          <div class="erp-stat-card" @click="card.path && $router.push(card.path)" :style="card.path ? 'cursor:pointer' : ''">
            <div class="erp-stat-icon" :class="card.tone"><el-icon><component :is="card.icon" /></el-icon></div>
            <div>
              <div class="erp-stat-value">{{ card.value }}</div>
              <div class="erp-stat-label">{{ card.label }}</div>
            </div>
          </div>
        </el-col>
      </el-row>
    </div>

    <el-row :gutter="14" class="animate-fade-in-up delay-200">
      <el-col :xs="24" :lg="16">
        <el-card class="erp-card" shadow="never">
          <template #header>
            <div class="erp-card-header">
              <span class="erp-card-title"><el-icon><TrendCharts /></el-icon> 采购 / 销售趋势</span>
              <el-tag type="info" size="small">近 6 个月</el-tag>
            </div>
          </template>
          <div ref="trendChart" class="erp-chart"></div>
        </el-card>
      </el-col>
      <el-col :xs="24" :lg="8">
        <el-card class="erp-card" shadow="never">
          <template #header>
            <div class="erp-card-header">
              <span class="erp-card-title"><el-icon><Trophy /></el-icon> 库存价值 TOP 物料</span>
            </div>
          </template>
          <div ref="materialChart" class="erp-chart"></div>
        </el-card>
      </el-col>
    </el-row>

    <el-row :gutter="14" class="animate-fade-in-up delay-300" style="margin-top:14px">
      <el-col :xs="24" :lg="12">
        <el-card class="erp-card" shadow="never">
          <template #header>
            <div class="erp-card-header">
              <span class="erp-card-title"><el-icon><Bell /></el-icon> 待处理业务</span>
              <el-button link type="primary" @click="$router.push('/materials/purchase-orders')">查看采购订单</el-button>
            </div>
          </template>
          <el-table :data="data.pending_purchase || []" size="small" v-loading="loading">
            <el-table-column prop="po_no" label="订单号" width="150" />
            <el-table-column prop="supplier_name" label="供应商" min-width="140" show-overflow-tooltip />
            <el-table-column prop="total_amount" label="金额" width="110" align="right">
              <template #default="{ row }"><span class="erp-amount">{{ money(row.total_amount) }}</span></template>
            </el-table-column>
            <el-table-column label="操作" width="90" align="center">
              <template #default="{ row }">
                <el-button link type="primary" size="small" @click="$router.push('/materials/purchase-orders')">去审批</el-button>
              </template>
            </el-table-column>
            <template #empty><div class="erp-empty">暂无待审批采购订单</div></template>
          </el-table>
        </el-card>
      </el-col>
      <el-col :xs="24" :lg="12">
        <el-card class="erp-card" shadow="never">
          <template #header>
            <div class="erp-card-header">
              <span class="erp-card-title"><el-icon><Warning /></el-icon> 系统提醒</span>
            </div>
          </template>
          <div class="alert-list">
            <div class="alert-item">
              <el-icon color="#dc2626"><WarningFilled /></el-icon>
              <span>库存低于安全库存的物料</span>
              <el-tag type="danger" effect="light" size="small">{{ kpi.low_stock }}</el-tag>
            </div>
            <div class="alert-item">
              <el-icon color="#d97706"><Calendar /></el-icon>
              <span>30 天内临期批次</span>
              <el-tag type="warning" effect="light" size="small">{{ kpi.expiring_batches }}</el-tag>
            </div>
            <div class="alert-item">
              <el-icon color="#2563eb"><ShoppingCart /></el-icon>
              <span>待审批采购申请</span>
              <el-tag type="primary" effect="light" size="small">{{ kpi.pending_requisition }}</el-tag>
            </div>
            <div class="alert-item">
              <el-icon color="#7c3aed"><Van /></el-icon>
              <span>待发货销售订单</span>
              <el-tag type="info" effect="light" size="small">{{ kpi.shipping }}</el-tag>
            </div>
            <div class="alert-item">
              <el-icon color="#059669"><User /></el-icon>
              <span>合作供应商</span>
              <el-tag type="success" effect="light" size="small">{{ kpi.supplier_count }}</el-tag>
            </div>
          </div>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup>
import { computed, onMounted, onBeforeUnmount, ref, nextTick } from 'vue'
import * as echarts from 'echarts'
import { ElMessage } from 'element-plus'
import materialsService from '@/services/materials'

const loading = ref(false)
const data = ref({})
const trendChart = ref(null)
const materialChart = ref(null)
let trendInstance = null
let materialInstance = null

const kpi = computed(() => data.value.kpi || {})
const money = (value) => `¥ ${Number(value || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`

const cards = computed(() => [
  { label: '物料总数', value: kpi.value.material_count || 0, icon: 'Box', tone: '', path: '/materials/list' },
  { label: '库存总价值', value: money(kpi.value.stock_value), icon: 'Money', tone: 'success' },
  { label: '库存预警', value: kpi.value.low_stock || 0, icon: 'Warning', tone: 'danger', path: '/materials/inventory' },
  { label: '待审批采购', value: kpi.value.pending_purchase || 0, icon: 'ShoppingCart', tone: 'warning', path: '/materials/purchase-orders' },
  { label: '本月采购额', value: money(kpi.value.month_purchase), icon: 'BottomLeft', tone: 'purple' },
  { label: '本月销售额', value: money(kpi.value.month_sales), icon: 'TopRight', tone: 'success' },
  { label: '待发货订单', value: kpi.value.shipping || 0, icon: 'Van', tone: 'warning', path: '/materials/sales-orders' },
  { label: '合作供应商', value: kpi.value.supplier_count || 0, icon: 'OfficeBuilding', tone: '', path: '/materials/suppliers' },
])

const renderCharts = async () => {
  await nextTick()
  if (!trendChart.value || !materialChart.value) return
  trendInstance = echarts.init(trendChart.value)
  trendInstance.setOption({
    tooltip: { trigger: 'axis', valueFormatter: (v) => money(v) },
    legend: { data: ['采购金额', '销售金额'], right: 10 },
    grid: { left: 60, right: 30, top: 50, bottom: 30 },
    xAxis: { type: 'category', data: (data.value.trend || []).map((i) => i.month) },
    yAxis: { type: 'value', name: '金额(元)' },
    series: [
      { name: '采购金额', type: 'line', smooth: true, symbolSize: 7,
        data: (data.value.trend || []).map((i) => i.purchase),
        itemStyle: { color: '#2563eb' }, areaStyle: { color: 'rgba(37,99,235,0.12)' } },
      { name: '销售金额', type: 'line', smooth: true, symbolSize: 7,
        data: (data.value.trend || []).map((i) => i.sales),
        itemStyle: { color: '#7c3aed' }, areaStyle: { color: 'rgba(124,58,237,0.10)' } },
    ],
  })
  materialInstance = echarts.init(materialChart.value)
  materialInstance.setOption({
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' }, valueFormatter: (v) => money(v) },
    grid: { left: 100, right: 30, top: 20, bottom: 30 },
    xAxis: { type: 'value' },
    yAxis: { type: 'category', data: (data.value.top_materials || []).map((i) => i.name).reverse() },
    series: [{
      type: 'bar', barWidth: 14,
      data: (data.value.top_materials || []).map((i) => i.value).reverse(),
      itemStyle: { borderRadius: [0, 8, 8, 0], color: '#2563eb' },
    }],
  })
}

const loadData = async () => {
  loading.value = true
  try {
    data.value = await materialsService.getErpDashboard()
    await renderCharts()
  } catch (error) {
    ElMessage.error('加载工作台数据失败：' + (error.message || ''))
  } finally {
    loading.value = false
  }
}

const onResize = () => {
  trendInstance?.resize()
  materialInstance?.resize()
}

onMounted(() => {
  loadData()
  window.addEventListener('resize', onResize)
})
onBeforeUnmount(() => {
  window.removeEventListener('resize', onResize)
  trendInstance?.dispose()
  materialInstance?.dispose()
})
</script>

<style scoped>
.alert-list { display: flex; flex-direction: column; gap: 12px; }
.alert-item { display: flex; align-items: center; gap: 10px; padding: 10px 12px; border-radius: 10px; background: #f8fafc; font-size: 13px; color: #334155; }
.alert-item .el-tag { margin-left: auto; }
</style>
