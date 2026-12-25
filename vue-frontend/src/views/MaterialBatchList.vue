<template>
  <div class="erp-page">
    <div class="erp-page-header">
      <div class="erp-header-title">
        <div class="erp-header-icon"><el-icon><CollectionTag /></el-icon></div>
        <div><h1>批次与效期管理</h1><p>批次追溯、临期预警与库存批次维护</p></div>
      </div>
      <div class="erp-header-actions"><el-button type="primary" class="btn-gradient" @click="openCreate"><el-icon><Plus /></el-icon> 新增批次</el-button></div>
    </div>

    <el-card class="erp-card">
      <template #header><div class="erp-card-header"><span class="erp-card-title"><el-icon><List /></el-icon> 批次列表</span><span class="erp-muted">共 {{ pagination.total }} 条</span></div></template>
      <el-form inline class="erp-toolbar">
        <el-form-item label="物料"><el-select v-model="filters.material_id" clearable filterable placeholder="全部" style="width:200px"><el-option v-for="m in materials" :key="m.id" :label="`${m.code} ${m.name}`" :value="m.id" /></el-select></el-form-item>
        <el-form-item label="状态"><el-select v-model="filters.status" clearable placeholder="全部" style="width:130px"><el-option label="正常" value="active" /><el-option label="过期" value="expired" /><el-option label="冻结" value="blocked" /></el-select></el-form-item>
        <el-form-item label="临期天数"><el-input-number v-model="filters.expiring_days" :min="0" placeholder="全部" style="width:140px" /></el-form-item>
        <el-form-item><el-button type="primary" @click="load"><el-icon><Search /></el-icon> 查询</el-button><el-button @click="reset">重置</el-button></el-form-item>
      </el-form>
      <el-table :data="rows" v-loading="loading" stripe border>
        <el-table-column prop="batch_no" label="批次号" width="150" />
        <el-table-column prop="material_code" label="物料编码" width="130" />
        <el-table-column prop="material_name" label="物料名称" min-width="160" show-overflow-tooltip />
        <el-table-column prop="warehouse_name" label="仓库" width="130" />
        <el-table-column prop="quantity" label="批次数量" width="110" align="right" />
        <el-table-column prop="manufacture_date" label="生产日期" width="125"><template #default="{ row }">{{ shortDate(row.manufacture_date) }}</template></el-table-column>
        <el-table-column prop="expiry_date" label="有效期至" width="125"><template #default="{ row }">{{ shortDate(row.expiry_date) }}</template></el-table-column>
        <el-table-column label="效期" width="120" align="center"><template #default="{ row }"><el-tag :type="expiryType(row)" size="small" effect="light">{{ expiryText(row) }}</el-tag></template></el-table-column>
        <el-table-column label="操作" width="150" align="center" fixed="right">
          <template #default="{ row }"><el-button link type="primary" size="small" @click="openEdit(row)">编辑</el-button><el-button link type="danger" size="small" @click="remove(row)">删除</el-button></template>
        </el-table-column>
        <template #empty><div class="erp-empty">暂无批次数据</div></template>
      </el-table>
      <div class="erp-pagination"><el-pagination v-model:current-page="pagination.page" v-model:page-size="pagination.per_page" :total="pagination.total" :page-sizes="[10,20,50]" layout="total, sizes, prev, pager, next" @current-change="load" @size-change="load" /></div>
    </el-card>

    <el-dialog v-model="dialogVisible" :title="editing ? '编辑批次' : '新增批次'" width="620px">
      <el-form :model="form" :rules="rules" ref="formRef" label-width="100px">
        <el-form-item label="物料" prop="material_id"><el-select v-model="form.material_id" filterable style="width:100%"><el-option v-for="m in materials" :key="m.id" :label="`${m.code} ${m.name}`" :value="m.id" /></el-select></el-form-item>
        <el-form-item label="批次号" prop="batch_no"><el-input v-model="form.batch_no" /></el-form-item>
        <el-form-item label="仓库"><el-select v-model="form.warehouse_id" clearable style="width:100%"><el-option v-for="w in warehouses" :key="w.id" :label="w.name" :value="w.id" /></el-select></el-form-item>
        <el-form-item label="库位"><el-select v-model="form.location_id" clearable filterable style="width:100%"><el-option v-for="l in locationsByWarehouse" :key="l.id" :label="l.name" :value="l.id" /></el-select></el-form-item>
        <el-form-item label="批次数量"><el-input-number v-model="form.quantity" :min="0" :precision="2" style="width:100%" /></el-form-item>
        <el-form-item label="生产日期"><el-date-picker v-model="form.manufacture_date" type="date" value-format="YYYY-MM-DD" style="width:100%" /></el-form-item>
        <el-form-item label="有效期至"><el-date-picker v-model="form.expiry_date" type="date" value-format="YYYY-MM-DD" style="width:100%" /></el-form-item>
        <el-form-item label="状态"><el-select v-model="form.status" style="width:100%"><el-option label="正常" value="active" /><el-option label="过期" value="expired" /><el-option label="冻结" value="blocked" /></el-select></el-form-item>
        <el-form-item label="备注"><el-input v-model="form.remark" type="textarea" :rows="2" /></el-form-item>
      </el-form>
      <template #footer><el-button @click="dialogVisible=false">取消</el-button><el-button type="primary" @click="save">保存</el-button></template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import materialsService from '@/services/materials'

const rows = ref([]); const loading = ref(false)
const materials = ref([]); const warehouses = ref([]); const locations = ref([])
const filters = reactive({ material_id: null, status: '', expiring_days: null })
const pagination = reactive({ page: 1, per_page: 20, total: 0 })
const dialogVisible = ref(false); const editing = ref(false); const formRef = ref(null)
const blank = () => ({ material_id: null, batch_no: '', warehouse_id: null, location_id: null, quantity: 0, manufacture_date: '', expiry_date: '', status: 'active', remark: '' })
const form = reactive(blank())
const rules = { material_id: [{ required: true, message: '请选择物料', trigger: 'change' }], batch_no: [{ required: true, message: '请输入批次号', trigger: 'blur' }] }
const locationsByWarehouse = computed(() => locations.value.filter((l) => !form.warehouse_id || l.warehouse_id === form.warehouse_id))

const shortDate = (v) => v ? String(v).slice(0, 10) : '-'
const expiryText = (row) => {
  if (row.status === 'expired') return '已过期'
  if (row.days_left === null || row.days_left === undefined) return '无有效期'
  if (row.days_left < 0) return '已过期'
  if (row.days_left <= 30) return `临期 ${row.days_left} 天`
  return `剩余 ${row.days_left} 天`
}
const expiryType = (row) => {
  if (row.status === 'expired' || (row.days_left !== null && row.days_left < 0)) return 'danger'
  if (row.days_left !== null && row.days_left <= 30) return 'warning'
  return 'success'
}
const load = async () => {
  loading.value = true
  try {
    const params = { page: pagination.page, per_page: pagination.per_page }
    Object.entries(filters).forEach(([k, v]) => { if (v) params[k] = v })
    const result = await materialsService.getBatches(params)
    rows.value = result.items || []; pagination.total = result.total || 0
  } catch (e) { ElMessage.error('加载批次失败：' + e.message) }
  finally { loading.value = false }
}
const reset = () => { filters.material_id = null; filters.status = ''; filters.expiring_days = null; pagination.page = 1; load() }
const openCreate = () => { editing.value = false; Object.assign(form, blank()); dialogVisible.value = true }
const openEdit = (row) => { editing.value = true; Object.assign(form, { ...row }); dialogVisible.value = true }
const save = async () => {
  await formRef.value.validate()
  try {
    editing.value ? await materialsService.updateBatch(form.id, form) : await materialsService.createBatch(form)
    ElMessage.success('保存成功'); dialogVisible.value = false; load()
  } catch (e) { ElMessage.error('保存失败：' + e.message) }
}
const remove = async (row) => {
  try { await ElMessageBox.confirm(`确定删除批次 ${row.batch_no}？`, '提示', { type: 'warning' }); await materialsService.deleteBatch(row.id); ElMessage.success('删除成功'); load() }
  catch (e) { if (e !== 'cancel') ElMessage.error('删除失败：' + e.message) }
}
onMounted(async () => {
  try {
    materials.value = await materialsService.getMaterials({ per_page: 200 })
    warehouses.value = await materialsService.getWarehouses()
    locations.value = await materialsService.getLocations()
  } catch (e) { ElMessage.error('加载基础数据失败') }
  load()
})
</script>
