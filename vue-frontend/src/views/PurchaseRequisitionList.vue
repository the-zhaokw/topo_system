<template>
  <div class="erp-page">
    <div class="erp-page-header">
      <div class="erp-header-title">
        <div class="erp-header-icon"><el-icon><Document /></el-icon></div>
        <div><h1>采购申请</h1><p>需求提报、审批流转与采购源头管理</p></div>
      </div>
      <div class="erp-header-actions">
        <el-button type="primary" class="btn-gradient" @click="openCreate"><el-icon><Plus /></el-icon> 新建申请</el-button>
      </div>
    </div>

    <el-row :gutter="14" class="erp-stats">
      <el-col v-for="item in summary" :key="item.label" :xs="12" :md="6">
        <div class="erp-stat-card"><div class="erp-stat-icon" :class="item.tone"><el-icon><component :is="item.icon" /></el-icon></div><div><div class="erp-stat-value">{{ item.value }}</div><div class="erp-stat-label">{{ item.label }}</div></div></div>
      </el-col>
    </el-row>

    <el-card class="erp-card">
      <template #header><div class="erp-card-header"><span class="erp-card-title"><el-icon><List /></el-icon> 申请单列表</span><span class="erp-muted">共 {{ pagination.total }} 条</span></div></template>
      <el-form inline class="erp-toolbar">
        <el-form-item label="关键字"><el-input v-model="filters.keyword" placeholder="单号 / 标题" clearable style="width:200px" @keyup.enter="load" /></el-form-item>
        <el-form-item label="状态">
          <el-select v-model="filters.status" clearable placeholder="全部" style="width:140px">
            <el-option v-for="s in statuses" :key="s.value" :label="s.label" :value="s.value" />
          </el-select>
        </el-form-item>
        <el-form-item><el-button type="primary" @click="load"><el-icon><Search /></el-icon> 查询</el-button><el-button @click="reset">重置</el-button></el-form-item>
      </el-form>
      <el-table :data="rows" v-loading="loading" stripe border>
        <el-table-column prop="req_no" label="申请单号" width="160" />
        <el-table-column prop="title" label="申请标题" min-width="180" show-overflow-tooltip />
        <el-table-column prop="department" label="申请部门" width="120" />
        <el-table-column prop="needed_date" label="需求日期" width="130"><template #default="{ row }">{{ shortDate(row.needed_date) }}</template></el-table-column>
        <el-table-column prop="total_amount" label="申请金额" width="130" align="right"><template #default="{ row }"><span class="erp-amount">{{ money(row.total_amount) }}</span></template></el-table-column>
        <el-table-column label="状态" width="100" align="center"><template #default="{ row }"><el-tag :type="statusType(row.status)" size="small" effect="light">{{ statusName(row.status) }}</el-tag></template></el-table-column>
        <el-table-column label="操作" width="240" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openDetail(row)">查看</el-button>
            <el-button v-if="['draft','rejected'].includes(row.status)" link type="primary" size="small" @click="openEdit(row)">编辑</el-button>
            <el-button v-if="['draft','rejected'].includes(row.status)" link type="success" size="small" @click="act(row,'submit')">提交</el-button>
            <el-button v-if="row.status === 'pending'" link type="success" size="small" @click="act(row,'approve')">审批</el-button>
            <el-button v-if="row.status === 'pending'" link type="warning" size="small" @click="act(row,'reject')">驳回</el-button>
            <el-button v-if="['draft','pending'].includes(row.status)" link type="danger" size="small" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
        <template #empty><div class="erp-empty">暂无采购申请</div></template>
      </el-table>
      <div class="erp-pagination"><el-pagination v-model:current-page="pagination.page" v-model:page-size="pagination.per_page" :total="pagination.total" :page-sizes="[10,20,50]" layout="total, sizes, prev, pager, next" @current-change="load" @size-change="load" /></div>
    </el-card>

    <el-dialog v-model="dialogVisible" :title="editing ? '编辑采购申请' : '新建采购申请'" width="900px" top="5vh">
      <el-form :model="form" :rules="rules" ref="formRef" label-width="90px">
        <el-row :gutter="16">
          <el-col :span="12"><el-form-item label="申请标题" prop="title"><el-input v-model="form.title" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="申请部门"><el-input v-model="form.department" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="需求日期"><el-date-picker v-model="form.needed_date" type="date" value-format="YYYY-MM-DD" style="width:100%" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="备注"><el-input v-model="form.remark" /></el-form-item></el-col>
        </el-row>
      </el-form>
      <div class="erp-section-title">申请明细</div>
      <el-table :data="form.items" size="small" border>
        <el-table-column label="物料" min-width="220">
          <template #default="{ row }"><el-select v-model="row.material_id" filterable placeholder="选择物料" size="small" style="width:100%" @change="onMaterialChange(row)"><el-option v-for="m in materials" :key="m.id" :label="`${m.code} ${m.name}`" :value="m.id" /></el-select></template>
        </el-table-column>
        <el-table-column label="数量" width="130"><template #default="{ row }"><el-input-number v-model="row.quantity" :min="0" :precision="2" size="small" style="width:100%" /></template></el-table-column>
        <el-table-column label="单价" width="130"><template #default="{ row }"><el-input-number v-model="row.unit_price" :min="0" :precision="2" size="small" style="width:100%" /></template></el-table-column>
        <el-table-column label="金额" width="120" align="right"><template #default="{ row }"><span class="erp-amount">{{ money(row.quantity * row.unit_price) }}</span></template></el-table-column>
        <el-table-column label="操作" width="70" align="center"><template #default="{ row, $index }"><el-button link type="danger" size="small" @click="form.items.splice($index,1)">删除</el-button></template></el-table-column>
      </el-table>
      <div class="erp-toolbar" style="margin-top:12px"><el-button size="small" @click="addItem"><el-icon><Plus /></el-icon> 添加明细</el-button><span style="margin-left:auto">合计：<b class="erp-amount">{{ money(total) }}</b></span></div>
      <template #footer><el-button @click="dialogVisible=false">取消</el-button><el-button type="primary" :loading="saving" @click="save">保存</el-button></template>
    </el-dialog>

    <el-drawer v-model="detailVisible" :title="detail.req_no || '申请单详情'" size="55%">
      <el-descriptions :column="2" border>
        <el-descriptions-item label="标题">{{ detail.title }}</el-descriptions-item>
        <el-descriptions-item label="部门">{{ detail.department || '-' }}</el-descriptions-item>
        <el-descriptions-item label="需求日期">{{ shortDate(detail.needed_date) }}</el-descriptions-item>
        <el-descriptions-item label="状态"><el-tag :type="statusType(detail.status)" size="small">{{ statusName(detail.status) }}</el-tag></el-descriptions-item>
        <el-descriptions-item label="金额"><span class="erp-amount">{{ money(detail.total_amount) }}</span></el-descriptions-item>
        <el-descriptions-item label="备注">{{ detail.remark || '-' }}</el-descriptions-item>
      </el-descriptions>
      <div class="erp-section-title" style="margin-top:20px">申请明细</div>
      <el-table :data="detail.items || []" size="small" border>
        <el-table-column prop="material_code" label="编码" width="120" />
        <el-table-column prop="material_name" label="物料" min-width="160" />
        <el-table-column prop="quantity" label="数量" width="100" align="right" />
        <el-table-column prop="unit_price" label="单价" width="110" align="right" />
        <el-table-column prop="amount" label="金额" width="120" align="right" />
      </el-table>
    </el-drawer>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import materialsService from '@/services/materials'
import { formatCalendarDate } from '@/utils/dateUtils'

const statuses = [{ value: 'draft', label: '草稿' }, { value: 'pending', label: '待审批' }, { value: 'approved', label: '已通过' }, { value: 'rejected', label: '已驳回' }, { value: 'cancelled', label: '已取消' }]
const statusName = (s) => statuses.find((i) => i.value === s)?.label || s
const statusType = (s) => ({ draft: 'info', pending: 'warning', approved: 'success', rejected: 'danger', cancelled: 'info' }[s] || 'info')
const money = (v) => `¥ ${Number(v || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2 })}`
const shortDate = (v) => v ? formatCalendarDate(v) : '-'
const dateOnly = formatCalendarDate

const rows = ref([])
const loading = ref(false)
const saving = ref(false)
const filters = reactive({ keyword: '', status: '' })
const pagination = reactive({ page: 1, per_page: 20, total: 0 })
const materials = ref([])
const detail = ref({})
const detailVisible = ref(false)
const dialogVisible = ref(false)
const editing = ref(false)
const formRef = ref(null)
const blankForm = () => ({ title: '', department: '', needed_date: '', remark: '', items: [] })
const form = reactive(blankForm())
const rules = { title: [{ required: true, message: '请输入申请标题', trigger: 'blur' }] }
const total = computed(() => form.items.reduce((sum, i) => sum + Number(i.quantity || 0) * Number(i.unit_price || 0), 0))
const summary = computed(() => [
  { label: '全部申请', value: pagination.total, icon: 'Document', tone: '' },
  { label: '待审批', value: rows.value.filter((r) => r.status === 'pending').length, icon: 'Clock', tone: 'warning' },
  { label: '已通过', value: rows.value.filter((r) => r.status === 'approved').length, icon: 'CircleCheck', tone: 'success' },
  { label: '申请金额(本页)', value: money(rows.value.reduce((s, r) => s + Number(r.total_amount || 0), 0)), icon: 'Money', tone: 'purple' },
])

const load = async () => {
  loading.value = true
  try {
    const result = await materialsService.getRequisitions({ ...filters, page: pagination.page, per_page: pagination.per_page })
    rows.value = result.items || []
    pagination.total = result.total || 0
  } catch (e) { ElMessage.error('加载申请单失败：' + e.message) }
  finally { loading.value = false }
}
const reset = () => { filters.keyword = ''; filters.status = ''; pagination.page = 1; load() }
const ensureMaterials = async () => {
  if (materials.value.length) return
  try { materials.value = await materialsService.getMaterials({ per_page: 200 }) } catch (e) { ElMessage.error('加载物料失败') }
}
const openCreate = async () => { editing.value = false; Object.assign(form, blankForm()); await ensureMaterials(); dialogVisible.value = true }
const openEdit = async (row) => {
  await ensureMaterials()
  try {
    const data = await materialsService.getRequisition(row.id)
    Object.assign(form, blankForm(), JSON.parse(JSON.stringify(data)), {
      needed_date: dateOnly(data.needed_date),
      items: Array.isArray(data.items) ? data.items.map(item => ({ ...item })) : []
    })
    editing.value = true
    dialogVisible.value = true
  } catch (e) { ElMessage.error('加载申请单详情失败：' + e.message) }
}
const addItem = () => form.items.push({ material_id: null, quantity: 1, unit_price: 0 })
const onMaterialChange = (row) => { const m = materials.value.find((i) => i.id === row.material_id); if (m) row.unit_price = Number(m.unit_cost || 0) }
const save = async () => {
  await formRef.value.validate()
  if (!form.items.length) return ElMessage.warning('请至少添加一条明细')
  if (form.items.some((i) => !i.material_id)) return ElMessage.warning('请选择每条明细的物料')
  saving.value = true
  try {
    editing.value ? await materialsService.updateRequisition(form.id, form) : await materialsService.createRequisition(form)
    ElMessage.success('保存成功'); dialogVisible.value = false; load()
  } catch (e) { ElMessage.error('保存失败：' + e.message) }
  finally { saving.value = false }
}
const act = async (row, action) => {
  const labels = { submit: '提交', approve: '审批通过', reject: '驳回', cancel: '取消' }
  try {
    await ElMessageBox.confirm(`确认${labels[action]}申请单 ${row.req_no}？`, '提示', { type: 'warning' })
    await materialsService.requisitionAction(row.id, action); ElMessage.success('操作成功'); load()
  } catch (e) { if (e !== 'cancel') ElMessage.error('操作失败：' + e.message) }
}
const remove = async (row) => {
  try { await ElMessageBox.confirm(`确定删除申请单 ${row.req_no}？`, '提示', { type: 'warning' }); await materialsService.deleteRequisition(row.id); ElMessage.success('删除成功'); load() }
  catch (e) { if (e !== 'cancel') ElMessage.error('删除失败：' + e.message) }
}
const openDetail = async (row) => {
  try { detail.value = await materialsService.getRequisition(row.id); detailVisible.value = true }
  catch (e) { ElMessage.error('加载详情失败：' + e.message) }
}
onMounted(load)
</script>
