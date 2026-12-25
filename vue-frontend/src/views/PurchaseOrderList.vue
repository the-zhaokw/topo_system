<template>
  <div class="erp-page">
    <div class="erp-page-header">
      <div class="erp-header-title">
        <div class="erp-header-icon"><el-icon><ShoppingCart /></el-icon></div>
        <div><h1>采购订单</h1><p>订单审批、收货入库与采购执行跟踪</p></div>
      </div>
      <div class="erp-header-actions">
        <el-button @click="$router.push('/materials/goods-receipts')"><el-icon><Receipt /></el-icon> 收货单</el-button>
        <el-button type="primary" class="btn-gradient" @click="openCreate"><el-icon><Plus /></el-icon> 新建订单</el-button>
      </div>
    </div>

    <el-row :gutter="14" class="erp-stats">
      <el-col v-for="item in summary" :key="item.label" :xs="12" :md="6">
        <div class="erp-stat-card"><div class="erp-stat-icon" :class="item.tone"><el-icon><component :is="item.icon" /></el-icon></div><div><div class="erp-stat-value">{{ item.value }}</div><div class="erp-stat-label">{{ item.label }}</div></div></div>
      </el-col>
    </el-row>

    <el-card class="erp-card">
      <template #header><div class="erp-card-header"><span class="erp-card-title"><el-icon><List /></el-icon> 采购订单</span><span class="erp-muted">共 {{ pagination.total }} 条</span></div></template>
      <el-form inline class="erp-toolbar">
        <el-form-item label="关键字"><el-input v-model="filters.keyword" placeholder="订单号 / 备注" clearable style="width:200px" @keyup.enter="load" /></el-form-item>
        <el-form-item label="状态"><el-select v-model="filters.status" clearable placeholder="全部" style="width:140px"><el-option v-for="s in statuses" :key="s.value" :label="s.label" :value="s.value" /></el-select></el-form-item>
        <el-form-item><el-button type="primary" @click="load"><el-icon><Search /></el-icon> 查询</el-button><el-button @click="reset">重置</el-button></el-form-item>
      </el-form>
      <el-table :data="rows" v-loading="loading" stripe border>
        <el-table-column prop="po_no" label="采购单号" width="160" />
        <el-table-column prop="supplier_name" label="供应商" min-width="160" show-overflow-tooltip />
        <el-table-column prop="order_date" label="下单日期" width="130"><template #default="{ row }">{{ shortDate(row.order_date) }}</template></el-table-column>
        <el-table-column prop="expected_date" label="预计到货" width="130"><template #default="{ row }">{{ shortDate(row.expected_date) }}</template></el-table-column>
        <el-table-column prop="total_amount" label="订单金额" width="130" align="right"><template #default="{ row }"><span class="erp-amount">{{ money(row.total_amount) }}</span></template></el-table-column>
        <el-table-column label="状态" width="100" align="center"><template #default="{ row }"><el-tag :type="statusType(row.status)" size="small" effect="light">{{ statusName(row.status) }}</el-tag></template></el-table-column>
        <el-table-column label="操作" width="280" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openDetail(row)">查看</el-button>
            <el-button v-if="['draft','rejected'].includes(row.status)" link type="primary" size="small" @click="openEdit(row)">编辑</el-button>
            <el-button v-if="['draft','rejected'].includes(row.status)" link type="success" size="small" @click="act(row,'submit')">提交</el-button>
            <el-button v-if="row.status === 'pending'" link type="success" size="small" @click="act(row,'approve')">审批</el-button>
            <el-button v-if="row.status === 'pending'" link type="warning" size="small" @click="act(row,'reject')">驳回</el-button>
            <el-button v-if="['approved','partial'].includes(row.status)" link type="primary" size="small" @click="openReceive(row)">收货</el-button>
            <el-button v-if="['draft','pending'].includes(row.status)" link type="danger" size="small" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
        <template #empty><div class="erp-empty">暂无采购订单</div></template>
      </el-table>
      <div class="erp-pagination"><el-pagination v-model:current-page="pagination.page" v-model:page-size="pagination.per_page" :total="pagination.total" :page-sizes="[10,20,50]" layout="total, sizes, prev, pager, next" @current-change="load" @size-change="load" /></div>
    </el-card>

    <el-dialog v-model="dialogVisible" :title="editing ? '编辑采购订单' : '新建采购订单'" width="920px" top="5vh">
      <el-form :model="form" :rules="rules" ref="formRef" label-width="90px">
        <el-row :gutter="16">
          <el-col :span="12"><el-form-item label="供应商" prop="supplier_id"><el-select v-model="form.supplier_id" filterable style="width:100%"><el-option v-for="s in suppliers" :key="s.id" :label="s.name" :value="s.id" /></el-select></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="采购申请"><el-select v-model="form.requisition_id" clearable filterable placeholder="可从已通过申请生成" style="width:100%" @change="applyRequisition"><el-option v-for="r in approvedRequisitions" :key="r.id" :label="`${r.req_no} ${r.title}`" :value="r.id" /></el-select></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="预计到货"><el-date-picker v-model="form.expected_date" type="date" value-format="YYYY-MM-DD" style="width:100%" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="备注"><el-input v-model="form.remark" /></el-form-item></el-col>
        </el-row>
      </el-form>
      <div class="erp-section-title">订单明细</div>
      <el-table :data="form.items" size="small" border>
        <el-table-column label="物料" min-width="200"><template #default="{ row }"><el-select v-model="row.material_id" filterable style="width:100%" @change="onMaterialChange(row)"><el-option v-for="m in materials" :key="m.id" :label="`${m.code} ${m.name}`" :value="m.id" /></el-select></template></el-table-column>
        <el-table-column label="数量" width="120"><template #default="{ row }"><el-input-number v-model="row.quantity" :min="0" :precision="2" size="small" style="width:100%" /></template></el-table-column>
        <el-table-column label="单价" width="120"><template #default="{ row }"><el-input-number v-model="row.unit_price" :min="0" :precision="2" size="small" style="width:100%" /></template></el-table-column>
        <el-table-column label="税率%" width="110"><template #default="{ row }"><el-input-number v-model="row.tax_rate" :min="0" :max="100" size="small" style="width:100%" /></template></el-table-column>
        <el-table-column label="金额" width="120" align="right"><template #default="{ row }"><span class="erp-amount">{{ money(row.quantity * row.unit_price * (1 + (row.tax_rate || 0) / 100)) }}</span></template></el-table-column>
        <el-table-column label="操作" width="70" align="center"><template #default="{ row, $index }"><el-button link type="danger" size="small" @click="form.items.splice($index,1)">删除</el-button></template></el-table-column>
      </el-table>
      <div class="erp-toolbar" style="margin-top:12px"><el-button size="small" @click="form.items.push({ material_id:null, quantity:1, unit_price:0, tax_rate:0 })"><el-icon><Plus /></el-icon> 添加明细</el-button><span style="margin-left:auto">合计：<b class="erp-amount">{{ money(total) }}</b></span></div>
      <template #footer><el-button @click="dialogVisible=false">取消</el-button><el-button type="primary" :loading="saving" @click="save">保存</el-button></template>
    </el-dialog>

    <el-drawer v-model="detailVisible" :title="detail.po_no || '订单详情'" size="58%">
      <el-descriptions :column="2" border>
        <el-descriptions-item label="供应商">{{ detail.supplier_name || '-' }}</el-descriptions-item>
        <el-descriptions-item label="状态"><el-tag :type="statusType(detail.status)" size="small">{{ statusName(detail.status) }}</el-tag></el-descriptions-item>
        <el-descriptions-item label="下单日期">{{ shortDate(detail.order_date) }}</el-descriptions-item>
        <el-descriptions-item label="预计到货">{{ shortDate(detail.expected_date) }}</el-descriptions-item>
        <el-descriptions-item label="订单金额"><span class="erp-amount">{{ money(detail.total_amount) }}</span></el-descriptions-item>
        <el-descriptions-item label="备注">{{ detail.remark || '-' }}</el-descriptions-item>
      </el-descriptions>
      <div class="erp-section-title" style="margin-top:20px">订单明细</div>
      <el-table :data="detail.items || []" size="small" border>
        <el-table-column prop="material_code" label="编码" width="110" />
        <el-table-column prop="material_name" label="物料" min-width="150" />
        <el-table-column prop="quantity" label="订购" width="90" align="right" />
        <el-table-column prop="received_quantity" label="已收" width="90" align="right" />
        <el-table-column prop="unit_price" label="单价" width="100" align="right" />
        <el-table-column prop="amount" label="金额" width="110" align="right" />
      </el-table>
      <div v-if="detail.receipts?.length" class="erp-section-title" style="margin-top:20px">收货记录</div>
      <el-table v-if="detail.receipts?.length" :data="detail.receipts" size="small" border>
        <el-table-column prop="gr_no" label="收货单号" />
        <el-table-column prop="receipt_date" label="收货日期"><template #default="{ row }">{{ shortDate(row.receipt_date) }}</template></el-table-column>
        <el-table-column prop="total_amount" label="金额" align="right"><template #default="{ row }">{{ money(row.total_amount) }}</template></el-table-column>
      </el-table>
    </el-drawer>

    <el-dialog v-model="receiveDialog" title="采购收货入库" width="860px" top="6vh">
      <el-form :model="receiveForm" label-width="90px">
        <el-form-item label="收货仓库"><el-select v-model="receiveForm.warehouse_id" placeholder="请选择仓库" style="width:260px" @change="onWarehouseChange"><el-option v-for="w in warehouses" :key="w.id" :label="w.name" :value="w.id" /></el-select></el-form-item>
        <el-form-item label="备注"><el-input v-model="receiveForm.remark" /></el-form-item>
      </el-form>
      <el-table :data="receiveForm.items" size="small" border>
        <el-table-column prop="material_name" label="物料" min-width="150" />
        <el-table-column label="可收数量" width="100" align="right"><template #default="{ row }">{{ Number(row.quantity || 0) - Number(row.received_quantity || 0) }}</template></el-table-column>
        <el-table-column label="本次收货" width="130"><template #default="{ row }"><el-input-number v-model="row.qty" :min="0" :max="Number(row.quantity || 0) - Number(row.received_quantity || 0)" :precision="2" size="small" style="width:100%" /></template></el-table-column>
        <el-table-column label="库位" width="170"><template #default="{ row }"><el-select v-model="row.location_id" size="small" filterable style="width:100%"><el-option v-for="l in locationsByWarehouse" :key="l.id" :label="l.name" :value="l.id" /></el-select></template></el-table-column>
        <el-table-column label="批次号" width="130"><template #default="{ row }"><el-input v-model="row.batch_no" size="small" /></template></el-table-column>
        <el-table-column label="成本单价" width="120"><template #default="{ row }"><el-input-number v-model="row.unit_cost" :min="0" :precision="2" size="small" style="width:100%" /></template></el-table-column>
      </el-table>
      <template #footer><el-button @click="receiveDialog=false">取消</el-button><el-button type="primary" :loading="saving" @click="submitReceive">确认收货</el-button></template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import materialsService from '@/services/materials'
import { formatCalendarDate } from '@/utils/dateUtils'

const statuses = [{ value: 'draft', label: '草稿' }, { value: 'pending', label: '待审批' }, { value: 'approved', label: '已审批' }, { value: 'partial', label: '部分收货' }, { value: 'received', label: '已收货' }, { value: 'rejected', label: '已驳回' }, { value: 'cancelled', label: '已取消' }]
const statusName = (s) => statuses.find((i) => i.value === s)?.label || s
const statusType = (s) => ({ draft: 'info', pending: 'warning', approved: 'success', partial: 'primary', received: 'success', rejected: 'danger', cancelled: 'info' }[s] || 'info')
const money = (v) => `¥ ${Number(v || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2 })}`
const shortDate = (v) => v ? formatCalendarDate(v) : '-'
const dateOnly = formatCalendarDate

const rows = ref([]); const loading = ref(false); const saving = ref(false)
const filters = reactive({ keyword: '', status: '' })
const pagination = reactive({ page: 1, per_page: 20, total: 0 })
const suppliers = ref([]); const materials = ref([]); const requisitions = ref([])
const warehouses = ref([]); const locations = ref([])
const detail = ref({}); const detailVisible = ref(false)
const dialogVisible = ref(false); const editing = ref(false); const formRef = ref(null)
const blankForm = () => ({ supplier_id: null, requisition_id: null, expected_date: '', remark: '', items: [] })
const form = reactive(blankForm())
const rules = { supplier_id: [{ required: true, message: '请选择供应商', trigger: 'change' }] }
const total = computed(() => form.items.reduce((s, i) => s + Number(i.quantity || 0) * Number(i.unit_price || 0) * (1 + Number(i.tax_rate || 0) / 100), 0))
const approvedRequisitions = computed(() => requisitions.value.filter((r) => r.status === 'approved'))
const summary = computed(() => [
  { label: '订单总数', value: pagination.total, icon: 'ShoppingCart', tone: '' },
  { label: '待审批', value: rows.value.filter((r) => r.status === 'pending').length, icon: 'Clock', tone: 'warning' },
  { label: '待收货', value: rows.value.filter((r) => ['approved', 'partial'].includes(r.status)).length, icon: 'Box', tone: 'purple' },
  { label: '订单金额(本页)', value: money(rows.value.reduce((s, r) => s + Number(r.total_amount || 0), 0)), icon: 'Money', tone: 'success' },
])

const load = async () => {
  loading.value = true
  try {
    const result = await materialsService.getPurchaseOrders({ ...filters, page: pagination.page, per_page: pagination.per_page })
    rows.value = result.items || []; pagination.total = result.total || 0
  } catch (e) { ElMessage.error('加载采购订单失败：' + e.message) }
  finally { loading.value = false }
}
const reset = () => { filters.keyword = ''; filters.status = ''; pagination.page = 1; load() }
const loadOptions = async () => {
  try {
    suppliers.value = await materialsService.getSuppliers({ status: 'active' })
    materials.value = await materialsService.getMaterials({ per_page: 200 })
    warehouses.value = await materialsService.getWarehouses()
    locations.value = await materialsService.getLocations()
    const reqs = await materialsService.getRequisitions({ status: 'approved', per_page: 100 })
    requisitions.value = reqs.items || []
  } catch (e) { ElMessage.error('加载基础数据失败：' + e.message) }
}
const openCreate = () => { editing.value = false; Object.assign(form, blankForm()); dialogVisible.value = true }
const openEdit = async (row) => {
  try {
    const data = await materialsService.getPurchaseOrder(row.id)
    Object.assign(form, blankForm(), JSON.parse(JSON.stringify(data)), {
      expected_date: dateOnly(data.expected_date),
      items: Array.isArray(data.items) ? data.items.map(item => ({ ...item })) : []
    })
    editing.value = true
    dialogVisible.value = true
  } catch (e) { ElMessage.error('加载订单详情失败：' + e.message) }
}
const onMaterialChange = (row) => { const m = materials.value.find((i) => i.id === row.material_id); if (m) row.unit_price = Number(m.unit_cost || 0) }
const applyRequisition = async (id) => {
  if (!id) return
  try {
    const req = await materialsService.getRequisition(id)
    form.items = (req.items || []).map((i) => ({ material_id: i.material_id, quantity: i.quantity, unit_price: i.unit_price, tax_rate: 0 }))
  } catch (e) { ElMessage.error('加载申请单失败：' + e.message) }
}
const save = async () => {
  await formRef.value.validate()
  if (!form.items.length || form.items.some((i) => !i.material_id)) return ElMessage.warning('请填写完整明细')
  saving.value = true
  try {
    editing.value ? await materialsService.updatePurchaseOrder(form.id, form) : await materialsService.createPurchaseOrder(form)
    ElMessage.success('保存成功'); dialogVisible.value = false; load()
  } catch (e) { ElMessage.error('保存失败：' + e.message) }
  finally { saving.value = false }
}
const act = async (row, action) => {
  const labels = { submit: '提交', approve: '审批通过', reject: '驳回', cancel: '取消' }
  try { await ElMessageBox.confirm(`确认${labels[action]}订单 ${row.po_no}？`, '提示', { type: 'warning' }); await materialsService.purchaseOrderAction(row.id, action); ElMessage.success('操作成功'); load() }
  catch (e) { if (e !== 'cancel') ElMessage.error('操作失败：' + e.message) }
}
const remove = async (row) => {
  try { await ElMessageBox.confirm(`确定删除订单 ${row.po_no}？`, '提示', { type: 'warning' }); await materialsService.deletePurchaseOrder(row.id); ElMessage.success('删除成功'); load() }
  catch (e) { if (e !== 'cancel') ElMessage.error('删除失败：' + e.message) }
}
const openDetail = async (row) => {
  try { detail.value = await materialsService.getPurchaseOrder(row.id); detailVisible.value = true }
  catch (e) { ElMessage.error('加载详情失败：' + e.message) }
}

const receiveDialog = ref(false)
const receiveForm = reactive({ warehouse_id: null, remark: '', items: [] })
const locationsByWarehouse = computed(() => locations.value.filter((l) => !receiveForm.warehouse_id || l.warehouse_id === receiveForm.warehouse_id))
const onWarehouseChange = () => { receiveForm.items.forEach((i) => { i.location_id = null }) }
const openReceive = async (row) => {
  try {
    const order = await materialsService.getPurchaseOrder(row.id)
    Object.assign(receiveForm, {
      order_id: row.id,
      warehouse_id: warehouses.value[0]?.id || null, remark: '',
      items: (order.items || []).filter((i) => Number(i.quantity) > Number(i.received_quantity || 0)).map((i) => ({
        order_item_id: i.id, material_name: i.material_name, quantity: i.quantity,
        received_quantity: i.received_quantity, qty: Number(i.quantity) - Number(i.received_quantity || 0),
        location_id: null, batch_no: '', unit_cost: i.unit_price,
      })),
    })
    if (!receiveForm.items.length) return ElMessage.warning('该订单已全部收货')
    receiveDialog.value = true
  } catch (e) { ElMessage.error('加载订单失败：' + e.message) }
}
const submitReceive = async () => {
  if (!receiveForm.warehouse_id) return ElMessage.warning('请选择收货仓库')
  if (receiveForm.items.some((i) => Number(i.qty) > 0 && !i.location_id)) return ElMessage.warning('请为本次收货的明细选择库位')
  saving.value = true
  try {
    const payload = {
      warehouse_id: receiveForm.warehouse_id,
      remark: receiveForm.remark,
      items: receiveForm.items
        .filter(i => Number(i.qty) > 0)
        .map(i => ({
          order_item_id: i.order_item_id,
          quantity: i.qty,
          ordered_quantity: i.quantity,
          location_id: i.location_id,
          batch_no: i.batch_no,
          unit_cost: i.unit_cost
        }))
    }
    if (!payload.items.length) return ElMessage.warning('请至少填写一条本次收货数量')
    await materialsService.receivePurchaseOrder(receiveForm.order_id, payload)
    ElMessage.success('收货成功，库存已更新'); receiveDialog.value = false; load()
  } catch (e) { ElMessage.error('收货失败：' + e.message) }
  finally { saving.value = false }
}
onMounted(() => { load(); loadOptions() })
</script>
