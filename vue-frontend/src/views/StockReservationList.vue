<template>
  <div class="erp-page">
    <div class="erp-page-header">
      <div class="erp-header-title">
        <div class="erp-header-icon"><el-icon><Lock /></el-icon></div>
        <div><h1>库存预留</h1><p>订单锁库存与人工预留管理</p></div>
      </div>
      <div class="erp-header-actions"><el-button type="primary" class="btn-gradient" @click="openCreate"><el-icon><Plus /></el-icon> 新建预留</el-button></div>
    </div>

    <el-card class="erp-card">
      <template #header><div class="erp-card-header"><span class="erp-card-title"><el-icon><List /></el-icon> 预留记录</span><span class="erp-muted">共 {{ pagination.total }} 条</span></div></template>
      <el-form inline class="erp-toolbar">
        <el-form-item label="状态"><el-select v-model="filters.status" clearable placeholder="全部" style="width:140px"><el-option label="生效中" value="active" /><el-option label="已释放" value="released" /><el-option label="已履约" value="fulfilled" /></el-select></el-form-item>
        <el-form-item label="物料"><el-select v-model="filters.material_id" clearable filterable placeholder="全部" style="width:200px"><el-option v-for="m in materials" :key="m.id" :label="`${m.code} ${m.name}`" :value="m.id" /></el-select></el-form-item>
        <el-form-item><el-button type="primary" @click="load"><el-icon><Search /></el-icon> 查询</el-button><el-button @click="reset">重置</el-button></el-form-item>
      </el-form>
      <el-table :data="rows" v-loading="loading" stripe border>
        <el-table-column prop="material_code" label="物料编码" width="130" />
        <el-table-column prop="material_name" label="物料名称" min-width="170" show-overflow-tooltip />
        <el-table-column prop="warehouse_name" label="仓库" width="130" />
        <el-table-column prop="quantity" label="预留数量" width="120" align="right" />
        <el-table-column prop="reference_type" label="关联类型" width="140"><template #default="{ row }">{{ row.reference_type === 'sales_order' ? '销售订单' : (row.reference_type === 'manual' ? '人工预留' : row.reference_type) }}</template></el-table-column>
        <el-table-column prop="reference_no" label="关联单号" width="160" />
        <el-table-column label="状态" width="110" align="center"><template #default="{ row }"><el-tag :type="statusType(row.status)" size="small" effect="light">{{ statusName(row.status) }}</el-tag></template></el-table-column>
        <el-table-column prop="created_at" label="创建时间" width="160"><template #default="{ row }">{{ shortDate(row.created_at) }}</template></el-table-column>
        <el-table-column label="操作" width="180" align="center" fixed="right">
          <template #default="{ row }">
            <template v-if="row.status === 'active'">
              <el-button link type="success" size="small" @click="act(row,'fulfill')">履约</el-button>
              <el-button link type="warning" size="small" @click="act(row,'release')">释放</el-button>
            </template>
            <span v-else class="erp-muted">-</span>
          </template>
        </el-table-column>
        <template #empty><div class="erp-empty">暂无预留记录</div></template>
      </el-table>
      <div class="erp-pagination"><el-pagination v-model:current-page="pagination.page" v-model:page-size="pagination.per_page" :total="pagination.total" :page-sizes="[10,20,50]" layout="total, sizes, prev, pager, next" @current-change="load" @size-change="load" /></div>
    </el-card>

    <el-dialog v-model="dialogVisible" title="新建库存预留" width="540px">
      <el-form :model="form" :rules="rules" ref="formRef" label-width="100px">
        <el-form-item label="物料" prop="material_id"><el-select v-model="form.material_id" filterable style="width:100%"><el-option v-for="m in materials" :key="m.id" :label="`${m.code} ${m.name}`" :value="m.id" /></el-select></el-form-item>
        <el-form-item label="仓库"><el-select v-model="form.warehouse_id" clearable style="width:100%"><el-option v-for="w in warehouses" :key="w.id" :label="w.name" :value="w.id" /></el-select></el-form-item>
        <el-form-item label="库位"><el-select v-model="form.location_id" clearable filterable style="width:100%"><el-option v-for="l in locations" :key="l.id" :label="l.name" :value="l.id" /></el-select></el-form-item>
        <el-form-item label="预留数量" prop="quantity"><el-input-number v-model="form.quantity" :min="0" :precision="2" style="width:100%" /></el-form-item>
        <el-form-item label="关联类型"><el-select v-model="form.reference_type" style="width:100%"><el-option label="人工预留" value="manual" /><el-option label="销售订单" value="sales_order" /><el-option label="生产工单" value="production_order" /></el-select></el-form-item>
        <el-form-item label="关联单号"><el-input v-model="form.reference_no" /></el-form-item>
        <el-form-item label="备注"><el-input v-model="form.remark" type="textarea" :rows="2" /></el-form-item>
      </el-form>
      <template #footer><el-button @click="dialogVisible=false">取消</el-button><el-button type="primary" @click="save">保存</el-button></template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import materialsService from '@/services/materials'

const rows = ref([]); const loading = ref(false)
const materials = ref([]); const warehouses = ref([]); const locations = ref([])
const filters = reactive({ status: '', material_id: null })
const pagination = reactive({ page: 1, per_page: 20, total: 0 })
const dialogVisible = ref(false); const formRef = ref(null)
const blank = () => ({ material_id: null, warehouse_id: null, location_id: null, quantity: 1, reference_type: 'manual', reference_no: '', remark: '' })
const form = reactive(blank())
const rules = { material_id: [{ required: true, message: '请选择物料', trigger: 'change' }], quantity: [{ required: true, message: '请输入数量', trigger: 'blur' }] }
const statusName = (s) => ({ active: '生效中', released: '已释放', fulfilled: '已履约' }[s] || s)
const statusType = (s) => ({ active: 'warning', released: 'info', fulfilled: 'success' }[s] || 'info')
const shortDate = (v) => v ? String(v).slice(0, 10) : '-'

const load = async () => {
  loading.value = true
  try {
    const params = { page: pagination.page, per_page: pagination.per_page }
    Object.entries(filters).forEach(([k, v]) => { if (v) params[k] = v })
    const result = await materialsService.getReservations(params)
    rows.value = result.items || []; pagination.total = result.total || 0
  } catch (e) { ElMessage.error('加载预留失败：' + e.message) }
  finally { loading.value = false }
}
const reset = () => { filters.status = ''; filters.material_id = null; pagination.page = 1; load() }
const openCreate = () => { Object.assign(form, blank()); dialogVisible.value = true }
const save = async () => {
  await formRef.value.validate()
  try { await materialsService.createReservation(form); ElMessage.success('预留成功'); dialogVisible.value = false; load() }
  catch (e) { ElMessage.error('保存失败：' + e.message) }
}
const act = async (row, action) => {
  const label = action === 'release' ? '释放' : '履约'
  try { await ElMessageBox.confirm(`确认${label}预留 ${row.material_name} × ${row.quantity}？`, '提示', { type: 'warning' }); await materialsService.reservationAction(row.id, action); ElMessage.success('操作成功'); load() }
  catch (e) { if (e !== 'cancel') ElMessage.error('操作失败：' + e.message) }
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
