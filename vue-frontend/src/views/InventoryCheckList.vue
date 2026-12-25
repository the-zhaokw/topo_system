<template>
  <div class="erp-page">
    <div class="erp-page-header">
      <div class="erp-header-title">
        <div class="erp-header-icon"><el-icon><Files /></el-icon></div>
        <div><h1>库存盘点</h1><p>全盘 / 循环盘点，差异记录与盘点进度跟踪</p></div>
      </div>
      <div class="erp-header-actions"><el-button type="primary" class="btn-gradient" @click="openCreate"><el-icon><Plus /></el-icon> 新建盘点</el-button></div>
    </div>

    <el-row :gutter="14" class="erp-stats">
      <el-col v-for="item in summary" :key="item.label" :xs="12" :md="6">
        <div class="erp-stat-card"><div class="erp-stat-icon" :class="item.tone"><el-icon><component :is="item.icon" /></el-icon></div><div><div class="erp-stat-value">{{ item.value }}</div><div class="erp-stat-label">{{ item.label }}</div></div></div>
      </el-col>
    </el-row>

    <el-card class="erp-card">
      <template #header><div class="erp-card-header"><span class="erp-card-title"><el-icon><List /></el-icon> 盘点单</span><span class="erp-muted">共 {{ pagination.total }} 条</span></div></template>
      <el-form inline class="erp-toolbar">
        <el-form-item label="仓库"><el-select v-model="filters.warehouse_id" clearable placeholder="全部" style="width:180px"><el-option v-for="w in warehouses" :key="w.id" :label="w.name" :value="w.id" /></el-select></el-form-item>
        <el-form-item label="盘点类型"><el-select v-model="filters.check_type" clearable placeholder="全部" style="width:140px"><el-option label="全盘" value="full" /><el-option label="循环盘点" value="cycle" /></el-select></el-form-item>
        <el-form-item label="状态"><el-select v-model="filters.status" clearable placeholder="全部" style="width:140px"><el-option label="草稿" value="draft" /><el-option label="盘点中" value="counting" /><el-option label="已完成" value="completed" /></el-select></el-form-item>
        <el-form-item><el-button type="primary" @click="load"><el-icon><Search /></el-icon> 查询</el-button><el-button @click="reset">重置</el-button></el-form-item>
      </el-form>
      <el-table :data="rows" v-loading="loading" stripe border>
        <el-table-column prop="check_number" label="盘点单号" width="170"><template #default="{ row }">{{ row.check_number || row.check_no }}</template></el-table-column>
        <el-table-column label="仓库" min-width="140"><template #default="{ row }">{{ warehouseName(row.warehouse_id) }}</template></el-table-column>
        <el-table-column label="盘点类型" width="120"><template #default="{ row }">{{ row.check_type === 'full' ? '全盘' : '循环盘点' }}</template></el-table-column>
        <el-table-column label="盘点日期" width="130"><template #default="{ row }">{{ shortDate(row.check_date) }}</template></el-table-column>
        <el-table-column prop="total_items" label="盘点项数" width="100" align="center" />
        <el-table-column label="进度" min-width="160"><template #default="{ row }"><el-progress :percentage="progress(row)" :stroke-width="8" /></template></el-table-column>
        <el-table-column label="状态" width="100" align="center"><template #default="{ row }"><el-tag :type="statusType(row.status)" size="small" effect="light">{{ statusName(row.status) }}</el-tag></template></el-table-column>
        <el-table-column label="操作" width="240" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openDetail(row)">录入盘点</el-button>
            <el-button v-if="row.status === 'draft'" link type="danger" size="small" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
        <template #empty><div class="erp-empty">暂无盘点单</div></template>
      </el-table>
      <div class="erp-pagination"><el-pagination v-model:current-page="pagination.page" v-model:page-size="pagination.per_page" :total="pagination.total" :page-sizes="[10,20,50]" layout="total, sizes, prev, pager, next" @current-change="load" @size-change="load" /></div>
    </el-card>

    <el-dialog v-model="createDialog" title="新建盘点单" width="480px">
      <el-form :model="createForm" :rules="rules" ref="createFormRef" label-width="100px">
        <el-form-item label="盘点仓库" prop="warehouse_id"><el-select v-model="createForm.warehouse_id" style="width:100%"><el-option v-for="w in warehouses" :key="w.id" :label="w.name" :value="w.id" /></el-select></el-form-item>
        <el-form-item label="盘点类型" prop="check_type"><el-select v-model="createForm.check_type" style="width:100%"><el-option label="全盘（全部物料）" value="full" /><el-option label="循环盘点（抽样）" value="cycle" /></el-select></el-form-item>
        <el-form-item label="盘点日期" prop="check_date"><el-date-picker v-model="createForm.check_date" type="date" value-format="YYYY-MM-DD" style="width:100%" /></el-form-item>
      </el-form>
      <template #footer><el-button @click="createDialog=false">取消</el-button><el-button type="primary" :loading="saving" @click="create">生成盘点单</el-button></template>
    </el-dialog>

    <el-drawer v-model="detailVisible" :title="`盘点录入 - ${detail.check?.check_number || detail.check?.check_no || ''}`" size="65%">
      <template #header>
        <div class="erp-card-header">
          <span>盘点录入 - {{ detail.check?.check_number || detail.check?.check_no }}</span>
          <el-button v-if="detail.check?.status !== 'completed'" type="primary" size="small" :loading="saving" @click="saveDetails()">保存盘点结果</el-button>
        </div>
      </template>
      <el-alert v-if="detail.check?.status === 'draft'" type="warning" :closable="false" title="保存后盘点单进入盘点中状态；录入全部实际数量后可点击「完成盘点」。" style="margin-bottom:14px" />
      <el-table :data="detail.details || []" size="small" border max-height="520">
        <el-table-column prop="material_id" label="物料ID" width="90" />
        <el-table-column prop="system_quantity" label="系统数量" width="120" align="right" />
        <el-table-column label="实际数量" width="150">
          <template #default="{ row }"><el-input-number v-model="row.actual_quantity" :min="0" :precision="2" size="small" style="width:100%" :disabled="detail.check?.status === 'completed'" @change="row._counted = true" /></template>
        </el-table-column>
        <el-table-column label="差异" width="110" align="right"><template #default="{ row }"><span v-if="row.actual_quantity === null || row.actual_quantity === undefined" class="erp-muted">待录入</span><span v-else :class="diffClass(row)">{{ diff(row) }}</span></template></el-table-column>
        <el-table-column prop="reason" label="差异原因" min-width="150">
          <template #default="{ row }"><el-input v-model="row.reason" size="small" placeholder="选填" :disabled="detail.check?.status === 'completed'" /></template>
        </el-table-column>
      </el-table>
      <div v-if="detail.check && detail.check.status !== 'completed'" class="erp-toolbar" style="margin-top:16px">
        <el-button type="success" @click="complete">完成盘点</el-button>
      </div>
    </el-drawer>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import materialsService from '@/services/materials'
import { formatCalendarDate, todayCalendarDate } from '@/utils/dateUtils'

const rows = ref([]); const loading = ref(false); const saving = ref(false)
const warehouses = ref([])
const filters = reactive({ warehouse_id: null, check_type: '', status: '' })
const pagination = reactive({ page: 1, per_page: 20, total: 0 })
const createDialog = ref(false); const createFormRef = ref(null)
const createForm = reactive({ warehouse_id: null, check_type: 'full', check_date: todayCalendarDate() })
const rules = { warehouse_id: [{ required: true, message: '请选择仓库', trigger: 'change' }], check_date: [{ required: true, message: '请选择日期', trigger: 'change' }] }
const detail = ref({}); const detailVisible = ref(false)

const statusName = (s) => ({ draft: '草稿', counting: '盘点中', completed: '已完成' }[s] || s)
const statusType = (s) => ({ draft: 'info', counting: 'warning', completed: 'success' }[s] || 'info')
const shortDate = (v) => v ? formatCalendarDate(v) : '-'
const warehouseName = (id) => warehouses.value.find((w) => w.id === id)?.name || `仓库 ${id}`
const progress = (row) => row.total_items ? Math.round((row.checked_items || 0) / row.total_items * 100) : 0
const diff = (row) => Number(row.actual_quantity || 0) - Number(row.system_quantity || 0)
const diffClass = (row) => diff(row) < 0 ? 'erp-danger-text' : (diff(row) > 0 ? 'erp-success-text' : '')
const summary = computed(() => [
  { label: '盘点单总数', value: pagination.total, icon: 'Files', tone: '' },
  { label: '进行中', value: rows.value.filter((r) => r.status === 'counting').length, icon: 'Loading', tone: 'warning' },
  { label: '已完成', value: rows.value.filter((r) => r.status === 'completed').length, icon: 'CircleCheck', tone: 'success' },
  { label: '盘点物料项', value: rows.value.reduce((s, r) => s + Number(r.total_items || 0), 0), icon: 'Box', tone: 'purple' },
])

const load = async () => {
  loading.value = true
  try {
    const params = { page: pagination.page, per_page: pagination.per_page }
    Object.entries(filters).forEach(([k, v]) => { if (v) params[k] = v })
    const result = await materialsService.getInventoryChecks(params)
    rows.value = result.checks || []
    pagination.total = result.total || 0
  } catch (e) { ElMessage.error('加载盘点单失败：' + e.message) }
  finally { loading.value = false }
}
const reset = () => { filters.warehouse_id = null; filters.check_type = ''; filters.status = ''; pagination.page = 1; load() }
const openCreate = () => { createDialog.value = true }
const create = async () => {
  await createFormRef.value.validate()
  saving.value = true
  try {
    await materialsService.createInventoryCheck(createForm)
    ElMessage.success('盘点单已生成'); createDialog.value = false; load()
  } catch (e) { ElMessage.error('创建失败：' + e.message) }
  finally { saving.value = false }
}
const openDetail = async (row) => {
  try {
    const data = await materialsService.getInventoryCheck(row.id)
    detail.value = {
      ...data,
      details: (data.details || []).map(item => ({
        ...item,
        _counted: item.actual_quantity !== null && item.actual_quantity !== undefined
      }))
    }
    detailVisible.value = true
  } catch (e) { ElMessage.error('加载盘点明细失败：' + e.message) }
}
const saveDetails = async (status = null) => {
  const allDetails = detail.value.details || []
  if (status === 'completed') {
    const missing = allDetails.filter(d => !d._counted && (d.actual_quantity === null || d.actual_quantity === undefined))
    if (missing.length) {
      ElMessage.warning(`还有 ${missing.length} 项未录入实盘数量，不能完成盘点`)
      return
    }
  }
  saving.value = true
  try {
    const payload = {
      details: allDetails
        .filter(d => d._counted || (d.actual_quantity !== null && d.actual_quantity !== undefined))
        .map((d) => ({ id: d.id, actual_quantity: Number(d.actual_quantity), reason: d.reason })),
    }
    payload.status = status === 'completed' ? 'completed' : 'counting'
    await materialsService.updateInventoryCheck(detail.value.check.id, payload)
    ElMessage.success(status === 'completed' ? '盘点已完成' : '保存成功')
    if (status === 'completed') {
      detailVisible.value = false
      load()
    } else {
      await openDetail(detail.value.check)
      load()
    }
  } catch (e) { ElMessage.error('保存失败：' + e.message) }
  finally { saving.value = false }
}
const complete = async () => {
  try {
    await ElMessageBox.confirm('确认完成盘点？完成后将不可再修改实际数量。', '提示', { type: 'warning' })
    await saveDetails('completed')
  } catch (e) { if (e !== 'cancel') ElMessage.error('操作失败：' + e.message) }
}
const remove = async (row) => {
  try {
    await ElMessageBox.confirm('确定删除该草稿盘点单？', '提示', { type: 'warning' })
    await materialsService.deleteInventoryCheck(row.id); ElMessage.success('删除成功'); load()
  } catch (e) { if (e !== 'cancel') ElMessage.error('删除失败：' + e.message) }
}
onMounted(async () => {
  try { warehouses.value = await materialsService.getWarehouses() } catch (e) { ElMessage.error('加载仓库失败') }
  load()
})
</script>
