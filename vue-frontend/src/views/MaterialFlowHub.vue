<template>
  <div class="erp-page">
    <div class="erp-page-header">
      <div class="erp-header-title">
        <div class="erp-header-icon"><el-icon><Box /></el-icon></div>
        <div>
          <h1>{{ config.title }}</h1>
          <p>{{ config.subtitle }}</p>
        </div>
      </div>
      <div class="erp-header-actions">
        <el-button v-if="config.extraAction" @click="runExtra">
          <el-icon><Refresh /></el-icon> {{ config.extraAction }}
        </el-button>
        <el-button v-if="config.canCreate" type="primary" class="btn-gradient" @click="openCreate">
          <el-icon><Plus /></el-icon> 新建
        </el-button>
      </div>
    </div>

    <!-- 追溯专用视图 -->
    <el-card v-if="kind === 'trace'" class="erp-card">
      <template #header>
        <div class="erp-card-header"><span class="erp-card-title"><el-icon><Search /></el-icon> 正向 / 反向追溯与召回影响</span></div>
      </template>
      <el-form inline>
        <el-form-item label="查询方式">
          <el-radio-group v-model="traceMode">
            <el-radio-button label="sn">序列号 SN</el-radio-button>
            <el-radio-button label="batch">批次号</el-radio-button>
            <el-radio-button label="recall">召回影响</el-radio-button>
          </el-radio-group>
        </el-form-item>
        <el-form-item :label="traceMode === 'sn' ? '序列号' : '批次号'">
          <el-input v-model="traceKey" placeholder="请输入 SN 或批次号" clearable style="width:280px" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="runTrace"><el-icon><Search /></el-icon> 追溯</el-button>
        </el-form-item>
      </el-form>
      <div v-if="traceResult" class="trace-result">
        <el-descriptions :column="3" border size="small" title="追溯结果">
          <el-descriptions-item v-for="(val, key) in traceSummary" :key="key" :label="key">{{ val }}</el-descriptions-item>
        </el-descriptions>
        <el-divider content-position="left">事件 / 流水明细</el-divider>
        <el-table :data="traceRows" border stripe size="small">
          <el-table-column prop="event_time" label="时间" width="170" />
          <el-table-column prop="event_type" label="事件" width="130" />
          <el-table-column prop="doc_no" label="单据" width="160" />
          <el-table-column prop="from_status" label="原状态" width="100" />
          <el-table-column prop="to_status" label="新状态" width="100" />
          <el-table-column prop="detail" label="详情" min-width="200" show-overflow-tooltip />
        </el-table>
      </div>
      <div v-else class="erp-empty">输入序列号或批次号开始追溯</div>
    </el-card>

    <!-- 校验规则与错误码字典（管理员只读） -->
    <el-card v-else-if="kind === 'validation-rules'" class="erp-card">
      <template #header>
        <div class="erp-card-header"><span class="erp-card-title"><el-icon><Warning /></el-icon> 数据校验规则、错误码与职责分离矩阵</span></div>
      </template>
      <el-descriptions :column="2" border size="small" title="校验层级">
        <el-descriptions-item v-for="(rules, level) in validationRules.levels" :key="level" :label="level">
          {{ (rules || []).join('；') }}
        </el-descriptions-item>
      </el-descriptions>
      <el-divider content-position="left">统一错误码</el-divider>
      <el-table :data="errorCodeRows" border stripe size="small">
        <el-table-column prop="code" label="错误码" width="220" />
        <el-table-column prop="desc" label="说明" min-width="260" />
      </el-table>
      <el-divider content-position="left">职责分离（SoD）刚性约束</el-divider>
      <el-table :data="sodRows" border stripe size="small">
        <el-table-column prop="code" label="规则编码" width="140" />
        <el-table-column prop="description" label="禁止组合" min-width="240" />
        <el-table-column prop="forbidden_actions" label="冲突动作" min-width="240">
          <template #default="{ row }">{{ (row.forbidden_actions || []).join(', ') }}</template>
        </el-table-column>
        <el-table-column prop="protected_action" label="受保护动作" width="220" />
      </el-table>
    </el-card>

    <!-- 报表目录与统一导出 -->
    <el-card v-else-if="kind === 'reports'" class="erp-card">
      <template #header>
        <div class="erp-card-header"><span class="erp-card-title"><el-icon><DataAnalysis /></el-icon> 物料报表目录与导出</span></div>
      </template>
      <el-form inline>
        <el-form-item label="报表类型">
          <el-select v-model="reportType" style="width:240px" @change="loadReport">
            <el-option v-for="r in reportOptions" :key="r.value" :label="r.label" :value="r.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="开始日期"><el-date-picker v-model="reportParams.start_date" type="date" value-format="YYYY-MM-DD" /></el-form-item>
        <el-form-item label="结束日期"><el-date-picker v-model="reportParams.end_date" type="date" value-format="YYYY-MM-DD" /></el-form-item>
        <el-form-item>
          <el-button type="primary" @click="loadReport">查询</el-button>
          <el-button @click="exportCurrentReport"><el-icon><Download /></el-icon> 导出 Excel</el-button>
        </el-form-item>
      </el-form>
      <el-table :data="reportRows" border stripe size="small" v-loading="loading">
        <el-table-column v-for="col in reportColumns" :key="col" :prop="col" :label="col" min-width="140" show-overflow-tooltip />
      </el-table>
      <div class="erp-pagination">
        <el-pagination layout="total, prev, pager, next" :total="reportTotal"
          v-model:current-page="reportPage" :page-size="20" @current-change="loadReport" />
      </div>
    </el-card>

    <!-- 通用业务工作台 -->
    <template v-else>
      <el-card class="erp-card">
        <template #header>
          <div class="erp-card-header">
            <span class="erp-card-title"><el-icon><List /></el-icon> {{ config.listTitle }}</span>
            <span class="erp-muted">共 {{ pagination.total }} 条</span>
          </div>
        </template>
        <el-form inline class="erp-toolbar">
          <el-form-item v-if="config.views" label="视图">
            <el-radio-group v-model="activeView" @change="load">
              <el-radio-button v-for="v in config.views" :key="v.value" :label="v.value">{{ v.label }}</el-radio-button>
            </el-radio-group>
          </el-form-item>
          <el-form-item v-if="config.statusOptions" label="状态">
            <el-select v-model="filters.status" clearable placeholder="全部" style="width:150px" @change="load">
              <el-option v-for="opt in config.statusOptions" :key="opt.value" :label="opt.label" :value="opt.value" />
            </el-select>
          </el-form-item>
          <el-form-item v-if="config.docTypeOptions" label="单据类型">
            <el-select v-model="filters.doc_type" clearable placeholder="全部" style="width:150px" @change="load">
              <el-option v-for="opt in config.docTypeOptions" :key="opt.value" :label="opt.label" :value="opt.value" />
            </el-select>
          </el-form-item>
          <el-form-item v-if="config.keyword" label="关键字">
            <el-input v-model="filters.keyword" clearable placeholder="单号 / 物料" style="width:200px" @keyup.enter="load" />
          </el-form-item>
          <el-form-item>
            <el-button type="primary" @click="load"><el-icon><Search /></el-icon> 查询</el-button>
            <el-button @click="resetFilters">重置</el-button>
          </el-form-item>
        </el-form>

        <el-table :data="rows" v-loading="loading" stripe border>
          <el-table-column v-for="col in config.columns" :key="col.prop"
                           :prop="col.prop" :label="col.label" :width="col.width"
                           :min-width="col.minWidth" show-overflow-tooltip>
            <template #default="{ row }">
              <el-tag v-if="col.tag" :type="tagType(row[col.prop])" size="small" effect="light">
                {{ statusLabel(row[col.prop]) || row[col.prop] || '-' }}
              </el-tag>
              <span v-else>{{ formatCell(row, col) }}</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" :width="config.actionsWidth || 220" align="center" fixed="right">
            <template #default="{ row }">
              <el-button v-for="act in config.actions" :key="act.action" link
                         :type="act.danger ? 'danger' : 'primary'" size="small"
                         @click="runAction(row, act)">{{ act.label }}</el-button>
            </template>
          </el-table-column>
          <template #empty><div class="erp-empty">暂无数据</div></template>
        </el-table>
        <div class="erp-pagination">
          <el-pagination v-model:current-page="pagination.page" v-model:page-size="pagination.per_page"
                         :total="pagination.total" :page-sizes="[10, 20, 50]"
                         layout="total, sizes, prev, pager, next"
                         @current-change="load" @size-change="load" />
        </div>
      </el-card>
    </template>

    <!-- 新建 / 处理弹窗（JSON 明细，保证所有业务字段可用） -->
    <el-dialog v-model="dialogVisible" :title="dialogTitle" width="680px">
      <el-form label-width="120px">
        <el-form-item label="业务数据 (JSON)">
          <el-input v-model="formJson" type="textarea" :rows="14" placeholder="请按接口字段填写 JSON 对象" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submitDialog">提交</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import api from '@/services/api'

const props = defineProps({ kind: { type: String, required: true } })
const kind = computed(() => props.kind)

const STATUS_LABELS = {
  draft: '草稿', pending: '待审批', pending_tech: '待鉴定', pending_approval: '待审批',
  approved: '已批准', partial: '部分执行', completed: '已完成', in_transit: '在途',
  rejected: '已驳回', cancelled: '已取消', void: '已作废', scrapped: '已报废',
  counting: '盘点中', reviewing: '复核中', open: '待处理', quarantined: '已隔离',
  decision_made: '已裁定', disposed: '已处置', closed: '已关闭',
  active: '启用', acknowledged: '已确认', resolved: '已消警', ignored: '已忽略',
  running: '审批中', waiting: '待处理', pass: '合格', fail: '不合格', concession: '让步接收',
  qualified: '合格', unqualified: '不合格', critical: '严重', warning: '警告',
  inbound: '入库', issue: '领用', outbound: '出库', return: '退料', transfer: '调拨',
  adjustment: '盘点调整', scrap: '报废', iqc: '来料检验', ipqc: '制程检验', oqc: '出货检验',
}

const CONFIG = {
  'stock-documents': {
    title: '统一库存单据工作台', subtitle: '入库 / 领用 / 出库 / 退料 / 调拨 / 盘点调整，支持审批、过账与红字冲销',
    listTitle: '库存单据', endpoint: '/materials/stock-documents', canCreate: true,
    keyword: true, statusOptions: ['draft', 'pending', 'approved', 'in_transit', 'partial', 'completed', 'cancelled'],
    docTypeOptions: ['inbound', 'issue', 'outbound', 'return', 'transfer', 'adjustment'],
    columns: [
      { prop: 'doc_no', label: '单据编号', width: 180 },
      { prop: 'doc_type', label: '类型', width: 100, tag: true },
      { prop: 'biz_type', label: '业务类型', width: 120 },
      { prop: 'status', label: '状态', width: 110, tag: true },
      { prop: 'source_no', label: '来源单号', width: 150 },
      { prop: 'created_at', label: '创建时间', width: 170 },
      { prop: 'remark', label: '备注', minWidth: 160 },
    ],
    actions: [
      { action: 'submit', label: '提交', when: 'draft' },
      { action: 'approve', label: '审批', when: 'pending' },
      { action: 'post', label: '过账', when: 'approved,partial,in_transit' },
      { action: 'reverse', label: '冲销', when: 'completed', danger: true },
    ],
    createTemplate: {
      doc_type: 'issue', biz_type: 'production', from_warehouse_id: 1,
      items: [{ material_id: 1, quantity: 1, unit_cost: 0 }]
    }
  },
  'scrap-orders': {
    title: '报废处置管理', subtitle: '技术鉴定 → 分级审批 → 隔离出库 → 财务核销闭环',
    listTitle: '报废单', endpoint: '/materials/scrap-orders', canCreate: true,
    statusOptions: ['draft', 'pending_tech', 'pending_approval', 'approved', 'scrapped'],
    columns: [
      { prop: 'scrap_no', label: '报废单号', width: 180 },
      { prop: 'reason_type', label: '报废原因', width: 130 },
      { prop: 'status', label: '状态', width: 120, tag: true },
      { prop: 'recovery_value', label: '残值', width: 110 },
      { prop: 'created_at', label: '创建时间', width: 170 },
    ],
    actions: [
      { action: 'submit', label: '提交', when: 'draft' },
      { action: 'assess', label: '技术鉴定', when: 'pending_tech' },
      { action: 'approve', label: '审批', when: 'pending_approval' },
      { action: 'dispose', label: '处置核销', when: 'approved', danger: true },
    ],
    createTemplate: {
      reason_type: 'damaged', items: [{ material_id: 1, warehouse_id: 1, location_id: 1, quantity: 1, unit_cost: 0 }]
    }
  },
  'inspections': {
    title: '来料与出货检验', subtitle: 'IQC / IPQC / OQC 检验判定、合格放行与不合格隔离',
    listTitle: '检验单', endpoint: '/materials/inspections', canCreate: true,
    statusOptions: ['pending', 'inspecting', 'qualified', 'unqualified', 'concession'],
    columns: [
      { prop: 'inspection_no', label: '检验单号', width: 180 },
      { prop: 'inspection_type', label: '检验类型', width: 110, tag: true },
      { prop: 'qty', label: '送检数', width: 100 },
      { prop: 'result', label: '判定', width: 100, tag: true },
      { prop: 'status', label: '状态', width: 110, tag: true },
      { prop: 'created_at', label: '创建时间', width: 170 },
    ],
    actions: [{ action: 'conclude', label: '判定' }],
    createTemplate: { inspection_type: 'iqc', qty: 1, sample_plan: 'sampling', items: [{ material_id: 1, qty_checked: 1, qty_pass: 1, qty_fail: 0 }] }
  },
  'nonconformities': {
    title: '不合格品与 MRB 处置', subtitle: '不合格登记、隔离、MRB 评审与退货/让步/返工/报废联动',
    listTitle: '不合格品单', endpoint: '/materials/nonconformities', canCreate: true,
    statusOptions: ['open', 'quarantined', 'mrb_pending', 'decision_made', 'disposed', 'closed'],
    columns: [
      { prop: 'nc_no', label: '不合格单号', width: 180 },
      { prop: 'qty', label: '数量', width: 100 },
      { prop: 'severity', label: '严重度', width: 100, tag: true },
      { prop: 'defect_code', label: '缺陷代码', width: 130 },
      { prop: 'status', label: '状态', width: 120, tag: true },
      { prop: 'created_at', label: '创建时间', width: 170 },
    ],
    actions: [{ action: 'mrb-decision', label: 'MRB 裁定' }],
    createTemplate: { material_id: 1, qty: 1, severity: 'major', defect_code: 'DIM', defect_desc: '' }
  },
  'alerts': {
    title: '库存预警中心', subtitle: '12 类预警扫描、确认、消警与处理闭环',
    listTitle: '预警列表', endpoint: '/materials/alerts', canCreate: false,
    extraAction: '立即扫描', statusOptions: ['active', 'acknowledged', 'resolved', 'ignored'],
    columns: [
      { prop: 'title', label: '预警标题', minWidth: 180 },
      { prop: 'alert_type', label: '类型', width: 120 },
      { prop: 'severity', label: '级别', width: 90, tag: true },
      { prop: 'current_value', label: '当前值', width: 100 },
      { prop: 'threshold_value', label: '阈值', width: 100 },
      { prop: 'status', label: '状态', width: 100, tag: true },
      { prop: 'last_triggered_at', label: '最近触发', width: 170 },
    ],
    actions: [
      { action: 'acknowledge', label: '确认', when: 'active' },
      { action: 'resolve', label: '消警', when: 'active,acknowledged' },
      { action: 'ignore', label: '忽略', when: 'active' },
    ]
  },
  'alert-rules': {
    title: '预警规则配置', subtitle: '全局/分类/物料/仓库多维度阈值、冷却期与通知角色',
    listTitle: '预警规则', endpoint: '/materials/alert-rules', canCreate: true,
    columns: [
      { prop: 'rule_code', label: '规则编码', width: 150 },
      { prop: 'rule_name', label: '规则名称', minWidth: 180 },
      { prop: 'scope_type', label: '适用范围', width: 110 },
      { prop: 'severity', label: '级别', width: 100, tag: true },
      { prop: 'enabled', label: '启用', width: 80 },
    ],
    actions: [],
    createTemplate: { rule_code: 'low_stock', rule_name: '低库存', scope_type: 'global', threshold_json: { safety_stock: 10 }, severity: 'warning', enabled: true, cooldown_hours: 24 }
  },
  'spec-templates': {
    title: '规格参数模板', subtitle: '按分类定义结构化技术参数、公差、检验方法与关键参数',
    listTitle: '参数模板', endpoint: '/materials/spec-templates', canCreate: true,
    columns: [
      { prop: 'code', label: '模板编码', width: 160 },
      { prop: 'name', label: '模板名称', minWidth: 180 },
      { prop: 'category_id', label: '分类ID', width: 100 },
      { prop: 'status', label: '状态', width: 100, tag: true },
      { prop: 'created_at', label: '创建时间', width: 170 },
    ],
    actions: [],
    createTemplate: { code: 'TPL-OPTICAL', name: '光模块参数模板', category_id: 1, fields: [{ field_code: 'wavelength', field_name: '工作波长', data_type: 'number', unit: 'nm', is_key: true, required: true }] }
  },
  'versions': {
    title: '版本与替代关系', subtitle: 'ECN 驱动物料版本迭代与有条件替代推荐',
    listTitle: '替代关系', endpoint: '/materials/substitutes', canCreate: true,
    statusOptions: ['draft', 'pending', 'active', 'expired', 'cancelled'],
    columns: [
      { prop: 'source_material_id', label: '主用物料ID', width: 120 },
      { prop: 'target_material_id', label: '替代物料ID', width: 120 },
      { prop: 'substitute_type', label: '替代类型', width: 120, tag: true },
      { prop: 'replace_ratio', label: '换算比', width: 100 },
      { prop: 'priority', label: '优先级', width: 90 },
      { prop: 'status', label: '状态', width: 100, tag: true },
    ],
    actions: [],
    createTemplate: { source_material_id: 1, target_material_id: 2, substitute_type: 'full', replace_ratio: 1, priority: 1 }
  },
  approvals: {
    title: '物料审批中心', subtitle: '待我审批 / 我发起 / 已办，按金额与风险分级逐级审批',
    listTitle: '审批实例', canCreate: false,
    views: [
      { value: 'pending', label: '待我审批' },
      { value: 'initiated', label: '我发起' },
      { value: 'done', label: '已办' },
    ],
    columns: [
      { prop: 'doc_type', label: '单据类型', width: 140 },
      { prop: 'doc_no', label: '单据编号', width: 180 },
      { prop: 'amount', label: '金额', width: 120 },
      { prop: 'current_step', label: '当前步骤', width: 100 },
      { prop: 'status', label: '状态', width: 100, tag: true },
      { prop: 'started_at', label: '发起时间', width: 170 },
    ],
    actions: [
      { action: 'approve', label: '通过', when: 'running' },
      { action: 'reject', label: '驳回', when: 'running', danger: true },
      { action: 'withdraw', label: '撤回', when: 'running' },
    ]
  },
  'supplier-performance': {
    title: '供应商绩效评分', subtitle: '准时交付率、来料合格率、资质状态与综合评分',
    listTitle: '供应商绩效', endpoint: '/materials/suppliers/performance', canCreate: false,
    columns: [
      { prop: 'supplier_code', label: '供应商编码', width: 150 },
      { prop: 'supplier_name', label: '供应商名称', minWidth: 180 },
      { prop: 'on_time_rate', label: '准时交付率%', width: 120 },
      { prop: 'quality_pass_rate', label: '来料合格率%', width: 120 },
      { prop: 'rating', label: '综合评分', width: 100 },
      { prop: 'qualification_status', label: '资质状态', width: 120, tag: true },
      { prop: 'status', label: '合作状态', width: 110, tag: true },
    ],
    actions: []
  }
}

const config = computed(() => CONFIG[kind.value] || CONFIG['stock-documents'])
const loading = ref(false)
const submitting = ref(false)
const rows = ref([])
const filters = reactive({ status: '', doc_type: '', keyword: '' })
const activeView = ref('pending')
const pagination = reactive({ page: 1, per_page: 20, total: 0 })
const dialogVisible = ref(false)
const dialogTitle = ref('')
const formJson = ref('')
const dialogMode = ref('create')
const dialogRow = ref(null)

// 追溯专用状态
const traceMode = ref('sn')
const traceKey = ref('')
const traceResult = ref(null)
const traceSummary = computed(() => {
  if (!traceResult.value) return {}
  const r = traceResult.value
  const out = {}
  for (const k of ['serial_number', 'batch_no', 'current_status', 'current_warehouse',
                   'current_location', 'warranty_start', 'warranty_end', 'total_qty',
                   'affected_qty', 'binding_count']) {
    if (r[k] !== undefined && r[k] !== null) out[k] = r[k]
  }
  if (r.affected_serials?.length) out['受影响SN数'] = r.affected_serials.length
  if (r.affected_customers?.length) out['受影响客户'] = r.affected_customers.join(', ')
  return out
})
const traceRows = computed(() => {
  const r = traceResult.value
  if (!r) return []
  return r.event_history || r.sn_events || r.transactions || []
})

function shortDate(v) {
  return v ? String(v).replace('T', ' ').slice(0, 19) : '-'
}
function statusLabel(v) {
  return STATUS_LABELS[v] || ''
}
function tagType(v) {
  if (['completed', 'active', 'qualified', 'pass', 'approved', 'resolved', 'scrapped'].includes(v)) return 'success'
  if (['critical', 'rejected', 'unqualified', 'fail', 'scrapped', 'cancelled'].includes(v)) return 'danger'
  if (['warning', 'pending', 'in_transit', 'acknowledged', 'running'].includes(v)) return 'warning'
  return 'info'
}
function formatCell(row, col) {
  const v = row[col.prop]
  if (v === null || v === undefined || v === '') return '-'
  if (String(col.prop).endsWith('_at') || col.prop === 'created_at') return shortDate(v)
  if (typeof v === 'object') return JSON.stringify(v)
  return v
}
function handleError(err) {
  const data = err?.response?.data || {}
  ElMessage.error(`${data.error || err.message || '操作失败'}${data.code ? ` [${data.code}]` : ''}`)
}

async function load() {
  if (kind.value === 'trace') return
  loading.value = true
  try {
    const params = { page: pagination.page, per_page: pagination.per_page }
    Object.entries(filters).forEach(([k, v]) => { if (v) params[k] = v })
    const url = kind.value === 'approvals'
      ? `/materials/approvals/${activeView.value}`
      : config.value.endpoint
    const res = await api.get(url, { params })
    rows.value = Array.isArray(res) ? res : (res.items || res.rows || [])
    pagination.total = res.total ?? rows.value.length
  } catch (e) {
    handleError(e)
  } finally {
    loading.value = false
  }
}

function resetFilters() {
  Object.keys(filters).forEach(k => { filters[k] = '' })
  pagination.page = 1
  load()
}

function openCreate() {
  dialogMode.value = 'create'
  dialogRow.value = null
  dialogTitle.value = `新建${config.value.listTitle}`
  formJson.value = JSON.stringify(config.value.createTemplate || {}, null, 2)
  dialogVisible.value = true
}

function runAction(row, act) {
  if (act.when) {
    const allowed = act.when.split(',')
    if (!allowed.includes(row.status)) {
      ElMessage.warning(`当前状态 ${row.status || '-'} 不支持「${act.label}」`)
      return
    }
  }
  if (act.action === 'reverse' || act.action === 'dispose' || act.action === 'reject') {
    ElMessageBox.prompt(`请输入${act.label}原因`, act.label, { inputPlaceholder: '原因说明' })
      .then(async ({ value }) => {
        await executeAction(row, act, { reason: value, comment: value, resolve_note: value })
      }).catch(() => {})
  } else if (act.action === 'conclude') {
    ElMessageBox.prompt('请输入判定结果：pass / fail / concession', '检验判定',
      { inputValue: 'pass' }).then(async ({ value }) => {
        await executeAction(row, act, { result: value })
      }).catch(() => {})
  } else if (act.action === 'mrb-decision') {
    ElMessageBox.prompt('请输入 MRB 处置：return_supplier / concession / sorting / rework / scrap / downgrade',
      'MRB 裁定', { inputValue: 'return_supplier' }).then(async ({ value }) => {
        await executeAction(row, act, { disposition: value, decision_reason: 'MRB 评审裁定' })
      }).catch(() => {})
  } else {
    executeAction(row, act, {})
  }
}

async function executeAction(row, act, payload) {
  try {
    if (kind.value === 'approvals') {
      await api.post(`/materials/approvals/${row.id}/${act.action}`, payload)
    } else if (kind.value === 'alerts') {
      await api.post(`/materials/alerts/${row.id}/${act.action}`, payload)
    } else {
      const base = config.value.endpoint
      await api.post(`${base}/${row.id}/${act.action}`, payload)
    }
    ElMessage.success(`${act.label}成功`)
    load()
  } catch (e) {
    handleError(e)
  }
}

async function runExtra() {
  try {
    if (kind.value === 'alerts') {
      const res = await api.post('/materials/alerts/scan', {})
      ElMessage.success(`扫描完成，新增 ${res.created || 0} 条预警`)
      load()
    }
  } catch (e) { handleError(e) }
}

async function submitDialog() {
  let data
  try {
    data = JSON.parse(formJson.value)
  } catch (e) {
    ElMessage.error('JSON 格式错误，请检查')
    return
  }
  submitting.value = true
  try {
    await api.post(config.value.endpoint, data)
    ElMessage.success('创建成功')
    dialogVisible.value = false
    load()
  } catch (e) {
    handleError(e)
  } finally {
    submitting.value = false
  }
}

async function runTrace() {
  if (!traceKey.value.trim()) {
    ElMessage.warning('请输入 SN 或批次号')
    return
  }
  try {
    if (traceMode.value === 'sn') {
      traceResult.value = await api.get(`/materials/serial-trace/${encodeURIComponent(traceKey.value.trim())}`)
    } else if (traceMode.value === 'batch') {
      traceResult.value = await api.get(`/materials/batches/${encodeURIComponent(traceKey.value.trim())}/trace`)
    } else {
      traceResult.value = await api.get('/materials/recall-impact', { params: { batch_no: traceKey.value.trim() } })
    }
    if (!traceRows.value.length) ElMessage.info('暂无事件流水')
  } catch (e) { handleError(e) }
}

// 校验规则与职责分离字典
const validationRules = ref({ error_codes: {}, levels: {} })
const sodRows = ref([])
const errorCodeRows = computed(() => {
  const codes = validationRules.value.error_codes || {}
  return Object.entries(codes).map(([code, desc]) => ({
    code, desc: typeof desc === 'string' ? desc : JSON.stringify(desc)
  }))
})
async function loadValidationRules() {
  try {
    const [rules, matrix] = await Promise.all([
      api.get('/materials/validation-rules'),
      api.get('/materials/permissions/matrix')
    ])
    validationRules.value = rules || {}
    sodRows.value = matrix?.sod_rules || []
  } catch (e) { handleError(e) }
}

// 报表目录与导出
const reportOptions = [
  { value: 'kitting', label: '齐套率报表' },
  { value: 'quality', label: '质检与不合格统计' },
  { value: 'supplier-performance', label: '供应商绩效' },
  { value: 'trace', label: '批次/序列号追溯台账' },
  { value: 'check-variance', label: '盘点差异分析' },
  { value: 'scrap', label: '报废与损失统计' },
  { value: 'alert-closure', label: '预警闭环率' },
  { value: 'stagnant-expiry', label: '呆滞与临期专项' },
]
const reportType = ref('stagnant-expiry')
const reportParams = reactive({ start_date: '', end_date: '' })
const reportPage = ref(1)
const reportRows = ref([])
const reportTotal = ref(0)
const reportColumns = computed(() =>
  reportRows.value.length ? Object.keys(reportRows.value[0]) : [])
async function loadReport() {
  loading.value = true
  try {
    const params = { page: reportPage.value, per_page: 20, ...reportParams }
    Object.keys(params).forEach(k => { if (!params[k]) delete params[k] })
    const res = await api.get(`/materials/reports/${reportType.value}`, { params })
    reportRows.value = Array.isArray(res) ? res : (res.items || res.rows || [])
    reportTotal.value = res.total ?? reportRows.value.length
  } catch (e) { handleError(e) } finally { loading.value = false }
}
async function exportCurrentReport() {
  try {
    const params = { ...reportParams }
    Object.keys(params).forEach(k => { if (!params[k]) delete params[k] })
    const res = await api.get(`/materials/reports/${reportType.value}/export`,
      { params, responseType: 'blob' })
    const disposition = res.headers?.['content-disposition'] || ''
    const match = disposition.match(/filename=([^;]+)/)
    const filename = match ? match[1] : `${reportType.value}.xlsx`
    const url = URL.createObjectURL(res.data instanceof Blob ? res.data : new Blob([res]))
    const a = document.createElement('a')
    a.href = url
    a.download = filename
    a.click()
    URL.revokeObjectURL(url)
    ElMessage.success('报表已导出')
  } catch (e) { handleError(e) }
}

onMounted(() => {
  if (kind.value === 'validation-rules') loadValidationRules()
  else if (kind.value === 'reports') loadReport()
  else load()
})
</script>

<style scoped>
.trace-result { margin-top: 12px; }
</style>
