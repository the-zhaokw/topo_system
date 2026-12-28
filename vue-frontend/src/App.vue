<template>
  <div id="app">
    <!-- 加载状态 -->
    <div v-if="isInitializing" class="loading-container">
      <div class="loading-spinner">
        <el-icon class="loading-icon"><Loading /></el-icon>
        <span>系统初始化中...</span>
      </div>
    </div>

    <!-- 登录页与独立工作区（如个人计划）不套用主系统导航 -->
    <router-view v-if="!isInitializing && isRouteReady && ($route.path === '/login' || $route.meta.standalone)" />

    <!-- 移动端菜单 -->
    <MobileMenu
      v-if="!isInitializing && isRouteReady && $route.path !== '/login' && !$route.meta.standalone"
      :is-mobile="isMobile"
      :is-menu-open="isMenuOpen"
      @close="closeMenu"
    />

    <!-- 移动端底部 Tab 栏 -->
    <MobileTabBar v-if="!isInitializing && isRouteReady && $route.path !== '/login' && !$route.meta.standalone && isMobile" />

    <!-- 桌面端布局 -->
    <el-container v-if="!isInitializing && isRouteReady && $route.path !== '/login' && !$route.meta.standalone" class="app-container" :class="{ 'mobile-layout': isMobile }">
      <!-- 侧边栏导航（仅桌面端显示） -->
      <el-aside v-if="!isMobile" width="260px" class="sidebar">
        <div class="logo">
          <div class="logo-icon">
            <el-icon><Warning /></el-icon>
          </div>
          <span>TOPO系统</span>
        </div>
        
        <el-menu
          :default-active="$route.path"
          router
          :collapse-transition="false"
          class="sidebar-menu"
          background-color="transparent"
          text-color="#0c4a6e"
          active-text-color="#ffffff"
        >
          <el-menu-item index="/dashboard">
          <el-icon><House /></el-icon>
          <span>个人工作台</span>
        </el-menu-item>

        <el-sub-menu v-if="currentUser && hasModule('module:project')" index="projects">
          <template #title>
            <el-icon><Folder /></el-icon>
            <span>项目管理</span>
          </template>
          <el-menu-item index="/projects/list">
            <el-icon><List /></el-icon>
            <span>项目列表</span>
          </el-menu-item>
          <el-menu-item index="/projects/statistics">
            <el-icon><DataAnalysis /></el-icon>
            <span>项目统计</span>
          </el-menu-item>
          <el-menu-item index="/projects/custom-report">
            <el-icon><PieChart /></el-icon>
            <span>自定义报表</span>
          </el-menu-item>
          <el-menu-item index="/projects/rd-management">
            <el-icon><Grid /></el-icon>
            <span>项目研发管理</span>
          </el-menu-item>
        </el-sub-menu>

        <el-sub-menu v-if="currentUser && hasModule('module:bug')" index="bugs">
          <template #title>
            <el-icon><Document /></el-icon>
            <span>缺陷管理</span>
          </template>
          <el-menu-item index="/bugs/list">
            <el-icon><List /></el-icon>
            <span>缺陷列表</span>
          </el-menu-item>
          <el-menu-item index="/bugs/statistics">
            <el-icon><DataAnalysis /></el-icon>
            <span>Bug 统计</span>
          </el-menu-item>
        </el-sub-menu>

        <el-sub-menu v-if="currentUser && hasModule('module:attendance')" index="attendance">
          <template #title>
            <el-icon><Clock /></el-icon>
            <span>考勤管理系统</span>
          </template>
          <el-menu-item index="/attendance/records">
            <el-icon><List /></el-icon>
            <span>考勤记录</span>
          </el-menu-item>
          <el-menu-item v-if="currentUser && canViewEmployeeAttendance" index="/attendance/employee-records">
            <el-icon><User /></el-icon>
            <span>员工考勤记录</span>
          </el-menu-item>
          <el-menu-item index="/attendance/leave-application">
            <el-icon><DocumentAdd /></el-icon>
            <span>请假申请</span>
          </el-menu-item>
          <el-menu-item index="/attendance/overtime-application">
            <el-icon><Clock /></el-icon>
            <span>加班申请</span>
          </el-menu-item>
          <el-menu-item v-if="currentUser && hasAttendanceManagePermission" index="/attendance/leave-approval">
            <el-icon><Checked /></el-icon>
            <span>请假审批</span>
          </el-menu-item>
          <el-menu-item v-if="currentUser && hasAttendanceManagePermission" index="/attendance/overtime-approval">
            <el-icon><Clock /></el-icon>
            <span>加班审批</span>
          </el-menu-item>
          <el-menu-item v-if="currentUser && hasAttendanceManagePermission" index="/attendance/shifts">
            <el-icon><Calendar /></el-icon>
            <span>排班管理</span>
          </el-menu-item>
          <el-menu-item index="/attendance/reports">
            <el-icon><DataAnalysis /></el-icon>
            <span>统计报表</span>
          </el-menu-item>
        </el-sub-menu>

        <el-sub-menu v-if="currentUser && hasModule('module:material')" index="materials">
          <template #title>
            <el-icon><Box /></el-icon>
            <span>物料管理系统</span>
          </template>
          <el-menu-item index="/materials/dashboard">
            <el-icon><DataBoard /></el-icon>
            <span>物料工作台</span>
          </el-menu-item>
          <el-menu-item-group title="主数据管理">
            <el-menu-item index="/materials/list">
              <el-icon><Goods /></el-icon>
              <span>物料管理</span>
            </el-menu-item>
            <el-menu-item index="/materials/categories">
              <el-icon><Collection /></el-icon>
              <span>物料分类</span>
            </el-menu-item>
            <el-menu-item index="/materials/suppliers">
              <el-icon><OfficeBuilding /></el-icon>
              <span>供应商管理</span>
            </el-menu-item>
            <el-menu-item index="/materials/units">
              <el-icon><ScaleToOriginal /></el-icon>
              <span>计量单位</span>
            </el-menu-item>
            <el-menu-item index="/materials/boms">
              <el-icon><Connection /></el-icon>
              <span>物料清单 BOM</span>
            </el-menu-item>
            <el-menu-item index="/materials/relationships">
              <el-icon><Link /></el-icon>
              <span>物料关系</span>
            </el-menu-item>
            <el-menu-item index="/materials/spec-templates">
              <el-icon><Collection /></el-icon>
              <span>规格参数模板</span>
            </el-menu-item>
            <el-menu-item index="/materials/versions">
              <el-icon><Connection /></el-icon>
              <span>版本与替代关系</span>
            </el-menu-item>
            <el-menu-item index="/materials/validation-rules">
              <el-icon><Warning /></el-icon>
              <span>校验规则与SoD</span>
            </el-menu-item>
          </el-menu-item-group>
          <el-menu-item-group title="采购管理">
            <el-menu-item index="/materials/requisitions">
              <el-icon><Document /></el-icon>
              <span>采购申请</span>
            </el-menu-item>
            <el-menu-item index="/materials/purchase-orders">
              <el-icon><ShoppingCart /></el-icon>
              <span>采购订单</span>
            </el-menu-item>
            <el-menu-item index="/materials/goods-receipts">
              <el-icon><BottomLeft /></el-icon>
              <span>采购收货</span>
            </el-menu-item>
          </el-menu-item-group>
          <el-menu-item-group title="库存管理">
            <el-menu-item index="/materials/warehouses">
              <el-icon><HomeFilled /></el-icon>
              <span>仓库管理</span>
            </el-menu-item>
            <el-menu-item index="/materials/locations">
              <el-icon><MapLocation /></el-icon>
              <span>库位管理</span>
            </el-menu-item>
            <el-menu-item index="/materials/inventory">
              <el-icon><TrendCharts /></el-icon>
              <span>库存管理</span>
            </el-menu-item>
            <el-menu-item index="/materials/inventory-checks">
              <el-icon><Files /></el-icon>
              <span>库存盘点</span>
            </el-menu-item>
            <el-menu-item index="/materials/batches">
              <el-icon><CollectionTag /></el-icon>
              <span>批次效期</span>
            </el-menu-item>
            <el-menu-item index="/materials/reservations">
              <el-icon><Lock /></el-icon>
              <span>库存预留</span>
            </el-menu-item>
            <el-menu-item index="/materials/serial-numbers">
              <el-icon><Ticket /></el-icon>
              <span>序列号管理</span>
            </el-menu-item>
            <el-menu-item index="/materials/stock-documents">
              <el-icon><Document /></el-icon>
              <span>库存单据工作台</span>
            </el-menu-item>
            <el-menu-item index="/materials/scrap-orders">
              <el-icon><Warning /></el-icon>
              <span>报废处置</span>
            </el-menu-item>
          </el-menu-item-group>
          <el-menu-item-group title="质量与追溯">
            <el-menu-item index="/materials/inspections">
              <el-icon><Checked /></el-icon>
              <span>检验管理</span>
            </el-menu-item>
            <el-menu-item index="/materials/nonconformities">
              <el-icon><Warning /></el-icon>
              <span>不合格与 MRB</span>
            </el-menu-item>
            <el-menu-item index="/materials/trace">
              <el-icon><Connection /></el-icon>
              <span>全链路追溯与召回</span>
            </el-menu-item>
          </el-menu-item-group>
          <el-menu-item-group title="预警与审批">
            <el-menu-item index="/materials/alerts">
              <el-icon><Bell /></el-icon>
              <span>预警中心</span>
            </el-menu-item>
            <el-menu-item index="/materials/alert-rules">
              <el-icon><Setting /></el-icon>
              <span>预警规则</span>
            </el-menu-item>
            <el-menu-item index="/materials/approvals">
              <el-icon><Checked /></el-icon>
              <span>物料审批中心</span>
            </el-menu-item>
          </el-menu-item-group>
          <el-menu-item-group title="销售管理">
            <el-menu-item index="/materials/sales-orders">
              <el-icon><Sell /></el-icon>
              <span>销售订单</span>
            </el-menu-item>
            <el-menu-item index="/materials/delivery-notes">
              <el-icon><Van /></el-icon>
              <span>销售发货</span>
            </el-menu-item>
          </el-menu-item-group>
          <el-menu-item-group title="统计分析">
            <el-menu-item index="/materials/reports">
              <el-icon><PieChart /></el-icon>
              <span>物料报表</span>
            </el-menu-item>
            <el-menu-item index="/materials/erp-reports">
              <el-icon><DataAnalysis /></el-icon>
              <span>ERP 经营分析</span>
            </el-menu-item>
            <el-menu-item index="/materials/supplier-performance">
              <el-icon><TrendCharts /></el-icon>
              <span>供应商绩效</span>
            </el-menu-item>
            <el-menu-item index="/materials/reports-hub">
              <el-icon><Download /></el-icon>
              <span>全链路报表与导出</span>
            </el-menu-item>
          </el-menu-item-group>
        </el-sub-menu>

        <el-sub-menu v-if="currentUser && hasModule('module:contract')" index="contracts">
          <template #title>
            <el-icon><Document /></el-icon>
            <span>合同管理系统</span>
          </template>
          <el-menu-item index="/contracts/list">
            <el-icon><List /></el-icon>
            <span>合同列表</span>
          </el-menu-item>
          <el-menu-item index="/contracts/statistics">
            <el-icon><DataAnalysis /></el-icon>
            <span>统计报表</span>
          </el-menu-item>
        </el-sub-menu>

        <el-sub-menu index="users" v-if="currentUser && hasModule('module:user')">
          <template #title>
            <el-icon><User /></el-icon>
            <span>用户管理</span>
          </template>
          <el-menu-item index="/users/list">
            <el-icon><List /></el-icon>
            <span>用户列表</span>
          </el-menu-item>
          <el-menu-item v-if="currentUser && canManageModulePerms" index="/users/module-permissions">
            <el-icon><Lock /></el-icon>
            <span>模块权限管理</span>
          </el-menu-item>
          <el-menu-item v-if="currentUser && canManageTemplates" index="/users/permission-templates">
            <el-icon><CollectionTag /></el-icon>
            <span>权限模板</span>
          </el-menu-item>
          <el-menu-item v-if="currentUser && canManageModulePerms" index="/users/role-permission-matrix">
            <el-icon><Grid /></el-icon>
            <span>角色权限矩阵</span>
          </el-menu-item>
        </el-sub-menu>

        <el-menu-item v-if="currentUser && hasModule('module:activity')" index="/activities">
          <el-icon><Clock /></el-icon>
          <span>活动记录</span>
        </el-menu-item>

        <el-sub-menu v-if="currentUser && hasModule('module:knowledge')" index="knowledge-group">
          <template #title>
            <el-icon><Reading /></el-icon>
            <span>知识库</span>
          </template>
          <el-menu-item index="/knowledge">
            <el-icon><Document /></el-icon>
            <span>知识文档</span>
          </el-menu-item>
          <el-menu-item index="/wiki">
            <el-icon><Connection /></el-icon>
            <span>WIKI</span>
          </el-menu-item>
        </el-sub-menu>

        <el-menu-item v-if="currentUser && hasModule('module:monitoring')" index="/monitoring">
          <el-icon><Monitor /></el-icon>
          <span>系统监控</span>
        </el-menu-item>

        <el-menu-item v-if="currentUser && hasModule('module:settings')" index="/settings">
          <el-icon><Setting /></el-icon>
          <span>系统设置</span>
        </el-menu-item>
        </el-menu>
      </el-aside>
      
      <!-- 主内容区域 -->
      <el-container>
        <el-header class="header">
          <div class="header-left">
            <!-- 移动端汉堡菜单按钮 -->
            <el-button v-if="isMobile" class="menu-btn" @click="toggleMenu">
              <el-icon size="24"><Fold /></el-icon>
            </el-button>
            <el-breadcrumb separator="/">
              <el-breadcrumb-item :to="{ path: '/dashboard' }">首页</el-breadcrumb-item>
              <el-breadcrumb-item>{{ currentRouteName }}</el-breadcrumb-item>
            </el-breadcrumb>
          </div>
          
          <div class="header-right">
            <!-- 通知图标 -->
            <el-dropdown @command="handleNotificationCommand" class="notification-dropdown">
              <div class="notification-icon">
                <el-badge :value="unreadCount" :max="99" :hidden="unreadCount === 0" class="notification-badge">
                  <el-icon size="20"><Bell /></el-icon>
                </el-badge>
              </div>
              <template #dropdown>
                <el-dropdown-menu class="notification-menu">
                  <div class="notification-header">
                    <span>通知</span>
                    <el-button v-if="unreadCount > 0" type="text" size="small" @click="markAllAsRead">全部标记为已读</el-button>
                  </div>
                  <div class="notification-list" v-if="notifications.length > 0">
                    <div v-for="notification in notifications.slice(0, 5)" :key="notification.id" 
                         class="notification-item" :class="{ 'unread': !notification.is_read }"
                         @click="viewNotification(notification)">
                      <div class="notification-title">{{ notification.title }}</div>
                      <div class="notification-content">{{ notification.content }}</div>
                      <div class="notification-time">{{ formatNotificationTime(notification.created_at) }}</div>
                    </div>
                  </div>
                  <div v-else class="notification-empty">
                    暂无通知
                  </div>
                  <el-dropdown-item divided command="viewAll">
                    <el-icon><List /></el-icon>
                    查看所有通知
                  </el-dropdown-item>
                  <el-dropdown-item command="markAllRead" v-if="unreadCount > 0">
                    <el-icon><Check /></el-icon>
                    标记全部为已读
                  </el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
            
            <el-dropdown popper-class="user-dropdown-menu" :show-timeout="0" :hide-timeout="200">
              <span class="user-info">
                <div class="user-avatar-wrapper">
                  <el-avatar :size="36" :src="userAvatar" />
                  <span class="status-indicator" :class="userStatusStore.status"></span>
                </div>
                <span class="username">{{ currentUser?.username || '用户' }}</span>
                <el-icon><ArrowDown /></el-icon>
              </span>
              <template #dropdown>
                <div class="user-dropdown-content">
                  <!-- 用户信息头部 -->
                  <div class="user-dropdown-header">
                    <div class="user-dropdown-avatar">
                      <el-avatar :size="52" :src="userAvatar" />
                      <span class="status-indicator-large" :class="userStatusStore.status"></span>
                    </div>
                    <div class="user-dropdown-info">
                      <div class="user-dropdown-name">{{ currentUser?.username || '用户' }}</div>
                      <div class="user-dropdown-username">@{{ currentUser?.username || 'user' }}</div>
                      <div class="user-dropdown-status-text">
                        <span class="status-dot" :class="userStatusStore.status"></span>
                        {{ userStatusStore.statusText }}
                      </div>
                    </div>
                  </div>

                  <!-- 状态设置 -->
                  <div class="user-dropdown-section">
                    <div class="section-title">编辑状态</div>
                    <div class="status-options">
                      <div
                        v-for="status in userStatusStore.statusOptions"
                        :key="status.value"
                        class="status-option"
                        :class="{ active: userStatusStore.status === status.value }"
                        @click="userStatusStore.setStatus(status.value)"
                      >
                        <span class="status-dot" :class="status.value"></span>
                        <span>{{ status.label }}</span>
                      </div>
                    </div>
                  </div>

                  <!-- 菜单项 -->
                  <div class="user-dropdown-section">
                    <div class="dropdown-menu-item" @click="handleProfile">
                      <el-icon><User /></el-icon>
                      <span>编辑个人资料</span>
                    </div>
                  </div>

                  <!-- 退出登录 -->
                  <div class="user-dropdown-footer">
                    <div class="dropdown-menu-item logout" @click="handleLogout">
                      <el-icon><SwitchButton /></el-icon>
                      <span>退出</span>
                    </div>
                  </div>
                </div>
              </template>
            </el-dropdown>
          </div>
        </el-header>
        
        <el-main class="main-content">
          <router-view />
        </el-main>
      </el-container>
    </el-container>
  </div>
</template>

<script setup>
import { computed, ref, onMounted, watch, onUnmounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import { useUserStatusStore } from '@/stores/userStatus'
import { systemTimeService } from '@/services/systemTimeService'
import { House, Folder, Document, User, Clock, List, Calendar, DataAnalysis, ArrowDown, DocumentAdd, Checked, Box, Collection, CollectionTag, Goods, OfficeBuilding, TrendCharts, PieChart, Loading, Ticket, Link, Fold, Grid, EditPen, Bell, Setting, SwitchButton, FullScreen, Sunrise, Moon, Star, ChatLineRound, Histogram, Cellphone, Position, Connection, Filter, Sort, Warning, QuestionFilled, Back, Refresh, Plus, Check, MapLocation, Monitor, Reading, Lock } from '@element-plus/icons-vue'
import { apiService } from '@/services/api'
import { ElMessage } from 'element-plus'
import MobileMenu from '@/components/mobile/MobileMenu.vue'
import MobileTabBar from '@/components/mobile/MobileTabBar.vue'
import { useResponsive } from '@/composables/useResponsive'
import { parseUTCDate } from '@/utils/dateUtils'

const { isMobile, isMobileRef, isMenuOpen, isMenuOpenRef, toggleMenu, closeMenu } = useResponsive()

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()
const userStatusStore = useUserStatusStore()

// 初始化状态
const isInitializing = ref(true)
const isRouteReady = ref(false)
const handleUserActivity = () => userStatusStore.onUserActivity()

// 监听用户状态变化，确保完全加载后再显示页面
onMounted(async () => {
  try {
    await Promise.race([
      systemTimeService.syncServerTime(),
      new Promise(resolve => setTimeout(resolve, 5000))
    ])
  } catch (error) {
    console.error('Time sync error:', error)
  }

  if (userStore.token) {
    if (userStore.currentUser) {
      isInitializing.value = false
    } else {
      try {
        await Promise.race([
          userStore.fetchCurrentUser(),
          new Promise(resolve => setTimeout(resolve, 5000))
        ])
      } catch (error) {
        console.error('Fetch user error:', error)
      }
    }
    // 从后端获取用户状态
    try {
      await userStatusStore.fetchStatusFromBackend()
    } catch (error) {
      console.error('Fetch status error:', error)
    }
    
    // 添加用户活动监听
    window.addEventListener('mousemove', handleUserActivity, { passive: true })
    window.addEventListener('keydown', handleUserActivity, { passive: true })
    window.addEventListener('click', handleUserActivity, { passive: true })
  }
  isInitializing.value = false

  await router.isReady()
  isRouteReady.value = true

  // 确保通知加载（补充 watch immediate 的时序问题）
  if (userStore.token) {
    loadNotifications()
  }
})

// 组件卸载时清理
onUnmounted(() => {
  userStatusStore.stopHeartbeat()
  window.removeEventListener('mousemove', userStatusStore.onUserActivity)
  window.removeEventListener('keydown', userStatusStore.onUserActivity)
  window.removeEventListener('click', userStatusStore.onUserActivity)
})

const currentRouteName = computed(() => {
  const routeMap = {
    '/dashboard': '仪表板',
    '/bugs/list': 'Bug 列表',
    '/bugs/new': '新建 Bug',
    '/bugs/:id': 'Bug 详情',
    '/bugs/:id/edit': '编辑 Bug',
    '/bugs/statistics': 'Bug 统计',
    '/projects/list': '项目列表',
    '/projects/statistics': '项目统计',
    '/projects/custom-report': '自定义报表',
    '/projects/rd-management': '项目研发管理',
    '/projects/:id': '项目详情',
    '/projects/:id/edit': '编辑项目',
    '/attendance/records': '考勤记录',
    '/attendance/records/:id': '考勤详情',
    '/attendance/leave-application': '请假申请',
    '/attendance/overtime-application': '加班申请',
    '/attendance/leave-approval': '请假审批',
    '/attendance/overtime-approval': '加班审批',
    '/attendance/shifts': '排班管理',
    '/attendance/reports': '统计报表',
    '/users/list': '用户列表',
    '/users/:id': '用户详情',
    '/profile': '个人配置',
    '/materials/categories': '物料分类管理',
    '/materials/list': '物料管理',
    '/materials/warehouses': '仓库管理',
    '/materials/inventory': '库存管理',
    '/materials/locations': '库位管理',
    '/materials/serial-numbers': '序列号管理',
    '/materials/relationships': '物料关系',
    '/materials/reports': '物料报表',
    '/contracts/list': '合同列表',
    '/contracts/statistics': '合同统计',
    '/contracts/:id': '合同详情',
    '/test-management/suites': '测试集管理',
    '/test-management/cases/:suiteId': '测试用例',
    '/test-management/executions/:projectId': '测试执行',
    '/reports/bug-statistics': 'Bug 统计',
    '/activities': '活动记录',
    '/work-logs': '工作日志',
    '/settings': '系统设置',
    '/knowledge': '知识库',
    '/wiki': 'WIKI 知识文档',
    '/monitoring': '系统监控'
  }
  
  // 尝试精确匹配
  if (routeMap[route.path]) {
    return routeMap[route.path]
  }

  // WIKI 页面路由：/wiki/:title
  if (route.path.startsWith('/wiki/')) {
    return 'WIKI 知识文档'
  }
  
  // 尝试参数化匹配（完整匹配，避免 /projects/:id 误匹配 /projects/rd-management）
  for (const [pattern, name] of Object.entries(routeMap)) {
    if (!pattern.includes(':')) continue
    const regex = new RegExp(`^${pattern.replace(/:[^/]+/g, '[^/]+')}$`)
    if (regex.test(route.path)) {
      return name
    }
  }
  
  return '页面'
})

const currentUser = computed(() => userStore.currentUser)
const isAdmin = computed(() => {
  return currentUser.value?.role === 'admin' || currentUser.value?.role === 'manager'
})

// 「模块权限管理」菜单可见性：
//   - 系统管理员 / 职位管理员 / 经理：可见
//   - 普通用户：必须有 module_perm:view 权限
const canManageModulePerms = computed(() => {
  const u = currentUser.value
  if (!u) return false
  if (u.is_super_admin || u.is_admin || u.role === 'admin' || u.role === 'manager') return true
  return userStore.hasPermission('module_perm:view')
})

// 「权限模板」菜单可见性：
//   - 系统管理员 / 职位管理员 / 经理：可见
//   - 普通用户：必须有 template:view 权限
const canManageTemplates = computed(() => {
  const u = currentUser.value
  if (!u) return false
  if (u.is_super_admin || u.is_admin || u.role === 'admin' || u.role === 'manager') return true
  return userStore.hasPermission('template:view')
})

/**
 * 判断当前用户是否可访问指定大功能模块
 * - 系统管理员 / 职位是 admin|manager：拥有所有模块
 * - 其他用户：依据 currentUser.accessible_modules
 */
const hasModule = (moduleCode) => {
  const u = currentUser.value
  if (!u) return false
  // 超级管理员、admin/manager 角色默认拥有所有模块
  if (u.is_super_admin || u.is_admin || u.role === 'admin' || u.role === 'manager') return true
  const list = u.accessible_modules
  if (Array.isArray(list)) {
    return list.includes(moduleCode)
  }
  return false
}

const hasAttendanceManagePermission = computed(() => {
  return currentUser.value?.role === 'admin' || currentUser.value?.role === 'manager' || currentUser.value?.role === 'project_manager' || currentUser.value?.role === 'hr' || currentUser.value?.role === 'department_manager'
})

// 员工考勤记录可见权限：超级管理员 / 总经理 / 人事经理 / 人事专员
const canViewEmployeeAttendance = computed(() => {
  const u = currentUser.value
  if (!u) return false
  if (u.is_super_admin || u.role === 'admin') return true
  const role = u.role || ''
  const position = u.position || ''
  if (role === 'division_leader' || role === 'general_manager' || position.includes('总经理')) return true
  if (role === 'hr' || position.includes('人事')) return true
  return false
})

const hasMaterialManagePermission = computed(() => {
  return currentUser.value?.role === 'admin' || currentUser.value?.role === 'manager' || currentUser.value?.role === 'project_manager'
})

const hasContractManagePermission = computed(() => {
  return currentUser.value?.role === 'admin' || currentUser.value?.role === 'manager' || currentUser.value?.role === 'project_manager'
})
const userAvatar = computed(() => {
  if (currentUser.value?.avatar) {
    // 如果头像URL已经是完整URL，直接返回
    if (currentUser.value.avatar.startsWith('http')) {
      return currentUser.value.avatar
    }
    // 拼接完整的API基础URL
    const baseURL = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/api\/?$/, '')
    return `${baseURL}${currentUser.value.avatar}`
  }
  return '/avatar-placeholder.png'
})

const handleProfile = () => {
  // 导航到个人配置页面
  router.push('/profile')
}

const handleLogout = async () => {
  // 处理退出登录
  await userStore.logout()
  // 跳转到登录页面
  router.push('/login')
}

// ==================== 通知功能 ====================
const unreadCount = ref(0)
const notifications = ref([])
const loadingNotifications = ref(false)

// 加载通知数据
const loadNotifications = async () => {
  if (!userStore.token) return
  
  try {
    loadingNotifications.value = true
    // 加载未读数量
    const countResponse = await apiService.notifications.getUnreadCount()
    unreadCount.value = countResponse?.unread_count || 0
    
    // 加载最近通知
    const notificationsResponse = await apiService.notifications.getList({
      per_page: 10,
      is_read: 'false'
    })
    notifications.value = notificationsResponse?.notifications || []
  } catch (error) {
    console.error('加载通知失败:', error)
  } finally {
    loadingNotifications.value = false
  }
}

// 标记所有通知为已读
const markAllAsRead = async () => {
  try {
    await apiService.notifications.markAllAsRead()
    unreadCount.value = 0
    // 更新本地通知状态
    notifications.value = notifications.value.map(notification => ({
      ...notification,
      is_read: true
    }))
    ElMessage.success('所有通知已标记为已读')
  } catch (error) {
    console.error('标记全部为已读失败:', error)
    ElMessage.error('操作失败')
  }
}

// 处理通知命令
const handleNotificationCommand = (command) => {
  switch (command) {
    case 'viewAll':
      router.push('/notifications')
      break
    case 'markAllRead':
      markAllAsRead()
      break
  }
}

// 查看通知详情
const viewNotification = async (notification) => {
  try {
    // 如果未读，标记为已读
    if (!notification.is_read) {
      await apiService.notifications.markAsRead(notification.id)
      notification.is_read = true
      unreadCount.value = Math.max(0, unreadCount.value - 1)
    }
    
    // 优先使用 link 字段跳转（支持评审通知等）
    if (notification.link) {
      router.push(notification.link)
    }
    // 如果有关联的 Bug，跳转到 Bug 详情页
    else if (notification.related_bug_id) {
      router.push(`/bugs/${notification.related_bug_id}`)
    }
  } catch (error) {
    console.error('处理通知失败:', error)
  }
}

// 格式化通知时间
const formatNotificationTime = (timeString) => {
  if (!timeString) return ''

  const now = systemTimeService.getServerTime()
  const notificationTime = parseUTCDate(timeString)
  const diffMinutes = Math.floor((now - notificationTime) / (1000 * 60))

  if (diffMinutes < 1) return '刚刚'
  if (diffMinutes < 60) return `${diffMinutes}分钟前`

  const diffHours = Math.floor(diffMinutes / 60)
  if (diffHours < 24) return `${diffHours}小时前`

  const diffDays = Math.floor(diffHours / 24)
  if (diffDays < 7) return `${diffDays}天前`

  return notificationTime.toLocaleDateString('zh-CN', { month: 'short', day: 'numeric' })
}

// 定时刷新通知（60秒；窗口重新获得焦点/切回标签页时立即刷新，保证分配等通知及时可见）
const NOTIFICATION_POLL_INTERVAL = 60 * 1000
let notificationInterval = null

const refreshNotificationsIfActive = () => {
  if (!userStore.token) return
  if (document.visibilityState && document.visibilityState !== 'visible') return
  loadNotifications()
}

// 监听用户登录状态变化，加载通知
watch(() => userStore.token, (newToken) => {
  if (newToken) {
    loadNotifications()
    // 启动定时刷新
    if (notificationInterval) clearInterval(notificationInterval)
    notificationInterval = setInterval(loadNotifications, NOTIFICATION_POLL_INTERVAL)
  } else {
    // 清除定时器
    if (notificationInterval) {
      clearInterval(notificationInterval)
      notificationInterval = null
    }
    // 清空通知数据
    unreadCount.value = 0
    notifications.value = []
  }
}, { immediate: true })

document.addEventListener('visibilitychange', refreshNotificationsIfActive)
window.addEventListener('focus', refreshNotificationsIfActive)

// 组件卸载时清除定时器
onUnmounted(() => {
  if (notificationInterval) {
    clearInterval(notificationInterval)
    notificationInterval = null
  }
  document.removeEventListener('visibilitychange', refreshNotificationsIfActive)
  window.removeEventListener('focus', refreshNotificationsIfActive)
  window.removeEventListener('mousemove', handleUserActivity)
  window.removeEventListener('keydown', handleUserActivity)
  window.removeEventListener('click', handleUserActivity)
  userStatusStore.stopHeartbeat()
})
</script>

<style scoped>
.loading-container {
  position: fixed;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  background: linear-gradient(135deg, #f8fafc 0%, #f1f5f9 100%);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 9999;
}

.loading-spinner {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 20px;
}

.loading-spinner span {
  color: #0ea5e9;
  font-size: 16px;
  font-weight: 500;
  letter-spacing: 0.5px;
}

.loading-icon {
  font-size: 56px;
  color: #0ea5e9;
  animation: spin 1s linear infinite, pulse 2s ease-in-out infinite;
  filter: drop-shadow(0 0 15px rgba(56, 189, 248, 0.5));
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

@keyframes pulse {
  0%, 100% { opacity: 1; transform: rotate(0deg) scale(1); }
  50% { opacity: 0.85; transform: rotate(0deg) scale(1.05); }
}

/* 通知菜单样式 */
.notification-menu {
  max-width: 360px;
  min-width: 320px;
  border-radius: 16px;
  overflow: hidden;
}

.notification-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 16px 18px;
  border-bottom: 1px solid #f1f5f9;
  font-weight: 600;
  color: #1e293b;
  background: linear-gradient(to bottom, #fafafa, #f8fafc);
}

.notification-header span {
  font-size: 15px;
}

.notification-list {
  max-height: 320px;
  overflow-y: auto;
}

.notification-item {
  padding: 14px 18px;
  cursor: pointer;
  transition: all 0.3s;
  border-bottom: 1px solid #f8fafc;
}

.notification-item:hover {
  background: rgba(56, 189, 248, 0.04);
}

.notification-item.unread {
  background: rgba(56, 189, 248, 0.06);
  border-left: 3px solid #38bdf8;
}

.notification-item.unread:hover {
  background: rgba(56, 189, 248, 0.1);
}

.notification-title {
  font-weight: 600;
  font-size: 14px;
  color: #1e293b;
  margin-bottom: 4px;
}

.notification-content {
  font-size: 13px;
  color: #64748b;
  line-height: 1.4;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.notification-time {
  font-size: 12px;
  color: #94a3b8;
  margin-top: 6px;
}

.notification-empty {
  padding: 32px 16px;
  text-align: center;
  color: #94a3b8;
  font-size: 14px;
}

.notification-empty .el-icon {
  font-size: 32px;
  margin-bottom: 8px;
  color: #d1d5db;
}

.app-container {
  height: 100vh;
}

/* 侧边栏 - 淡蓝主题 */
.sidebar {
  background: linear-gradient(180deg, #bae6fd 0%, #7dd3fc 100%) !important;
  color: #0c4a6e;
  position: relative;
  overflow: hidden;
  /* 隔离侧边栏重绘，避免菜单展开/收起时带动整页闪一下 */
  contain: paint;
}

.sidebar::before {
  content: '';
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: 
    radial-gradient(ellipse at top, rgba(56, 189, 248, 0.5) 0%, transparent 50%),
    radial-gradient(ellipse at bottom right, rgba(14, 165, 233, 0.3) 0%, transparent 40%);
  pointer-events: none;
}

.sidebar::after {
  content: '';
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background: url("data:image/svg+xml,%3Csvg width='100' height='100' viewBox='0 0 100 100' xmlns='http://www.w3.org/2000/svg'%3E%3Cpath d='M11 18c3.866 0 7-3.134 7-7s-3.134-7-7-7-7 3.134-7 7 3.134 7 7 7zm48 25c3.866 0 7-3.134 7-7s-3.134-7-7-7-7 3.134-7 7 3.134 7 7 7zm-43-7c1.657 0 3-1.343 3-3s-1.343-3-3-3-3 1.343-3 3 1.343 3 3 3zm63 31c1.657 0 3-1.343 3-3s-1.343-3-3-3-3 1.343-3 3 1.343 3 3 3zM34 90c1.657 0 3-1.343 3-3s-1.343-3-3-3-3 1.343-3 3 1.343 3 3 3zm56-76c1.657 0 3-1.343 3-3s-1.343-3-3-3-3 1.343-3 3 1.343 3 3 3zM12 86c2.21 0 4-1.79 4-4s-1.79-4-4-4-4 1.79-4 4 1.79 4 4 4zm28-65c2.21 0 4-1.79 4-4s-1.79-4-4-4-4 1.79-4 4 1.79 4 4 4zm23-11c2.76 0 5-2.24 5-5s-2.24-5-5-5-5 2.24-5 5 2.24 5 5 5zm-6 60c2.21 0 4-1.79 4-4s-1.79-4-4-4-4 1.79-4 4 1.79 4 4 4zm29 22c2.76 0 5-2.24 5-5s-2.24-5-5-5-5 2.24-5 5 2.24 5 5 5zM32 63c2.76 0 5-2.24 5-5s-2.24-5-5-5-5 2.24-5 5 2.24 5 5 5zm57-13c2.76 0 5-2.24 5-5s-2.24-5-5-5-5 2.24-5 5 2.24 5 5 5zm-9-21c1.105 0 2-.895 2-2s-.895-2-2-2-2 .895-2 2 .895 2 2 2zM60 91c1.105 0 2-.895 2-2s-.895-2-2-2-2 .895-2 2 .895 2 2 2zM35 41c1.105 0 2-.895 2-2s-.895-2-2-2-2 .895-2 2 .895 2 2 2zM12 60c1.105 0 2-.895 2-2s-.895-2-2-2-2 .895-2 2 .895 2 2 2z' fill='%2338bdf8' fill-opacity='0.03' fill-rule='evenodd'/%3E%3C/svg%3E");
  opacity: 0.6;
  pointer-events: none;
}

.logo {
  height: 70px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 12px;
  font-size: 20px;
  font-weight: 700;
  color: #0c4a6e;
  border-bottom: 1px solid rgba(14, 165, 233, 0.25);
  background: linear-gradient(135deg, rgba(56, 189, 248, 0.5) 0%, rgba(14, 165, 233, 0.4) 100%);
  position: relative;
  z-index: 1;
}

.logo-icon {
  width: 40px;
  height: 40px;
  background: linear-gradient(135deg, #7dd3fc 0%, #38bdf8 100%);
  border-radius: 12px;
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 4px 15px -3px rgba(56, 189, 248, 0.5);
}

.logo-icon .el-icon {
  font-size: 22px;
  color: white;
}

.sidebar-menu {
  --el-menu-text-color: #0c4a6e;
  --el-menu-hover-text-color: #075985;
  --el-menu-active-color: #ffffff;
  --el-menu-bg-color: transparent;
  --el-menu-border-color: transparent;
  border: none;
  background: transparent !important;
  position: relative;
  z-index: 1;
  max-height: calc(100vh - 70px);
  overflow-y: auto;
  overflow-x: hidden;
  /* 固定滚动条占位，避免展开子菜单时滚动条出现/消失造成宽度抖动 */
  scrollbar-gutter: stable;
}

.sidebar-menu::-webkit-scrollbar {
  width: 4px;
}

.sidebar-menu::-webkit-scrollbar-track {
  background: transparent;
}

.sidebar-menu::-webkit-scrollbar-thumb {
  background: rgba(56, 189, 248, 0.3);
  border-radius: 2px;
}

.sidebar-menu::-webkit-scrollbar-thumb:hover {
  background: rgba(56, 189, 248, 0.5);
}

.sidebar-menu .el-menu-item,
.sidebar-menu .el-sub-menu__title {
  /* 仅过渡颜色/背景，避免 all 在子菜单折叠时触发多余的重排重绘 */
  transition: background-color 0.2s ease, color 0.2s ease, box-shadow 0.2s ease;
  border-radius: 10px;
  margin: 6px 12px;
  padding-left: 16px !important;
  padding-right: 16px !important;
  height: 46px;
  line-height: 46px;
  color: #0c4a6e !important;
  font-weight: 500;
}

.sidebar-menu .el-menu-item:hover,
.sidebar-menu .el-sub-menu__title:hover {
  background: rgba(14, 165, 233, 0.25) !important;
  color: #0c4a6e !important;
}

.sidebar-menu .el-menu-item.is-active {
  background: linear-gradient(135deg, rgba(14, 165, 233, 0.7) 0%, rgba(2, 132, 199, 0.6) 100%) !important;
  color: #ffffff !important;
  box-shadow: 0 4px 15px -3px rgba(14, 165, 233, 0.5);
}

.sidebar-menu .el-menu-item.is-active::before {
  content: '';
  position: absolute;
  left: 0;
  top: 50%;
  transform: translateY(-50%);
  width: 3px;
  height: 50%;
  background: linear-gradient(180deg, #7dd3fc 0%, #38bdf8 100%);
  border-radius: 0 3px 3px 0;
  box-shadow: 0 0 15px rgba(56, 189, 248, 0.6);
}

/* 子菜单样式 */
.sidebar-menu .el-sub-menu .el-menu-item {
  background: rgba(14, 165, 233, 0.15) !important;
  margin: 3px 12px;
  padding-left: 36px !important;
  border-radius: 8px;
  height: 40px;
  line-height: 40px;
  color: #0c4a6e !important;
}

.sidebar-menu .el-sub-menu .el-menu-item:hover {
  background: rgba(14, 165, 233, 0.3) !important;
}

.sidebar-menu .el-sub-menu .el-menu-item.is-active {
  background: linear-gradient(90deg, rgba(14, 165, 233, 0.6) 0%, rgba(56, 189, 248, 0.3) 100%) !important;
  color: #ffffff !important;
}

.sidebar-menu .el-sub-menu .el-menu-item.is-active::before {
  display: none;
}

/* 菜单图标样式 */
.sidebar-menu .el-icon {
  font-size: 18px;
  width: 20px;
  margin-right: 10px;
  transition: color 0.3s;
  color: #0369a1 !important;
}

.sidebar-menu .el-menu-item:hover .el-icon,
.sidebar-menu .el-sub-menu__title:hover .el-icon {
  color: #0c4a6e !important;
}

.header {
  background: rgba(255, 255, 255, 0.9);
  backdrop-filter: blur(20px);
  -webkit-backdrop-filter: blur(20px);
  border-bottom: 1px solid rgba(226, 232, 240, 0.6);
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 24px;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.05);
  transition: all 0.3s;
  height: 64px;
}

.header:hover {
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.08);
}

.header-left {
  display: flex;
  align-items: center;
  gap: 16px;
}

.header-right {
  display: flex;
  align-items: center;
  gap: 8px;
}

.user-info {
  display: flex;
  align-items: center;
  cursor: pointer;
  padding: 6px 12px;
  border-radius: 12px;
  transition: all 0.3s;
  gap: 10px;
}

.user-info:hover {
  background: rgba(56, 189, 248, 0.08);
}

.username {
  font-size: 14px;
  font-weight: 500;
  color: #1e293b;
}

/* 用户头像包装器 */
.user-avatar-wrapper {
  position: relative;
  display: inline-block;
}

/* 状态指示器 - 小 */
.status-indicator {
  position: absolute;
  bottom: 2px;
  right: 2px;
  width: 12px;
  height: 12px;
  border-radius: 50%;
  border: 2px solid #fff;
  background-color: #22c55e;
  box-shadow: 0 0 8px rgba(34, 197, 94, 0.6);
}

.status-indicator.online {
  background: linear-gradient(135deg, #86efac, #22c55e);
  box-shadow: 0 0 10px rgba(34, 197, 94, 0.6);
}

.status-indicator.busy {
  background: linear-gradient(135deg, #fca5a5, #ef4444);
  box-shadow: 0 0 10px rgba(239, 68, 68, 0.6);
}

.status-indicator.away {
  background: linear-gradient(135deg, #fcd34d, #f59e0b);
  box-shadow: 0 0 10px rgba(245, 158, 11, 0.6);
}

.status-indicator.offline {
  background: linear-gradient(135deg, #d1d5db, #9ca3af);
  box-shadow: 0 0 10px rgba(156, 163, 175, 0.4);
}

/* 状态指示器 - 大 */
.status-indicator-large {
  position: absolute;
  bottom: 2px;
  right: 2px;
  width: 16px;
  height: 16px;
  border-radius: 50%;
  border: 2px solid #fff;
  background: linear-gradient(135deg, #86efac, #22c55e);
  box-shadow: 0 0 12px rgba(34, 197, 94, 0.6);
}

.status-indicator-large.online {
  background: linear-gradient(135deg, #86efac, #22c55e);
  box-shadow: 0 0 12px rgba(34, 197, 94, 0.6);
}

.status-indicator-large.busy {
  background: linear-gradient(135deg, #fca5a5, #ef4444);
  box-shadow: 0 0 12px rgba(239, 68, 68, 0.6);
}

.status-indicator-large.away {
  background: linear-gradient(135deg, #fcd34d, #f59e0b);
  box-shadow: 0 0 12px rgba(245, 158, 11, 0.6);
}

.status-indicator-large.offline {
  background: linear-gradient(135deg, #d1d5db, #9ca3af);
  box-shadow: 0 0 12px rgba(156, 163, 175, 0.4);
}

/* 状态点 */
.status-dot {
  display: inline-block;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  margin-right: 8px;
  background: linear-gradient(135deg, #86efac, #22c55e);
  box-shadow: 0 0 6px rgba(34, 197, 94, 0.5);
}

.status-dot.online {
  background: linear-gradient(135deg, #86efac, #22c55e);
  box-shadow: 0 0 8px rgba(34, 197, 94, 0.6);
}

.status-dot.busy {
  background: linear-gradient(135deg, #fca5a5, #ef4444);
  box-shadow: 0 0 8px rgba(239, 68, 68, 0.6);
}

.status-dot.away {
  background: linear-gradient(135deg, #fcd34d, #f59e0b);
  box-shadow: 0 0 8px rgba(245, 158, 11, 0.6);
}

.status-dot.offline {
  background: linear-gradient(135deg, #d1d5db, #9ca3af);
  box-shadow: 0 0 8px rgba(156, 163, 175, 0.4);
}

/* 用户下拉菜单样式 */
:deep(.user-dropdown-menu) {
  padding: 0 !important;
  border-radius: 16px !important;
  box-shadow: 0 25px 50px -12px rgba(0, 0, 0, 0.25) !important;
  border: 1px solid rgba(226, 232, 240, 0.8);
  overflow: hidden;
}

:deep(.user-dropdown-menu .el-dropdown-menu__item) {
  padding: 0 !important;
}

.user-dropdown-content {
  min-width: 300px;
  background: #fff;
  border-radius: 16px;
  overflow: hidden;
}

/* 下拉菜单头部 */
.user-dropdown-header {
  display: flex;
  align-items: center;
  padding: 24px;
  background: linear-gradient(135deg, #7dd3fc 0%, #38bdf8 100%);
  color: #fff;
  position: relative;
  overflow: hidden;
}

.user-dropdown-header::before {
  content: '';
  position: absolute;
  top: -50%;
  left: -50%;
  width: 200%;
  height: 200%;
  background: radial-gradient(ellipse at center, rgba(255, 255, 255, 0.1) 0%, transparent 50%);
  pointer-events: none;
}

.user-dropdown-avatar {
  position: relative;
  margin-right: 16px;
}

.user-dropdown-avatar .el-avatar {
  border: 3px solid rgba(255, 255, 255, 0.3);
  box-shadow: 0 4px 15px rgba(0, 0, 0, 0.2);
}

.user-dropdown-info {
  flex: 1;
  min-width: 0;
}

.user-dropdown-name {
  font-size: 17px;
  font-weight: 600;
  color: #fff;
  margin-bottom: 2px;
  text-shadow: 0 1px 2px rgba(0, 0, 0, 0.1);
}

.user-dropdown-username {
  font-size: 13px;
  color: rgba(255, 255, 255, 0.8);
  margin-bottom: 6px;
}

.user-dropdown-status-text {
  display: flex;
  align-items: center;
  font-size: 12px;
  color: rgba(255, 255, 255, 0.9);
}

/* 下拉菜单分区 */
.user-dropdown-section {
  padding: 10px 0;
  border-bottom: 1px solid #f1f5f9;
  transition: background 0.2s;
}

.user-dropdown-section:last-of-type {
  border-bottom: none;
}

.section-title {
  padding: 10px 20px;
  font-size: 11px;
  color: #94a3b8;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.5px;
}

/* 状态选项 */
.status-options {
  padding: 6px 12px;
}

.status-option {
  display: flex;
  align-items: center;
  padding: 10px 16px;
  margin: 3px 6px;
  border-radius: 10px;
  cursor: pointer;
  transition: all 0.3s;
  font-size: 14px;
  color: #475569;
}

.status-option:hover {
  background: rgba(56, 189, 248, 0.08);
  transform: translateX(4px);
}

.status-option.active {
  background: linear-gradient(90deg, rgba(56, 189, 248, 0.12) 0%, rgba(14, 165, 233, 0.12) 100%);
  color: #0ea5e9;
  font-weight: 500;
}

/* 下拉菜单项 */
.dropdown-menu-item {
  display: flex;
  align-items: center;
  padding: 12px 20px;
  cursor: pointer;
  transition: all 0.3s;
  font-size: 14px;
  color: #475569;
  margin: 2px 0;
}

.dropdown-menu-item:hover {
  background: linear-gradient(90deg, rgba(56, 189, 248, 0.08) 0%, rgba(14, 165, 233, 0.08) 100%);
  color: #0ea5e9;
  transform: translateX(4px);
}

.dropdown-menu-item .el-icon {
  margin-right: 12px;
  font-size: 18px;
  transition: transform 0.3s;
}

.dropdown-menu-item:hover .el-icon {
  transform: scale(1.1);
}

.dropdown-menu-item.logout {
  color: #ef4444;
}

.dropdown-menu-item.logout:hover {
  background: rgba(239, 68, 68, 0.08);
  color: #dc2626;
}

/* 下拉菜单底部 */
.user-dropdown-footer {
  padding: 10px 0;
}

.main-content {
  background: linear-gradient(135deg, #f8fafc 0%, #f1f5f9 100%);
  padding: 24px;
  transition: background-color 0.3s;
}

/* 通知图标动画 */
.notification-icon {
  cursor: pointer;
  padding: 10px;
  border-radius: 10px;
  transition: all 0.3s;
  position: relative;
}

.notification-icon:hover {
  background: rgba(56, 189, 248, 0.1);
  transform: scale(1.05);
}

.notification-icon:active {
  transform: scale(0.95);
}

/* 用户信息区域 */
.user-info {
  display: flex;
  align-items: center;
  cursor: pointer;
  padding: 8px 14px;
  border-radius: 12px;
  transition: all 0.3s;
}

.user-info:hover {
  background: rgba(56, 189, 248, 0.08);
}

/* 状态指示器 - 小 */
.status-indicator {
  position: absolute;
  bottom: 0;
  right: 0;
  width: 12px;
  height: 12px;
  border-radius: 50%;
  border: 2px solid #fff;
  background-color: #22c55e;
  box-shadow: 0 0 8px rgba(34, 197, 94, 0.5);
  animation: statusPulse 2s ease-in-out infinite;
}

@keyframes statusPulse {
  0%, 100% { box-shadow: 0 0 6px rgba(34, 197, 94, 0.5); }
  50% { box-shadow: 0 0 14px rgba(34, 197, 94, 0.8); }
}

@media screen and (max-width: 768px) {
  .app-container.mobile-layout {
    flex-direction: column;
  }

  .header {
    padding: 0 16px;
    height: 56px !important;
    line-height: 56px;
    position: sticky;
    top: 0;
    z-index: 100;
    background: rgba(255, 255, 255, 0.95);
    backdrop-filter: blur(20px);
    box-shadow: 0 1px 4px rgba(0, 0, 0, 0.08);
  }

  .header-left {
    flex: 1;
    min-width: 0;
  }

  .menu-btn {
    border: none;
    background: transparent;
    padding: 8px;
    margin-right: 8px;
    touch-action: manipulation;
    -webkit-tap-highlight-color: transparent;
  }

  .menu-btn:hover,
  .menu-btn:active {
    background-color: rgba(56, 189, 248, 0.1);
    border-radius: 8px;
  }

  .header-right {
    display: flex;
    align-items: center;
    gap: 4px;
  }

  .username {
    display: none;
  }

  .notification-dropdown {
    margin-left: 4px;
  }

  .notification-icon {
    padding: 8px;
    touch-action: manipulation;
    -webkit-tap-highlight-color: transparent;
  }

  .main-content {
    padding: 16px;
    padding-bottom: calc(80px + env(safe-area-inset-bottom, 0px));
    overflow-x: hidden;
    -webkit-overflow-scrolling: touch;
    min-height: calc(100vh - 56px);
  }

  .user-info {
    padding: 4px;
    touch-action: manipulation;
    -webkit-tap-highlight-color: transparent;
  }

  .user-info .el-avatar {
    width: 32px !important;
    height: 32px !important;
    min-width: 32px !important;
    line-height: 32px !important;
  }

  .sidebar {
    display: none !important;
  }

  .el-aside {
    display: none !important;
  }

  .el-badge__content {
    right: 0 !important;
    top: -2px !important;
    font-size: 10px !important;
    height: 16px !important;
    line-height: 16px !important;
    padding: 0 4px !important;
  }

  /* 面包屑移动端优化 */
  .header-left .el-breadcrumb {
    font-size: 13px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    max-width: 200px;
  }

  /* 下拉菜单移动端优化 */
  :deep(.el-dropdown-menu) {
    max-width: 280px;
  }

  :deep(.user-dropdown-content) {
    min-width: 260px;
  }
}

@media screen and (max-width: 480px) {
  .header {
    padding: 0 12px;
    height: 52px !important;
    line-height: 52px;
  }

  .header-left .el-breadcrumb {
    display: none;
  }

  .main-content {
    padding: 12px;
    padding-bottom: calc(72px + env(safe-area-inset-bottom, 0px));
  }

  .menu-btn .el-icon {
    font-size: 22px !important;
  }

  .header-right {
    gap: 2px;
  }

  .notification-icon {
    padding: 6px;
  }
}
</style>
