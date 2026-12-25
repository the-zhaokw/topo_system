<template>
  <div class="erp-page">
    <div class="erp-page-header">
      <div class="erp-header-title">
        <div class="erp-header-icon"><el-icon><ScaleToOriginal /></el-icon></div>
        <div><h1>计量单位管理</h1><p>单位主数据与单位换算关系</p></div>
      </div>
    </div>

    <el-card class="erp-card">
      <el-tabs v-model="tab">
        <el-tab-pane label="计量单位" name="units">
          <div class="erp-toolbar">
            <el-input v-model="keyword" placeholder="编码 / 名称" clearable style="width:220px" />
            <el-button type="primary" @click="loadUnits"><el-icon><Search /></el-icon> 查询</el-button>
            <el-button type="primary" class="btn-gradient" style="margin-left:auto" @click="openUnit()"><el-icon><Plus /></el-icon> 新增单位</el-button>
          </div>
          <el-table :data="units" v-loading="loading" stripe border>
            <el-table-column prop="code" label="单位编码" width="140" />
            <el-table-column prop="name" label="单位名称" min-width="140" />
            <el-table-column prop="symbol" label="符号" width="100" align="center" />
            <el-table-column prop="category" label="类别" width="120" />
            <el-table-column prop="precision" label="小数位" width="90" align="center" />
            <el-table-column label="基本单位" width="100" align="center">
              <template #default="{ row }"><el-tag :type="row.is_base ? 'success' : 'info'" size="small" effect="light">{{ row.is_base ? '是' : '否' }}</el-tag></template>
            </el-table-column>
            <el-table-column label="状态" width="90" align="center">
              <template #default="{ row }"><el-tag :type="row.status === 'active' ? 'success' : 'info'" size="small" effect="light">{{ row.status === 'active' ? '启用' : '停用' }}</el-tag></template>
            </el-table-column>
            <el-table-column label="操作" width="140" align="center" fixed="right">
              <template #default="{ row }">
                <el-button link type="primary" size="small" @click="openUnit(row)">编辑</el-button>
                <el-button link type="danger" size="small" @click="removeUnit(row)">删除</el-button>
              </template>
            </el-table-column>
            <template #empty><div class="erp-empty">暂无计量单位</div></template>
          </el-table>
        </el-tab-pane>

        <el-tab-pane label="单位换算" name="conversions">
          <div class="erp-toolbar">
            <el-button type="primary" class="btn-gradient" style="margin-left:auto" @click="openConversion"><el-icon><Plus /></el-icon> 新增换算</el-button>
          </div>
          <el-table :data="conversions" v-loading="loading" stripe border>
            <el-table-column prop="from_unit_name" label="源单位" min-width="150" />
            <el-table-column label="换算关系" width="120" align="center"><span class="erp-muted">1 × 系数 =</span></el-table-column>
            <el-table-column prop="to_unit_name" label="目标单位" min-width="150" />
            <el-table-column prop="factor" label="换算系数" width="130" align="right" />
            <el-table-column prop="remark" label="说明" min-width="150" show-overflow-tooltip />
            <el-table-column label="操作" width="140" align="center" fixed="right">
              <template #default="{ row }">
                <el-button link type="primary" size="small" @click="editConversion(row)">编辑</el-button>
                <el-button link type="danger" size="small" @click="removeConversion(row)">删除</el-button>
              </template>
            </el-table-column>
            <template #empty><div class="erp-empty">暂无换算关系</div></template>
          </el-table>
        </el-tab-pane>
      </el-tabs>
    </el-card>

    <el-dialog v-model="unitDialog" :title="editingUnit ? '编辑计量单位' : '新增计量单位'" width="520px">
      <el-form :model="unitForm" :rules="unitRules" ref="unitFormRef" label-width="100px">
        <el-form-item label="单位编码" prop="code"><el-input v-model="unitForm.code" :disabled="editingUnit" /></el-form-item>
        <el-form-item label="单位名称" prop="name"><el-input v-model="unitForm.name" /></el-form-item>
        <el-form-item label="符号"><el-input v-model="unitForm.symbol" /></el-form-item>
        <el-form-item label="类别"><el-input v-model="unitForm.category" placeholder="如：重量 / 长度 / 数量" /></el-form-item>
        <el-form-item label="小数位"><el-input-number v-model="unitForm.precision" :min="0" :max="6" /></el-form-item>
        <el-form-item label="基本单位"><el-switch v-model="unitForm.is_base" /></el-form-item>
        <el-form-item label="状态"><el-switch v-model="unitForm.status" active-value="active" inactive-value="inactive" /></el-form-item>
        <el-form-item label="描述"><el-input v-model="unitForm.description" type="textarea" :rows="2" /></el-form-item>
      </el-form>
      <template #footer><el-button @click="unitDialog = false">取消</el-button><el-button type="primary" @click="saveUnit">保存</el-button></template>
    </el-dialog>

    <el-dialog v-model="conversionDialog" :title="editingConversion ? '编辑换算关系' : '新增换算关系'" width="520px">
      <el-form :model="conversionForm" label-width="100px">
        <el-form-item label="源单位" required>
          <el-select v-model="conversionForm.from_unit_id" filterable style="width:100%">
            <el-option v-for="u in units" :key="u.id" :label="u.name" :value="u.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="目标单位" required>
          <el-select v-model="conversionForm.to_unit_id" filterable style="width:100%">
            <el-option v-for="u in units" :key="u.id" :label="u.name" :value="u.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="换算系数"><el-input-number v-model="conversionForm.factor" :min="0.000001" :precision="6" style="width:100%" /></el-form-item>
        <el-form-item label="说明"><el-input v-model="conversionForm.remark" /></el-form-item>
      </el-form>
      <template #footer><el-button @click="conversionDialog = false">取消</el-button><el-button type="primary" @click="saveConversion">保存</el-button></template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import materialsService from '@/services/materials'

const tab = ref('units')
const loading = ref(false)
const keyword = ref('')
const units = ref([])
const conversions = ref([])

const unitDialog = ref(false)
const editingUnit = ref(false)
const unitFormRef = ref(null)
const blankUnit = () => ({ code: '', name: '', symbol: '', category: '通用', precision: 2, is_base: false, status: 'active', description: '' })
const unitForm = reactive(blankUnit())
const unitRules = { code: [{ required: true, message: '请输入编码', trigger: 'blur' }], name: [{ required: true, message: '请输入名称', trigger: 'blur' }] }

const conversionDialog = ref(false)
const editingConversion = ref(false)
const blankConversion = () => ({ from_unit_id: null, to_unit_id: null, factor: 1, remark: '' })
const conversionForm = reactive(blankConversion())

const loadUnits = async () => {
  loading.value = true
  try {
    units.value = await materialsService.getUnits({ keyword: keyword.value })
    conversions.value = await materialsService.getUnitConversions()
  } catch (e) { ElMessage.error('加载单位数据失败：' + e.message) }
  finally { loading.value = false }
}
watch(tab, (value) => { if (value === 'conversions' && !units.value.length) loadUnits() })

const openUnit = (row) => { editingUnit.value = !!row; Object.assign(unitForm, row ? { ...row } : blankUnit()); unitDialog.value = true }
const saveUnit = async () => {
  await unitFormRef.value.validate()
  try {
    editingUnit.value ? await materialsService.updateUnit(unitForm.id, unitForm) : await materialsService.createUnit(unitForm)
    ElMessage.success('保存成功'); unitDialog.value = false; loadUnits()
  } catch (e) { ElMessage.error('保存失败：' + e.message) }
}
const removeUnit = async (row) => {
  try { await ElMessageBox.confirm(`确定删除单位「${row.name}」？`, '提示', { type: 'warning' }); await materialsService.deleteUnit(row.id); ElMessage.success('删除成功'); loadUnits() }
  catch (e) { if (e !== 'cancel') ElMessage.error('删除失败：' + e.message) }
}
const openConversion = () => { editingConversion.value = false; Object.assign(conversionForm, blankConversion()); conversionDialog.value = true }
const editConversion = (row) => { editingConversion.value = true; Object.assign(conversionForm, { ...row }); conversionDialog.value = true }
const saveConversion = async () => {
  if (!conversionForm.from_unit_id || !conversionForm.to_unit_id) return ElMessage.warning('请选择源单位和目标单位')
  try {
    editingConversion.value ? await materialsService.updateUnitConversion(conversionForm.id, conversionForm) : await materialsService.createUnitConversion(conversionForm)
    ElMessage.success('保存成功'); conversionDialog.value = false; loadUnits()
  } catch (e) { ElMessage.error('保存失败：' + e.message) }
}
const removeConversion = async (row) => {
  try { await ElMessageBox.confirm('确定删除该换算关系？', '提示', { type: 'warning' }); await materialsService.deleteUnitConversion(row.id); ElMessage.success('删除成功'); loadUnits() }
  catch (e) { if (e !== 'cancel') ElMessage.error('删除失败：' + e.message) }
}
onMounted(loadUnits)
</script>
