<template>
  <div class="erp-page">
    <div class="erp-page-header">
      <div class="erp-header-title">
        <div class="erp-header-icon"><el-icon><Sell /></el-icon></div>
        <div><h1>销售订单</h1><p>客户订单、审批发货与出库联动</p></div>
      </div>
      <div class="erp-header-actions">
        <el-button @click="$router.push('/materials/delivery-notes')"><el-icon><Van /></el-icon> 发货单</el-button>
        <el-button type="primary" class="btn-gradient" @click="openCreate"><el-icon><Plus /></el-icon> 新建订单</el-button>
      </div>
    </div>

    <el-row :gutter="14" class="erp-stats">
      <el-col v-for="item in summary" :key="item.label" :xs="12" :md="6">
        <div class="erp-stat-card"><div class="erp-stat-icon" :class="item.tone"><el-icon><component :is="item.icon" /></el-icon></div><div><div class="erp-stat-value">{{ item.value }}</div><div class="erp-stat-label">{{ item.label }}</div></div></div>
      </el-col>
    </el-row>

    <el-card class="erp-card">
      <template #header><div class="erp-card-header"><span class="erp-card-title"><el-icon><List /></el-icon> 销售订单</span><span class="erp-muted">共 {{ pagination.total }} 条</span></div></template>
      <el-form inline class="erp-toolbar">
        <el-form-item label="关键字"><el-input v-model="filters.keyword" placeholder="订单号 / 客户" clearable style="width:200px" @keyup.enter="load" /></el-form-item>
        <el-form-item label="状态"><el-select v-model="filters.status" clearable placeholder="全部" style="width:140px"><el-option v-for="s in statuses" :key="s.value" :label="s.label" :value="s.value" /></el-select></el-form-item>
        <el-form-item><el-button type="primary" @click="load"><el-icon><Search /></el-icon> 查询</el-button><el-button @click="reset">重置</el-button></el-form-item>
      </el-form>
      <el-table :data="rows" v-loading="loading" stripe border>
        <el-table-column prop="so_no" label="销售单号" width="160" />
        <el-table-column prop="customer" label="客户" min-width="180" show-overflow-tooltip />
        <el-table-column prop="order_date" label="下单日期" width="130"><template #default="{ row }">{{ shortDate(row.order_date) }}</template></el-table-column>
        <el-table-column prop="delivery_date" label="要求发货" width="130"><template #default="{ row }">{{ shortDate(row.delivery_date) }}</template></el-table-column>
        <el-table-column prop="total_amount" label="订单金额" width="130" align="right"><template #default="{ row }"><span class="erp-amount">{{ money(row.total_amount) }}</span></template></el-table-column>
        <el-table-column label="状态" width="100" align="center"><template #default="{ row }"><el-tag :type="statusType(row.status)" size="small" effect="light">{{ statusName(row.status) }}</el-tag></template></el-table-column>
        <el-table-column label="操作" width="280" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openDetail(row)">查看</el-button>
            <el-button v-if="['draft','rejected'].includes(row.status)" link type="primary" size="small" @click="openEdit(row)">编辑</el-button>
            <el-button v-if="['draft','rejected'].includes(row.status)" link type="success" size="small" @click="act(row,'submit')">提交</el-button>
            <el-button v-if="row.status === 'pending'" link type="success" size="small" @click="act(row,'approve')">审批</el-button>
            <el-button v-if="row.status === 'pending'" link type="warning" size="small" @click="act(row,'reject')">驳回</el-button>
            <el-button v-if="['approved','partial'].includes(row.status)" link type="primary" size="small" @click="openShip(row)">发货</el-button>
            <el-button v-if="['draft','pending'].includes(row.status)" link type="danger" size="small" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
        <template #empty><div class="erp-empty">暂无销售订单</div></template>
      </el-table>
      <div class="erp-pagination"><el-pagination v-model:current-page="pagination.page" v-model:page-size="pagination.per_page" :total="pagination.total" :page-sizes="[10,20,50]" layout="total, sizes, prev, pager, next" @current-change="load" @size-change="load" /></div>
    </el-card>

    <el-dialog v-model="dialogVisible" :title="editing ? '编辑销售订单' : '新建销售订单'" width="900px" top="5vh">
      <el-form :model="form" :rules="rules" ref="formRef" label-width="90px">
        <el-row :gutter="16">
          <el-col :span="12"><el-form-item label="客户" prop="customer"><el-input v-model="form.customer" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="客户联系人"><el-input v-model="form.customer_contact" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="发货仓库"><el-select v-model="form.warehouse_id" clearable style="width:100%"><el-option v-for="w in warehouses" :key="w.id" :label="w.name" :value="w.id" /></el-select></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="要求发货"><el-date-picker v-model="form.delivery_date" type="date" value-format="YYYY-MM-DD" style="width:100%" /></el-form-item></el-col>
          <el-col :span="24"><el-form-item label="备注"><el-input v-model="form.remark" /></el-form-item></el-col>
        </el-row>
      </el-form>
      <div class="erp-section-title">订单明细</div>
      <el-table :data="form.items" size="small" border>
        <el-table-column label="物料" min-width="200"><template #default="{ row }"><el-select v-model="row.material_id" filterable style="width:100%" @change="onMaterialChange(row)"><el-option v-for="m in materials" :key="m.id" :label="`${m.code} ${m.name}`" :value="m.id" /></el-select></template></el-table-column>
        <el-table-column label="数量" width="120"><template #default="{ row }"><el-input-number v-model="row.quantity" :min="0" :precision="2" size="small" style="width:100%" /></template></el-table-column>
        <el-table-column label="单价" width="120"><template #default="{ row }"><el-input-number v-model="row.unit_price" :min="0" :precision="2" size="small" style="width:100%" /></template></el-table-column>
        <el-table-column label="金额" width="120" align="right"><template #default="{ row }"><span class="erp-amount">{{ money(row.quantity * row.unit_price) }}</span></template></el-table-column>
        <el-table-column label="操作" width="70" align="center"><template #default="{ row, $index }"><el-button link type="danger" size="small" @click="form.items.splice($index,1)">删除</el-button></template></el-table-column>
      </el-table>
      <div class="erp-toolbar" style="margin-top:12px"><el-button size="small" @click="form.items.push({ material_id:null, quantity:1, unit_price:0 })"><el-icon><Plus /></el-icon> 添加明细</el-button><span style="margin-left:auto">合计：<b class="erp-amount">{{ money(total) }}</b></span></div>
      <template #footer><el-button @click="dialogVisible=false">取消</el-button><el-button type="primary" :loading="saving" @click="save">保存</el-button></template>
    </el-dialog>

    <el-drawer v-model="detailVisible" :title="detail.so_no || '订单详情'" size="58%">
      <el-descriptions :column="2" border>
        <el-descriptions-item label="客户">{{ detail.customer }}</el-descriptions-item>
        <el-descriptions-item label="联系人">{{ detail.customer_contact || '-' }}</el-descriptions-item>
        <el-descriptions-item label="状态"><el-tag :type="statusType(detail.status)" size="small">{{ statusName(detail.status) }}</el-tag></el-descriptions-item>
        <el-descriptions-item label="要求发货">{{ shortDate(detail.delivery_date) }}</el-descriptions-item>
        <el-descriptions-item label="订单金额"><span class="erp-amount">{{ money(detail.total_amount) }}</span></el-descriptions-item>
        <el-descriptions-item label="备注">{{ detail.remark || '-' }}</el-descriptions-item>
      </el-descriptions>
      <div class="erp-section-title" style="margin-top:20px">订单明细</div>
      <el-table :data="detail.items || []" size="small" border>
        <el-table-column prop="material_code" label="编码" width="110" />
        <el-table-column prop="material_name" label="物料" min-width="150" />
        <el-table-column prop="quantity" label="订购" width="90" align="right" />
        <el-table-column prop="shipped_quantity" label="已发" width="90" align="right" />
        <el-table-column prop="unit_price" label="单价" width="100" align="right" />
        <el-table-column prop="amount" label="金额" width="110" align="right" />
      </el-table>
      <div v-if="detail.deliveries?.length" class="erp-section-title" style="margin-top:20px">发货记录</div>
      <el-table v-if="detail.deliveries?.length" :data="detail.deliveries" size="small" border>
        <el-table-column prop="dn_no" label="发货单号" />
        <el-table-column prop="delivery_date" label="发货日期"><template #default="{ row }">{{ shortDate(row.delivery_date) }}</template></el-table-column>
        <el-table-column prop="total_amount" label="金额" align="right"><template #default="{ row }">{{ money(row.total_amount) }}</template></el-table-column>
      </el-table>
    </el-drawer>

    <el-dialog v-model="shipDialog" title="销售发货出库" width="860px" top="6vh">
      <el-form :model="shipForm" label-width="90px">
        <el-form-item label="发货仓库"><el-select v-model="shipForm.warehouse_id" style="width:260px" @change="onWarehouseChange"><el-option v-for="w in warehouses" :key="w.id" :label="w.name" :value="w.id" /></el-select></el-form-item>
        <el-form-item label="备注"><el-input v-model="shipForm.remark" /></el-form-item>
      </el-form>
      <el-alert type="info" :closable="false" title="发货将按库位扣减库存并生成库存流水，请确认实物已出库。" style="margin-bottom:12px" />
      <el-table :data="shipForm.items" size="small" border>
        <el-table-column prop="material_name" label="物料" min-width="150" />
        <el-table-column label="可发数量" width="100" align="right"><template #default="{ row }">{{ Number(row.quantity || 0) - Number(row.shipped_quantity || 0) }}</template></el-table-column>
        <el-table-column label="本次发货" width="130"><template #default="{ row }"><el-input-number v-model="row.qty" :min="0" :max="Number(row.quantity || 0) - Number(row.shipped_quantity || 0)" :precision="2" size="small" style="width:100%" /></template></el-table-column>
        <el-table-column label="出库库位" width="170"><template #default="{ row }"><el-select v-model="row.location_id" size="small" filterable style="width:100%"><el-option v-for="l in locationsByWarehouse" :key="l.id" :label="l.name" :value="l.id" /></el-select></template></el-table-column>
        <el-table-column label="批次号" width="130"><template #default="{ row }"><el-input v-model="row.batch_no" size="small" /></template></el-table-column>
      </el-table>
      <template #footer><el-button @click="shipDialog=false">取消</el-button><el-button type="primary" :loading="saving" @click="submitShip">确认发货</el-button></template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import materialsService from '@/services/materials'
import { formatCalendarDate } from '@/utils/dateUtils'

const statuses = [{ value: 'draft', label: '草稿' }, { value: 'pending', label: '待审批' }, { value: 'approved', label: '已审批' }, { value: 'partial', label: '部分发货' }, { value: 'shipped', label: '已发货' }, { value: 'rejected', label: '已驳回' }, { value: 'cancelled', label: '已取消' }]
const statusName = (s) => statuses.find((i) => i.value === s)?.label || s
const statusType = (s) => ({ draft: 'info', pending: 'warning', approved: 'success', partial: 'primary', shipped: 'success', rejected: 'danger', cancelled: 'info' }[s] || 'info')
const money = (v) => `¥ ${Number(v || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2 })}`
const shortDate = (v) => v ? formatCalendarDate(v) : '-'
const dateOnly = formatCalendarDate

const rows = ref([]); const loading = ref(false); const saving = ref(false)
const filters = reactive({ keyword: '', status: '' })
const pagination = reactive({ page: 1, per_page: 20, total: 0 })
const materials = ref([]); const warehouses = ref([]); const locations = ref([])
const detail = ref({}); const detailVisible = ref(false)
const dialogVisible = ref(false); const editing = ref(false); const formRef = ref(null)
const blankForm = () => ({ customer: '', customer_contact: '', warehouse_id: null, delivery_date: '', remark: '', items: [] })
const form = reactive(blankForm())
const rules = { customer: [{ required: true, message: '请输入客户名称', trigger: 'blur' }] }
const total = computed(() => form.items.reduce((s, i) => s + Number(i.quantity || 0) * Number(i.unit_price || 0), 0))
const summary = computed(() => [
  { label: '订单总数', value: pagination.total, icon: 'Sell', tone: '' },
  { label: '待审批', value: rows.value.filter((r) => r.status === 'pending').length, icon: 'Clock', tone: 'warning' },
  { label: '待发货', value: rows.value.filter((r) => ['approved', 'partial'].includes(r.status)).length, icon: 'Van', tone: 'purple' },
  { label: '订单金额(本页)', value: money(rows.value.reduce((s, r) => s + Number(r.total_amount || 0), 0)), icon: 'Money', tone: 'success' },
])

const load = async () => {
  loading.value = true
  try {
    const result = await materialsService.getSalesOrders({ ...filters, page: pagination.page, per_page: pagination.per_page })
    rows.value = result.items || []; pagination.total = result.total || 0
  } catch (e) { ElMessage.error('加载销售订单失败：' + e.message) }
  finally { loading.value = false }
}
const reset = () => { filters.keyword = ''; filters.status = ''; pagination.page = 1; load() }
const loadOptions = async () => {
  try {
    materials.value = await materialsService.getMaterials({ per_page: 200 })
    warehouses.value = await materialsService.getWarehouses()
    locations.value = await materialsService.getLocations()
  } catch (e) { ElMessage.error('加载基础数据失败：' + e.message) }
}
const openCreate = () => { editing.value = false; Object.assign(form, blankForm()); dialogVisible.value = true }
const openEdit = async (row) => {
  try {
    const data = await materialsService.getSalesOrder(row.id)
    Object.assign(form, blankForm(), JSON.parse(JSON.stringify(data)), {
      delivery_date: dateOnly(data.delivery_date),
      items: Array.isArray(data.items) ? data.items.map(item => ({ ...item })) : []
    })
    editing.value = true
    dialogVisible.value = true
  } catch (e) { ElMessage.error('加载订单详情失败：' + e.message) }
}
const onWarehouseChange = () => { shipForm.items.forEach(i => { i.location_id = null }) }
const onMaterialChange = (row) => { const m = materials.value.find((i) => i.id === row.material_id); if (m) row.unit_price = Number(m.unit_cost || 0) }
const save = async () => {
  await formRef.value.validate()
  if (!form.items.length || form.items.some((i) => !i.material_id)) return ElMessage.warning('请填写完整明细')
  saving.value = true
  try {
    editing.value ? await materialsService.updateSalesOrder(form.id, form) : await materialsService.createSalesOrder(form)
    ElMessage.success('保存成功'); dialogVisible.value = false; load()
  } catch (e) { ElMessage.error('保存失败：' + e.message) }
  finally { saving.value = false }
}
const act = async (row, action) => {
  const labels = { submit: '提交', approve: '审批通过', reject: '驳回', cancel: '取消' }
  try { await ElMessageBox.confirm(`确认${labels[action]}订单 ${row.so_no}？`, '提示', { type: 'warning' }); await materialsService.salesOrderAction(row.id, action); ElMessage.success('操作成功'); load() }
  catch (e) { if (e !== 'cancel') ElMessage.error('操作失败：' + e.message) }
}
const remove = async (row) => {
  try { await ElMessageBox.confirm(`确定删除订单 ${row.so_no}？`, '提示', { type: 'warning' }); await materialsService.deleteSalesOrder(row.id); ElMessage.success('删除成功'); load() }
  catch (e) { if (e !== 'cancel') ElMessage.error('删除失败：' + e.message) }
}
const openDetail = async (row) => {
  try { detail.value = await materialsService.getSalesOrder(row.id); detailVisible.value = true }
  catch (e) { ElMessage.error('加载详情失败：' + e.message) }
}

const shipDialog = ref(false)
const shipForm = reactive({ order_id: null, warehouse_id: null, remark: '', items: [] })
const locationsByWarehouse = computed(() => locations.value.filter((l) => !shipForm.warehouse_id || l.warehouse_id === shipForm.warehouse_id))
const openShip = async (row) => {
  try {
    const order = await materialsService.getSalesOrder(row.id)
    Object.assign(shipForm, {
      order_id: row.id, warehouse_id: row.warehouse_id || warehouses.value[0]?.id || null, remark: '',
      items: (order.items || []).filter((i) => Number(i.quantity) > Number(i.shipped_quantity || 0)).map((i) => ({
        order_item_id: i.id, material_name: i.material_name, quantity: i.quantity,
        shipped_quantity: i.shipped_quantity, qty: Number(i.quantity) - Number(i.shipped_quantity || 0),
        location_id: null, batch_no: '',
      })),
    })
    if (!shipForm.items.length) return ElMessage.warning('该订单已全部发货')
    shipDialog.value = true
  } catch (e) { ElMessage.error('加载订单失败：' + e.message) }
}
const submitShip = async () => {
  if (!shipForm.warehouse_id) return ElMessage.warning('请选择发货仓库')
  if (shipForm.items.some((i) => Number(i.qty) > 0 && !i.location_id)) return ElMessage.warning('请为本次发货的明细选择库位')
  const payload = {
    warehouse_id: shipForm.warehouse_id,
    remark: shipForm.remark,
    items: shipForm.items
      .filter(i => Number(i.qty) > 0)
      .map(i => ({
        order_item_id: i.order_item_id,
        quantity: i.qty,
        ordered_quantity: i.quantity,
        location_id: i.location_id,
        batch_no: i.batch_no
      }))
  }
  if (!payload.items.length) return ElMessage.warning('请至少填写一条本次发货数量')
  saving.value = true
  try {
    await materialsService.shipSalesOrder(shipForm.order_id, payload)
    ElMessage.success('发货成功，库存已更新'); shipDialog.value = false; load()
  } catch (e) { ElMessage.error('发货失败：' + e.message) }
  finally { saving.value = false }
}
onMounted(() => { load(); loadOptions() })
</script>
