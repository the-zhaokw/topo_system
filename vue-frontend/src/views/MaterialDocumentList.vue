<template>
  <div class="erp-page">
    <div class="erp-page-header">
      <div class="erp-header-title">
        <div class="erp-header-icon"><el-icon><component :is="isReceipt ? 'BottomLeft' : 'TopRight'" /></el-icon></div>
        <div><h1>{{ isReceipt ? '采购收货单' : '销售发货单' }}</h1><p>{{ isReceipt ? '采购入库单据与库存流水' : '销售出库单据与库存流水' }}</p></div>
      </div>
    </div>
    <el-card class="erp-card">
      <template #header><div class="erp-card-header"><span class="erp-card-title"><el-icon><List /></el-icon> {{ isReceipt ? '收货单列表' : '发货单列表' }}</span><span class="erp-muted">共 {{ pagination.total }} 条</span></div></template>
      <el-table :data="rows" v-loading="loading" stripe border>
        <el-table-column prop="no" :label="isReceipt ? '收货单号' : '发货单号'" width="170" />
        <el-table-column prop="date" :label="isReceipt ? '收货日期' : '发货日期'" width="150"><template #default="{ row }">{{ shortDate(row.date) }}</template></el-table-column>
        <el-table-column prop="warehouse_id" label="仓库ID" width="100" align="center" />
        <el-table-column prop="total_amount" label="单据金额" min-width="140" align="right"><template #default="{ row }"><span class="erp-amount">{{ money(row.total_amount) }}</span></template></el-table-column>
        <el-table-column label="状态" width="110" align="center"><template #default><el-tag type="success" size="small" effect="light">已确认</el-tag></template></el-table-column>
        <el-table-column label="操作" width="100" align="center" fixed="right"><template #default="{ row }"><el-button link type="primary" size="small" @click="openDetail(row)">查看明细</el-button></template></el-table-column>
        <template #empty><div class="erp-empty">{{ isReceipt ? '暂无收货单，请在采购订单中执行收货' : '暂无发货单，请在销售订单中执行发货' }}</div></template>
      </el-table>
      <div class="erp-pagination"><el-pagination v-model:current-page="pagination.page" v-model:page-size="pagination.per_page" :total="pagination.total" :page-sizes="[10,20,50]" layout="total, sizes, prev, pager, next" @current-change="load" @size-change="load" /></div>
    </el-card>

    <el-drawer v-model="detailVisible" :title="detail.no || '单据详情'" size="52%">
      <el-descriptions :column="2" border>
        <el-descriptions-item :label="isReceipt ? '收货单号' : '发货单号'">{{ detail.no }}</el-descriptions-item>
        <el-descriptions-item :label="isReceipt ? '收货日期' : '发货日期'">{{ shortDate(detail.date) }}</el-descriptions-item>
        <el-descriptions-item label="仓库ID">{{ detail.warehouse_id }}</el-descriptions-item>
        <el-descriptions-item label="金额"><span class="erp-amount">{{ money(detail.total_amount) }}</span></el-descriptions-item>
        <el-descriptions-item label="备注">{{ detail.remark || '-' }}</el-descriptions-item>
      </el-descriptions>
      <div class="erp-section-title" style="margin-top:20px">单据明细</div>
      <el-table :data="detail.items || []" size="small" border>
        <el-table-column prop="material_code" label="物料编码" width="120" />
        <el-table-column prop="material_name" label="物料名称" min-width="150" />
        <el-table-column prop="batch_no" label="批次" width="120" />
        <el-table-column prop="quantity" label="数量" width="100" align="right" />
        <el-table-column prop="unit_cost" label="成本单价" width="110" align="right" />
        <el-table-column prop="amount" label="金额" width="120" align="right" />
      </el-table>
    </el-drawer>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import materialsService from '@/services/materials'
import { formatCalendarDate } from '@/utils/dateUtils'

const route = useRoute()
const isReceipt = computed(() => String(route.path).includes('goods-receipts'))
const rows = ref([])
const loading = ref(false)
const detail = ref({})
const detailVisible = ref(false)
const pagination = reactive({ page: 1, per_page: 20, total: 0 })

const money = (v) => `¥ ${Number(v || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2 })}`
const shortDate = (v) => v ? formatCalendarDate(v) : '-'
const normalize = (row) => ({
  ...row,
  no: row.gr_no || row.dn_no,
  date: row.receipt_date || row.delivery_date,
})
const load = async () => {
  loading.value = true
  try {
    const result = isReceipt.value
      ? await materialsService.getGoodsReceipts({ page: pagination.page, per_page: pagination.per_page })
      : await materialsService.getDeliveryNotes({ page: pagination.page, per_page: pagination.per_page })
    rows.value = (result.items || []).map(normalize)
    pagination.total = result.total || 0
  } catch (e) { ElMessage.error('加载单据失败：' + e.message) }
  finally { loading.value = false }
}
const openDetail = async (row) => {
  try {
    const detailData = isReceipt.value
      ? await materialsService.getGoodsReceipt(row.id)
      : await materialsService.getDeliveryNote(row.id)
    detail.value = normalize(detailData)
    detailVisible.value = true
  } catch (e) { ElMessage.error('加载详情失败：' + e.message) }
}
watch(() => route.path, () => {
  detailVisible.value = false
  detail.value = {}
  pagination.page = 1
  load()
})

onMounted(load)
</script>
