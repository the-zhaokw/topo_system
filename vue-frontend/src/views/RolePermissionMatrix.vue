<template>
  <div class="role-permission-matrix">
    <!-- 权限检查 -->
    <div v-if="!isAdmin" class="permission-denied">
      <el-result
        icon="warning"
        title="权限不足"
        sub-title="你没有权限访问角色权限矩阵页面"
      >
        <template #extra>
          <el-button type="primary" @click="$router.push('/dashboard')">
            返回首页
          </el-button>
        </template>
      </el-result>
    </div>

    <div v-else>
      <!-- 页面头部 -->
      <div class="page-header">
        <div class="header-content">
          <div class="header-title">
            <div class="title-icon-wrapper">
              <el-icon class="title-icon"><Grid /></el-icon>
            </div>
            <div class="title-text">
              <h1>角色权限矩阵</h1>
              <p class="subtitle">只读参考：查看各角色默认权限（行=权限项，列=角色）。实际授权请在权限模板或用户模块权限中修改。</p>
            </div>
          </div>
        </div>
      </div>

      <!-- 统计卡片 -->
      <el-row :gutter="16" class="stats-row">
        <el-col :xs="12" :sm="8" :md="6">
          <div class="stat-card stat-card-primary">
            <div class="stat-icon-wrapper stat-icon-wrapper-primary">
              <el-icon><UserFilled /></el-icon>
            </div>
            <div class="stat-content">
              <div class="stat-value">{{ roleList.length }}</div>
              <div class="stat-label">系统角色数</div>
            </div>
          </div>
        </el-col>
        <el-col :xs="12" :sm="8" :md="6">
          <div class="stat-card stat-card-success">
            <div class="stat-icon-wrapper stat-icon-wrapper-success">
              <el-icon><CircleCheck /></el-icon>
            </div>
            <div class="stat-content">
              <div class="stat-value">{{ allPermissionItems.length }}</div>
              <div class="stat-label">权限项总数</div>
            </div>
          </div>
        </el-col>
        <el-col :xs="12" :sm="8" :md="6">
          <div class="stat-card stat-card-info">
            <div class="stat-icon-wrapper stat-icon-wrapper-info">
              <el-icon><Files /></el-icon>
            </div>
            <div class="stat-content">
              <div class="stat-value">{{ categoryList.length }}</div>
              <div class="stat-label">权限分类数</div>
            </div>
          </div>
        </el-col>
        <el-col :xs="12" :sm="8" :md="6">
          <div class="stat-card stat-card-warning">
            <div class="stat-icon-wrapper stat-icon-wrapper-warning">
              <el-icon><Star /></el-icon>
            </div>
            <div class="stat-content">
              <div class="stat-value">{{ fullAccessRoleCount }}</div>
              <div class="stat-label">全权限角色</div>
            </div>
          </div>
        </el-col>
      </el-row>

      <!-- 主内容 -->
      <el-card shadow="never" class="main-card">
        <!-- 工具栏 -->
        <div class="toolbar">
          <el-input
            v-model="searchKeyword"
            placeholder="搜索权限名称/编码/描述"
            style="width: 280px;"
            clearable
          >
            <template #prefix>
              <el-icon><Search /></el-icon>
            </template>
          </el-input>
          <el-select
            v-model="selectedCategory"
            placeholder="全部分类"
            clearable
            style="width: 180px;"
          >
            <el-option
              v-for="cat in categoryList"
              :key="cat.key"
              :label="cat.name"
              :value="cat.key"
            />
          </el-select>
          <el-select
            v-model="selectedRoles"
            multiple
            collapse-tags
            collapse-tags-tooltip
            placeholder="全部角色"
            style="width: 240px;"
          >
            <el-option
              v-for="role in roleList"
              :key="role.key"
              :label="role.name"
              :value="role.key"
            />
          </el-select>
          <el-checkbox v-model="onlyGranted" class="only-granted-checkbox">
            仅显示已授权项
          </el-checkbox>
          <el-button @click="resetFilters">
            <el-icon><Refresh /></el-icon>
            重置
          </el-button>
          <el-button type="primary" plain @click="$router.push('/users/permission-templates')">
            权限模板
          </el-button>
          <el-button type="success" plain @click="$router.push('/users/module-permissions')">
            用户模块权限
          </el-button>
        </div>

        <!-- 矩阵表格 -->
        <el-table
          v-loading="loading"
          :data="filteredRows"
          stripe
          border
          style="width: 100%"
          row-key="code"
          :header-cell-style="{ background: 'linear-gradient(135deg, #f0f9ff 0%, #e0f2fe 100%)', color: '#0c4a6e', fontWeight: 600, textAlign: 'center' }"
          max-height="calc(100vh - 420px)"
        >
          <el-table-column prop="name" label="权限项" min-width="200" fixed>
            <template #default="{ row }">
              <div class="perm-cell">
                <div class="perm-name">{{ row.name }}</div>
                <div class="perm-code">{{ row.code }}</div>
              </div>
            </template>
          </el-table-column>
          <el-table-column prop="categoryName" label="分类" width="140">
            <template #default="{ row }">
              <el-tag size="small" type="info" effect="plain">{{ row.categoryName }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column
            v-for="role in visibleRoles"
            :key="role.key"
            :label="role.name"
            min-width="110"
            align="center"
          >
            <template #header>
              <div class="role-header" @click="showRoleDetail(role)">
                <span>{{ role.name }}</span>
                <el-icon class="role-info-icon"><InfoFilled /></el-icon>
              </div>
            </template>
            <template #default="{ row }">
              <span v-if="roleHasPermission(role, row.code)" class="perm-granted">
                <el-icon><CircleCheckFilled /></el-icon>
              </span>
              <span v-else class="perm-denied">
                <el-icon><Minus /></el-icon>
              </span>
            </template>
          </el-table-column>
        </el-table>

        <div class="table-footer">
          <span>共 {{ filteredRows.length }} 项权限 · {{ visibleRoles.length }} 个角色</span>
          <span class="legend">
            <el-icon class="legend-granted"><CircleCheckFilled /></el-icon> 拥有
            <el-icon class="legend-denied"><Minus /></el-icon> 未拥有
          </span>
        </div>
      </el-card>

      <!-- 角色详情抽屉 -->
      <el-drawer v-model="roleDetailVisible" :title="currentRole?.name + ' - 角色详情'" size="420px">
        <div v-if="currentRole" class="role-detail">
          <div class="role-detail-header">
            <el-tag :type="currentRole.scope === 'system' ? 'danger' : 'primary'" effect="dark">
              {{ currentRole.scope === 'system' ? '系统级' : '项目级' }}
            </el-tag>
            <el-tag v-if="currentRole.permissions === 'all'" type="warning" effect="dark">
              全部权限
            </el-tag>
            <el-tag v-else type="success" effect="dark">
              {{ currentRole.permissions?.length || 0 }} 项权限
            </el-tag>
          </div>
          <div class="role-detail-desc">
            <strong>角色说明：</strong>{{ currentRole.description || '暂无说明' }}
          </div>
          <div class="role-detail-section">
            <h4>已授权权限</h4>
            <div v-if="currentRole.permissions === 'all'" class="all-perms-tip">
              <el-icon><CircleCheckFilled /></el-icon>
              该角色拥有系统所有权限（包括未来新增的权限）
            </div>
            <el-tree
              v-else
              :data="rolePermissionTree"
              :props="{ children: 'children', label: 'label' }"
              default-expand-all
              :expand-on-click-node="false"
            >
              <template #default="{ data }">
                <span class="tree-node">
                  <el-icon v-if="data.leaf"><CircleCheck /></el-icon>
                  <span>{{ data.label }}</span>
                </span>
              </template>
            </el-tree>
          </div>
        </div>
      </el-drawer>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useUserStore } from '@/stores/user'
import { apiService as api } from '@/services/api'
import { Search, Refresh, Grid, UserFilled, CircleCheck, CircleCheckFilled, Files, Star, InfoFilled, Minus } from '@element-plus/icons-vue'

const userStore = useUserStore()
const loading = ref(false)
const searchKeyword = ref('')
const selectedCategory = ref('')
const selectedRoles = ref([])
const onlyGranted = ref(false)
const allPermissions = ref({})
const rolesMap = ref({})

// 角色详情抽屉
const roleDetailVisible = ref(false)
const currentRole = ref(null)

// 管理员权限判断：系统管理员 / 拥有 module_perm:view 权限
const isAdmin = computed(() => {
  const u = userStore.currentUser
  if (!u) return false
  if (u.is_super_admin || u.is_admin) return true
  return userStore.hasPermission('module_perm:view')
})

// 权限分类列表（按 order 排序）
const categoryList = computed(() => {
  const arr = []
  for (const [key, cat] of Object.entries(allPermissions.value || {})) {
    arr.push({
      key,
      name: cat.name,
      order: cat.order ?? 999
    })
  }
  return arr.sort((a, b) => a.order - b.order)
})

// 所有权限项（扁平化）
const allPermissionItems = computed(() => {
  const items = []
  for (const [catKey, cat] of Object.entries(allPermissions.value || {})) {
    for (const perm of (cat.permissions || [])) {
      items.push({
        ...perm,
        categoryKey: catKey,
        categoryName: cat.name
      })
    }
  }
  return items
})

// 角色列表
const roleList = computed(() => {
  return Object.entries(rolesMap.value || {}).map(([key, role]) => ({
    key,
    ...role
  }))
})

// 拥有全部权限的角色数量
const fullAccessRoleCount = computed(() => {
  return roleList.value.filter(r => r.permissions === 'all').length
})

// 显示的角色列
const visibleRoles = computed(() => {
  if (selectedRoles.value.length === 0) return roleList.value
  return roleList.value.filter(r => selectedRoles.value.includes(r.key))
})

// 过滤后的权限行
const filteredRows = computed(() => {
  const kw = (searchKeyword.value || '').trim().toLowerCase()
  let rows = allPermissionItems.value

  if (selectedCategory.value) {
    rows = rows.filter(r => r.categoryKey === selectedCategory.value)
  }

  if (kw) {
    rows = rows.filter(r =>
      (r.name || '').toLowerCase().includes(kw) ||
      (r.code || '').toLowerCase().includes(kw) ||
      (r.description || '').toLowerCase().includes(kw)
    )
  }

  if (onlyGranted.value) {
    rows = rows.filter(r => visibleRoles.value.some(role => roleHasPermission(role, r.code)))
  }

  return rows
})

// 判断角色是否拥有某权限
const roleHasPermission = (role, code) => {
  if (!role) return false
  if (role.permissions === 'all') return true
  return Array.isArray(role.permissions) && role.permissions.includes(code)
}

// 角色权限树（用于详情抽屉）
const rolePermissionTree = computed(() => {
  if (!currentRole.value || currentRole.value.permissions === 'all') return []
  const grantedCodes = new Set(currentRole.value.permissions || [])
  return categoryList.value.map(cat => {
    const catPerms = (allPermissions.value[cat.key]?.permissions || [])
      .filter(p => grantedCodes.has(p.code))
      .map(p => ({ label: `${p.name}（${p.code}）`, leaf: true }))
    return {
      label: `${cat.name}（${catPerms.length}）`,
      children: catPerms
    }
  }).filter(node => node.children.length > 0)
})

// 显示角色详情
const showRoleDetail = (role) => {
  currentRole.value = role
  roleDetailVisible.value = true
}

// 重置筛选
const resetFilters = () => {
  searchKeyword.value = ''
  selectedCategory.value = ''
  selectedRoles.value = []
  onlyGranted.value = false
}

// 加载数据
const fetchData = async () => {
  loading.value = true
  try {
    const res = await api.getAllPermissions()
    allPermissions.value = res?.permissions || {}
    rolesMap.value = res?.roles || {}
  } catch (error) {
    console.error('加载权限矩阵失败:', error)
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  if (isAdmin.value) {
    fetchData()
  }
})
</script>

<style scoped>
.role-permission-matrix {
  padding: 20px;
}

.permission-denied {
  padding: 40px 0;
}

.page-header {
  margin-bottom: 20px;
}

.header-content {
  display: flex;
  justify-content: space-between;
  align-items: center;
}

.header-title {
  display: flex;
  align-items: center;
  gap: 14px;
}

.title-icon-wrapper {
  width: 48px;
  height: 48px;
  border-radius: 12px;
  background: linear-gradient(135deg, #38bdf8 0%, #0ea5e9 100%);
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 4px 12px rgba(14, 165, 233, 0.3);
}

.title-icon {
  font-size: 24px;
  color: #fff;
}

.title-text h1 {
  margin: 0;
  font-size: 22px;
  color: var(--text-primary, #1e293b);
}

.subtitle {
  margin: 4px 0 0;
  font-size: 13px;
  color: var(--text-secondary, #64748b);
}

.stats-row {
  margin-bottom: 20px;
}

.stat-card {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 18px;
  border-radius: 12px;
  background: #fff;
  border: 1px solid #e2e8f0;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.04);
}

.stat-icon-wrapper {
  width: 48px;
  height: 48px;
  border-radius: 12px;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 22px;
  flex-shrink: 0;
}

.stat-icon-wrapper-primary { background: #e0f2fe; color: #0284c7; }
.stat-icon-wrapper-success { background: #dcfce7; color: #16a34a; }
.stat-icon-wrapper-info { background: #f0f9ff; color: #0ea5e9; }
.stat-icon-wrapper-warning { background: #fef3c7; color: #d97706; }

.stat-value {
  font-size: 24px;
  font-weight: 700;
  color: #1e293b;
  line-height: 1.2;
}

.stat-label {
  font-size: 13px;
  color: #64748b;
  margin-top: 2px;
}

.main-card {
  border-radius: 12px;
}

.toolbar {
  display: flex;
  gap: 12px;
  align-items: center;
  flex-wrap: wrap;
  margin-bottom: 16px;
}

.only-granted-checkbox {
  margin-right: 0;
}

.perm-cell {
  padding: 4px 0;
}

.perm-name {
  font-weight: 600;
  color: #1e293b;
}

.perm-code {
  font-size: 11px;
  color: #94a3b8;
  font-family: monospace;
  margin-top: 2px;
}

.role-header {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  cursor: pointer;
}

.role-info-icon {
  color: #94a3b8;
  font-size: 13px;
}

.role-header:hover .role-info-icon {
  color: #0ea5e9;
}

.perm-granted {
  color: #16a34a;
  font-size: 18px;
}

.perm-denied {
  color: #cbd5e1;
  font-size: 18px;
}

.table-footer {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-top: 14px;
  font-size: 13px;
  color: #64748b;
}

.legend {
  display: flex;
  align-items: center;
  gap: 6px;
}

.legend-granted {
  color: #16a34a;
}

.legend-denied {
  color: #cbd5e1;
  margin-left: 8px;
}

/* 角色详情 */
.role-detail-header {
  display: flex;
  gap: 8px;
  margin-bottom: 16px;
}

.role-detail-desc {
  padding: 12px;
  background: #f8fafc;
  border-radius: 8px;
  font-size: 13px;
  color: #475569;
  line-height: 1.6;
  margin-bottom: 16px;
}

.role-detail-section h4 {
  margin: 0 0 12px;
  font-size: 14px;
  color: #1e293b;
}

.all-perms-tip {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px;
  background: #fef3c7;
  border-radius: 8px;
  color: #b45309;
  font-size: 13px;
}

.tree-node {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
}

.tree-node .el-icon {
  color: #16a34a;
}
</style>
