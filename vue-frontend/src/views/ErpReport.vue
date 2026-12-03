<template>
  <div class="erp-page">
    <div class="erp-page-header">
      <div class="erp-header-title">
        <div class="erp-header-icon"><el-icon><DataAnalysis /></el-icon></div>
        <div><h1>ERP 经营分析报表</h1><p>采购、销售、ABC 分类与库存账龄分析</p></div>
      </div>
      <div class="erp-header-actions"><el-button @click="load" :loading="loading"><el-icon><Refresh /></el-icon> 刷新数据</el-button></div>
    </div>

    <el-card class="erp-card">
      <el-tabs v-model="active" @tab-change="load">
        <el-tab-pane label="采购分析" name="procurement" />
        <el-tab-pane label="销售分析" name="sales" />
        <el-tab-pane label="ABC 分类" name="abc" />
        <el-tab-pane label="库存账龄" name="aging" />
      </el-tabs>
      <div ref="chartEl" class="erp-chart" style="height:340px"></div>
    </el-card>

    <el-card class="erp-card" style="margin-top:14px">
      <template #header><div class="erp-card-header"><span class="erp-card-title"><el-icon><Tickets /></el-icon> {{ title }}</span><span class="erp-muted">共 {{ rows.length }} 条</span></div></template>
      <el-table :data="rows" v-loading="loading" stripe border>
        <el-table-column prop="name" label="名称" min-width="200" show-overflow-tooltip />
        <el-table-column v-if="active === 'abc'" prop="code" label="物料编码" width="140" />
        <el-table-column v-if="active === 'procurement' || active === 'sales'" prop="orders" label="单据数" width="120" align="right" />
        <el-table-column v-if="active === 'abc'" prop="ratio" label="价值占比%" width="130" align="right" />
        <el-table-column v-if="active === 'aging'" prop="count" label="物料种类" width="130" align="right" />
        <el-table-column :label="valueLabel" min-width="150" align="right">
          <template #default="{ row }"><span class="erp-amount">{{ formatValue(row) }}</span></template>
        </el-table-column>
        <el-table-column v-if="active === 'abc'" prop="grade" label="分类" width="90" align="center">
          <template #default="{ row }"><el-tag :type="row.grade === 'A' ? 'danger' : (row.grade === 'B' ? 'warning' : 'info')" size="small">{{ row.grade }} 类</el-tag></template>
        </el-table-column>
        <template #empty><div class="erp-empty">暂无报表数据</div></template>
      </el-table>
    </el-card>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import * as echarts from 'echarts'
import { ElMessage } from 'element-plus'
import materialsService from '@/services/materials'

const active = ref('procurement')
const loading = ref(false)
const rows = ref([])
const chartEl = ref(null)
let chart = null

const titles = { procurement: '供应商采购分析', sales: '客户销售分析', abc: '物料 ABC 分类', aging: '库存账龄分析' }
const title = computed(() => titles[active.value])
const valueLabel = computed(() => active.value === 'aging' ? '库存数量' : (active.value === 'abc' ? '库存价值' : '金额'))
const formatValue = (row) => {
  const value = Number(row.value ?? row.amount ?? row.quantity ?? 0)
  return ['procurement', 'sales', 'abc'].includes(active.value)
    ? `¥ ${value.toLocaleString('zh-CN', { minimumFractionDigits: 2 })}`
    : value.toLocaleString('zh-CN')
}
const load = async () => {
  loading.value = true
  try {
    const result = await materialsService.getErpReport(active.value)
    rows.value = result.rows || []
    await nextTick()
    if (!chartEl.value) return
    chart?.dispose()
    chart = echarts.init(chartEl.value)
    chart.setOption({
      title: { text: title.value, left: 'center', textStyle: { fontSize: 15, color: '#1e293b' } },
      tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
      grid: { left: 90, right: 40, top: 55, bottom: 40 },
      xAxis: { type: 'value' },
      yAxis: { type: 'category', data: rows.value.map((r) => r.name).reverse() },
      series: [{
        type: 'bar', barMaxWidth: 22,
        data: rows.value.map((r) => Number(r.value ?? r.amount ?? r.quantity ?? 0)).reverse(),
        itemStyle: { borderRadius: [0, 8, 8, 0], color: active.value === 'sales' ? '#7c3aed' : '#2563eb' },
      }],
    })
  } catch (e) { ElMessage.error('加载报表失败：' + e.message) }
  finally { loading.value = false }
}
const onResize = () => chart?.resize()
onMounted(() => { load(); window.addEventListener('resize', onResize) })
onBeforeUnmount(() => { window.removeEventListener('resize', onResize); chart?.dispose() })
</script>
