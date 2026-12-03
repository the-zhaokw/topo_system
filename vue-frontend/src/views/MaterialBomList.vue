<template>
  <div class="erp-page">
    <div class="erp-page-header">
      <div class="erp-header-title">
        <div class="erp-header-icon"><el-icon><Connection /></el-icon></div>
        <div><h1>物料清单 BOM</h1><p>成品与组件用量、损耗率及版本管理</p></div>
      </div>
      <div class="erp-header-actions"><el-button type="primary" class="btn-gradient" @click="openCreate"><el-icon><Plus /></el-icon> 新建 BOM</el-button></div>
    </div>

    <el-card class="erp-card">
      <template #header><div class="erp-card-header"><span class="erp-card-title"><el-icon><List /></el-icon> BOM 列表</span><span class="erp-muted">共 {{ pagination.total }} 条</span></div></template>
      <el-form inline class="erp-toolbar">
        <el-form-item label="关键字"><el-input v-model="filters.keyword" placeholder="BOM 编号 / 名称" clearable style="width:220px" @keyup.enter="load" /></el-form-item>
        <el-form-item label="状态"><el-select v-model="filters.status" clearable placeholder="全部" style="width:130px"><el-option label="启用" value="active" /><el-option label="停用" value="inactive" /></el-select></el-form-item>
        <el-form-item><el-button type="primary" @click="load"><el-icon><Search /></el-icon> 查询</el-button><el-button @click="reset">重置</el-button></el-form-item>
      </el-form>
      <el-table :data="rows" v-loading="loading" stripe border>
        <el-table-column type="expand">
          <template #default="{ row }">
            <el-table :data="row.items || []" size="small" style="margin:8px 24px">
              <el-table-column prop="material_code" label="组件编码" width="130" />
              <el-table-column prop="material_name" label="组件名称" min-width="160" />
              <el-table-column prop="quantity" label="用量" width="100" align="right" />
              <el-table-column prop="unit" label="单位" width="80" align="center" />
              <el-table-column label="损耗率" width="110" align="right"><template #default="{ row: item }">{{ Number(item.loss_rate || 0) }}%</template></el-table-column>
            </el-table>
          </template>
        </el-table-column>
        <el-table-column prop="bom_no" label="BOM 编号" width="150" />
        <el-table-column prop="name" label="BOM 名称" min-width="170" show-overflow-tooltip />
        <el-table-column prop="product_material_code" label="成品编码" width="130" />
        <el-table-column prop="product_material_name" label="成品名称" min-width="160" show-overflow-tooltip />
        <el-table-column prop="version" label="版本" width="90" align="center" />
        <el-table-column label="组件数" width="90" align="center"><template #default="{ row }">{{ row.items?.length || 0 }}</template></el-table-column>
        <el-table-column label="状态" width="90" align="center"><template #default="{ row }"><el-tag :type="row.status === 'active' ? 'success' : 'info'" size="small" effect="light">{{ row.status === 'active' ? '启用' : '停用' }}</el-tag></template></el-table-column>
        <el-table-column label="操作" width="160" align="center" fixed="right">
          <template #default="{ row }"><el-button link type="primary" size="small" @click="openEdit(row)">编辑</el-button><el-button link type="danger" size="small" @click="remove(row)">删除</el-button></template>
        </el-table-column>
        <template #empty><div class="erp-empty">暂无 BOM 数据</div></template>
      </el-table>
      <div class="erp-pagination"><el-pagination v-model:current-page="pagination.page" v-model:page-size="pagination.per_page" :total="pagination.total" :page-sizes="[10,20,50]" layout="total, sizes, prev, pager, next" @current-change="load" @size-change="load" /></div>
    </el-card>

    <el-dialog v-model="dialogVisible" :title="editing ? '编辑 BOM' : '新建 BOM'" width="900px" top="5vh">
      <el-form :model="form" :rules="rules" ref="formRef" label-width="95px">
        <el-row :gutter="16">
          <el-col :span="12"><el-form-item label="BOM 名称" prop="name"><el-input v-model="form.name" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="成品物料" prop="product_material_id"><el-select v-model="form.product_material_id" filterable style="width:100%"><el-option v-for="m in materials" :key="m.id" :label="`${m.code} ${m.name}`" :value="m.id" /></el-select></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="版本"><el-input v-model="form.version" /></el-form-item></el-col>
          <el-col :span="12"><el-form-item label="状态"><el-switch v-model="form.status" active-value="active" inactive-value="inactive" /></el-form-item></el-col>
          <el-col :span="24"><el-form-item label="备注"><el-input v-model="form.remark" /></el-form-item></el-col>
        </el-row>
      </el-form>
      <div class="erp-section-title">组件明细</div>
      <el-table :data="form.items" size="small" border>
        <el-table-column label="组件物料" min-width="220"><template #default="{ row }"><el-select v-model="row.material_id" filterable style="width:100%" @change="onMaterialChange(row)"><el-option v-for="m in materials" :key="m.id" :label="`${m.code} ${m.name}`" :value="m.id" /></el-select></template></el-table-column>
        <el-table-column label="用量" width="120"><template #default="{ row }"><el-input-number v-model="row.quantity" :min="0" :precision="3" size="small" style="width:100%" /></template></el-table-column>
        <el-table-column label="单位" width="100"><template #default="{ row }"><el-input v-model="row.unit" size="small" /></template></el-table-column>
        <el-table-column label="损耗率%" width="120"><template #default="{ row }"><el-input-number v-model="row.loss_rate" :min="0" :max="100" size="small" style="width:100%" /></template></el-table-column>
        <el-table-column label="操作" width="70" align="center"><template #default="{ row, $index }"><el-button link type="danger" size="small" @click="form.items.splice($index,1)">删除</el-button></template></el-table-column>
      </el-table>
      <div class="erp-toolbar" style="margin-top:12px"><el-button size="small" @click="form.items.push({ material_id:null, quantity:1, unit:'', loss_rate:0 })"><el-icon><Plus /></el-icon> 添加组件</el-button></div>
      <template #footer><el-button @click="dialogVisible=false">取消</el-button><el-button type="primary" :loading="saving" @click="save">保存</el-button></template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import materialsService from '@/services/materials'

const rows = ref([]); const loading = ref(false); const saving = ref(false)
const materials = ref([])
const filters = reactive({ keyword: '', status: '' })
const pagination = reactive({ page: 1, per_page: 20, total: 0 })
const dialogVisible = ref(false); const editing = ref(false); const formRef = ref(null)
const blank = () => ({ name: '', product_material_id: null, version: '1.0', status: 'active', remark: '', items: [] })
const form = reactive(blank())
const rules = { name: [{ required: true, message: '请输入 BOM 名称', trigger: 'blur' }], product_material_id: [{ required: true, message: '请选择成品物料', trigger: 'change' }] }

const load = async () => {
  loading.value = true
  try {
    const result = await materialsService.getBoms({ ...filters, page: pagination.page, per_page: pagination.per_page })
    rows.value = result.items || []; pagination.total = result.total || 0
  } catch (e) { ElMessage.error('加载 BOM 失败：' + e.message) }
  finally { loading.value = false }
}
const reset = () => { filters.keyword = ''; filters.status = ''; pagination.page = 1; load() }
const openCreate = () => { editing.value = false; Object.assign(form, blank()); dialogVisible.value = true }
const openEdit = (row) => { editing.value = true; Object.assign(form, JSON.parse(JSON.stringify(row))); dialogVisible.value = true }
const onMaterialChange = (row) => { const m = materials.value.find((i) => i.id === row.material_id); if (m) row.unit = m.unit }
const save = async () => {
  await formRef.value.validate()
  if (!form.items.length || form.items.some((i) => !i.material_id)) return ElMessage.warning('请填写完整组件明细')
  saving.value = true
  try {
    editing.value ? await materialsService.updateBom(form.id, form) : await materialsService.createBom(form)
    ElMessage.success('保存成功'); dialogVisible.value = false; load()
  } catch (e) { ElMessage.error('保存失败：' + e.message) }
  finally { saving.value = false }
}
const remove = async (row) => {
  try { await ElMessageBox.confirm(`确定删除 BOM「${row.name}」？`, '提示', { type: 'warning' }); await materialsService.deleteBom(row.id); ElMessage.success('删除成功'); load() }
  catch (e) { if (e !== 'cancel') ElMessage.error('删除失败：' + e.message) }
}
onMounted(async () => {
  try { materials.value = await materialsService.getMaterials({ per_page: 200 }) } catch (e) { ElMessage.error('加载物料失败') }
  load()
})
</script>
