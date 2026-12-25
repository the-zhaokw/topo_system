<template>
  <div class="erp-page">
    <div class="erp-page-header">
      <div class="erp-header-title">
        <div class="erp-header-icon"><el-icon><OfficeBuilding /></el-icon></div>
        <div><h1>供应商管理</h1><p>供应商主数据与供货价格清单</p></div>
      </div>
      <div class="erp-header-actions">
        <el-button type="primary" class="btn-gradient" @click="openCreate"><el-icon><Plus /></el-icon> 新增供应商</el-button>
      </div>
    </div>

    <el-card class="erp-card">
      <template #header><div class="erp-card-header"><span class="erp-card-title"><el-icon><List /></el-icon> 供应商列表</span><span class="erp-muted">共 {{ pagination.total }} 家</span></div></template>
      <el-form inline class="erp-toolbar">
        <el-form-item label="关键字">
          <el-input v-model="filters.keyword" placeholder="编码 / 名称 / 联系人" clearable style="width:220px" @keyup.enter="load" />
        </el-form-item>
        <el-form-item label="状态">
          <el-select v-model="filters.status" clearable placeholder="全部" style="width:120px">
            <el-option label="启用" value="active" /><el-option label="停用" value="inactive" />
          </el-select>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="load"><el-icon><Search /></el-icon> 查询</el-button>
          <el-button @click="reset"><el-icon><Refresh /></el-icon> 重置</el-button>
        </el-form-item>
      </el-form>

      <el-table :data="rows" v-loading="loading" stripe size="default">
        <el-table-column prop="code" label="供应商编码" width="140" />
        <el-table-column prop="name" label="供应商名称" min-width="180" show-overflow-tooltip />
        <el-table-column prop="supplier_type" label="类型" width="120">
          <template #default="{ row }">{{ typeName(row.supplier_type) }}</template>
        </el-table-column>
        <el-table-column prop="contact" label="联系人" width="110" />
        <el-table-column prop="phone" label="联系电话" width="140" />
        <el-table-column prop="lead_time_days" label="交期(天)" width="100" align="center" />
        <el-table-column prop="rating" label="评级" width="100" align="center">
          <template #default="{ row }"><el-rate :model-value="row.rating" disabled size="small" /></template>
        </el-table-column>
        <el-table-column label="状态" width="90" align="center">
          <template #default="{ row }"><el-tag :type="row.status === 'active' ? 'success' : 'info'" size="small" effect="light">{{ row.status === 'active' ? '启用' : '停用' }}</el-tag></template>
        </el-table-column>
        <el-table-column label="操作" width="210" fixed="right" align="center">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openDetail(row)">供货清单</el-button>
            <el-button link type="primary" size="small" @click="openEdit(row)">编辑</el-button>
            <el-button link type="danger" size="small" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
        <template #empty><div class="erp-empty">暂无供应商数据</div></template>
      </el-table>
      <div class="erp-pagination">
        <el-pagination v-model:current-page="pagination.page" v-model:page-size="pagination.per_page"
          :total="pagination.total" :page-sizes="[10, 20, 50]" layout="total, sizes, prev, pager, next"
          @current-change="load" @size-change="load" />
      </div>
    </el-card>

    <el-dialog v-model="dialogVisible" :title="editing ? '编辑供应商' : '新增供应商'" width="720px">
      <el-form :model="form" :rules="rules" ref="formRef" label-width="100px">
        <el-row :gutter="16">
          <el-col :span="12"><el-form-item label="供应商编码" prop="code"><el-input v-model="form.code" :disabled="editing" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="供应商名称" prop="name"><el-input v-model="form.name" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="简称"><el-input v-model="form.short_name" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="供应商类型"><el-select v-model="form.supplier_type" style="width:100%"><el-option label="生产型" value="production" /><el-option label="贸易型" value="trading" /><el-option label="服务型" value="service" /></el-select></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="联系人"><el-input v-model="form.contact" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="联系电话"><el-input v-model="form.phone" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="邮箱"><el-input v-model="form.email" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="交期(天)"><el-input-number v-model="form.lead_time_days" :min="0" style="width:100%" /></el-form-item></el-col>
          <el-col :span="24"><el-form-item label="地址"><el-input v-model="form.address" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="纳税人识别号"><el-input v-model="form.tax_no" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="付款条件"><el-input v-model="form.payment_terms" placeholder="如：月结30天" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="开户行"><el-input v-model="form.bank" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="银行账号"><el-input v-model="form.bank_account" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="评级"><el-rate v-model="form.rating" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="状态"><el-switch v-model="form.status" active-value="active" inactive-value="inactive" /></el-form-item></el-col>
          <el-col :span="24"><el-form-item label="备注"><el-input v-model="form.remark" type="textarea" :rows="2" /></el-form-item></el-col>
        </el-row>
      </el-form>
      <template #footer><el-button @click="dialogVisible = false">取消</el-button><el-button type="primary" :loading="saving" @click="save">保存</el-button></template>
    </el-dialog>

    <el-drawer v-model="detailVisible" :title="`${current.name || ''} - 供货清单`" size="55%">
      <div class="erp-toolbar">
        <el-button type="primary" size="small" @click="openLinkCreate"><el-icon><Plus /></el-icon> 添加供货物料</el-button>
      </div>
      <el-table :data="supplierMaterials" size="small" border>
        <el-table-column prop="material_code" label="物料编码" width="120" />
        <el-table-column prop="material_name" label="物料名称" min-width="150" />
        <el-table-column prop="supplier_sku" label="供应商料号" width="140" />
        <el-table-column prop="price" label="采购价" width="110" align="right" />
        <el-table-column prop="moq" label="最小起订量" width="110" align="right" />
        <el-table-column prop="lead_time_days" label="交期(天)" width="90" align="center" />
        <el-table-column label="操作" width="80" align="center">
          <template #default="{ row }"><el-button link type="danger" size="small" @click="removeLink(row)">删除</el-button></template>
        </el-table-column>
      </el-table>
    </el-drawer>

    <el-dialog v-model="linkDialog" title="添加供货物料" width="520px">
      <el-form :model="linkForm" label-width="110px">
        <el-form-item label="物料" required>
          <el-select v-model="linkForm.material_id" filterable placeholder="请选择物料" style="width:100%">
            <el-option v-for="m in materials" :key="m.id" :label="`${m.code} ${m.name}`" :value="m.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="供应商料号"><el-input v-model="linkForm.supplier_sku" /></el-form-item>
        <el-form-item label="采购价"><el-input-number v-model="linkForm.price" :min="0" :precision="2" style="width:100%" /></el-form-item>
        <el-form-item label="最小起订量"><el-input-number v-model="linkForm.moq" :min="0" :precision="2" style="width:100%" /></el-form-item>
        <el-form-item label="交期(天)"><el-input-number v-model="linkForm.lead_time_days" :min="0" style="width:100%" /></el-form-item>
      </el-form>
      <template #footer><el-button @click="linkDialog = false">取消</el-button><el-button type="primary" @click="saveLink">保存</el-button></template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import materialsService from '@/services/materials'

const rows = ref([])
const loading = ref(false)
const saving = ref(false)
const dialogVisible = ref(false)
const editing = ref(false)
const formRef = ref(null)
const filters = reactive({ keyword: '', status: '' })
const pagination = reactive({ page: 1, per_page: 20, total: 0 })
const blank = () => ({ code: '', name: '', short_name: '', supplier_type: 'production', contact: '', phone: '', email: '', address: '', tax_no: '', bank: '', bank_account: '', payment_terms: '', lead_time_days: 0, rating: 3, status: 'active', remark: '' })
const form = reactive(blank())
const rules = { code: [{ required: true, message: '请输入编码', trigger: 'blur' }], name: [{ required: true, message: '请输入名称', trigger: 'blur' }] }

const typeName = (type) => ({ production: '生产型', trading: '贸易型', service: '服务型' }[type] || type || '-')

const detailVisible = ref(false)
const current = ref({})
const supplierMaterials = ref([])
const materials = ref([])
const linkDialog = ref(false)
const linkForm = reactive({ material_id: null, supplier_sku: '', price: 0, moq: 1, lead_time_days: 0 })

const load = async () => {
  loading.value = true
  try {
    const result = await materialsService.getSuppliers({ ...filters, page: pagination.page, per_page: pagination.per_page })
    rows.value = Array.isArray(result) ? result : (result.items || [])
    pagination.total = Array.isArray(result) ? result.length : (result.total || 0)
  } catch (e) { ElMessage.error('加载供应商失败：' + e.message) }
  finally { loading.value = false }
}
const reset = () => { filters.keyword = ''; filters.status = ''; pagination.page = 1; load() }
const openCreate = () => { editing.value = false; Object.assign(form, blank()); dialogVisible.value = true }
const openEdit = (row) => { editing.value = true; Object.assign(form, row); dialogVisible.value = true }
const save = async () => {
  await formRef.value.validate()
  saving.value = true
  try {
    editing.value ? await materialsService.updateSupplier(form.id, form) : await materialsService.createSupplier(form)
    ElMessage.success('保存成功'); dialogVisible.value = false; load()
  } catch (e) { ElMessage.error('保存失败：' + e.message) }
  finally { saving.value = false }
}
const remove = async (row) => {
  try {
    await ElMessageBox.confirm(`确定删除供应商「${row.name}」？`, '提示', { type: 'warning' })
    await materialsService.deleteSupplier(row.id); ElMessage.success('删除成功'); load()
  } catch (e) { if (e !== 'cancel') ElMessage.error('删除失败：' + e.message) }
}
const openDetail = async (row) => {
  current.value = row
  try {
    supplierMaterials.value = await materialsService.getSupplierMaterials({ supplier_id: row.id })
  } catch (e) { ElMessage.error('加载供货清单失败：' + e.message) }
  detailVisible.value = true
}
const openLinkCreate = async () => {
  Object.assign(linkForm, { material_id: null, supplier_sku: '', price: 0, moq: 1, lead_time_days: 0 })
  if (!materials.value.length) {
    try { materials.value = await materialsService.getMaterials({ per_page: 200 }) } catch (e) { ElMessage.error('加载物料失败') }
  }
  linkDialog.value = true
}
const saveLink = async () => {
  if (!linkForm.material_id) return ElMessage.warning('请选择物料')
  try {
    await materialsService.createSupplierMaterial({ ...linkForm, supplier_id: current.value.id })
    ElMessage.success('添加成功'); linkDialog.value = false
    supplierMaterials.value = await materialsService.getSupplierMaterials({ supplier_id: current.value.id })
  } catch (e) { ElMessage.error('添加失败：' + e.message) }
}
const removeLink = async (row) => {
  try {
    await materialsService.deleteSupplierMaterial(row.id)
    supplierMaterials.value = await materialsService.getSupplierMaterials({ supplier_id: current.value.id })
  } catch (e) { ElMessage.error('删除失败：' + e.message) }
}
onMounted(load)
</script>
