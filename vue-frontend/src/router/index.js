import { createRouter, createWebHashHistory } from 'vue-router'
import { useUserStore } from '@/stores/user'

// 路由组件
const Dashboard = () => import('@/views/Dashboard.vue')
const BugList = () => import('@/views/BugList.vue')
const BugDetail = () => import('@/views/BugDetail.vue')
const BugForm = () => import('@/views/BugForm.vue')
const ProjectList = () => import('@/views/ProjectList.vue')
const ProjectDetail = () => import('@/views/ProjectDetail.vue')
const ProjectForm = () => import('@/views/ProjectForm.vue')
const UserList = () => import('@/views/UserList.vue')
const UserDetail = () => import('@/views/UserDetail.vue')
const UserProfile = () => import('@/views/UserProfile.vue')
const Login = () => import('@/views/Login.vue')
const NotificationList = () => import('@/views/NotificationList.vue')
const AttendanceList = () => import('@/views/AttendanceList.vue')
const AttendanceDetail = () => import('@/views/AttendanceDetail.vue')
const ShiftManagement = () => import('@/views/ShiftManagement.vue')
const AttendanceReport = () => import('@/views/AttendanceReport.vue')
const EmployeeAttendance = () => import('@/views/EmployeeAttendance.vue')
const LeaveApplication = () => import('@/views/LeaveApplication.vue')
const LeaveApplicationForm = () => import('@/views/LeaveApplicationForm.vue')
const LeaveApproval = () => import('@/views/LeaveApproval.vue')
const OvertimeApproval = () => import('@/views/OvertimeApproval.vue')
const OvertimeApplication = () => import('@/views/OvertimeApplication.vue')
const OvertimeApplicationForm = () => import('@/views/OvertimeApplicationForm.vue')

// 物料管理组件
const MaterialCategoryList = () => import('@/views/MaterialCategoryList.vue')
const MaterialList = () => import('@/views/MaterialList.vue')
const WarehouseList = () => import('@/views/WarehouseList.vue')
const InventoryList = () => import('@/views/InventoryList.vue')
const LocationList = () => import('@/views/LocationList.vue')
const SerialNumberList = () => import('@/views/SerialNumberList.vue')
const MaterialRelationshipList = () => import('@/views/MaterialRelationshipList.vue')
const MaterialReport = () => import('@/views/MaterialReport.vue')

// ERP 物料管理扩展组件
const MaterialDashboard = () => import('@/views/MaterialDashboard.vue')
const SupplierList = () => import('@/views/SupplierList.vue')
const UnitList = () => import('@/views/UnitList.vue')
const PurchaseRequisitionList = () => import('@/views/PurchaseRequisitionList.vue')
const PurchaseOrderList = () => import('@/views/PurchaseOrderList.vue')
const SalesOrderList = () => import('@/views/SalesOrderList.vue')
const MaterialDocumentList = () => import('@/views/MaterialDocumentList.vue')
const InventoryCheckList = () => import('@/views/InventoryCheckList.vue')
const MaterialBatchList = () => import('@/views/MaterialBatchList.vue')
const StockReservationList = () => import('@/views/StockReservationList.vue')
const MaterialBomList = () => import('@/views/MaterialBomList.vue')
const ErpReport = () => import('@/views/ErpReport.vue')
const MaterialFlowHub = () => import('@/views/MaterialFlowHub.vue')

// 合同管理组件
const ContractList = () => import('@/views/ContractList.vue')
const ContractDetail = () => import('@/views/ContractDetail.vue')
const ContractStatistics = () => import('@/views/ContractStatistics.vue')

// 统计报表组件
const BugStatistics = () => import('@/views/BugStatistics.vue')
const ProjectStatistics = () => import('@/views/ProjectStatistics.vue')
const CustomReport = () => import('@/views/CustomReport.vue')
const SystemSettings = () => import('@/views/SystemSettings.vue')
const ProjectBugList = () => import('@/views/ProjectBugList.vue')

// 活动记录组件
const ActivityList = () => import('@/views/ActivityList.vue')

// 系统监控组件
const MonitoringList = () => import('@/views/MonitoringList.vue')

// 测试管理组件
const TestSuiteList = () => import('@/views/TestSuiteList.vue')
const TestSuiteDetail = () => import('@/views/TestSuiteDetail.vue')
const TestCaseList = () => import('@/views/TestCaseList.vue')
const TestCaseDetail = () => import('@/views/TestCaseDetail.vue')
const TestExecutionList = () => import('@/views/TestExecutionList.vue')
const TestReport = () => import('@/views/TestReport.vue')
const TestDashboard = () => import('@/views/TestDashboard.vue')

// 需求管理组件
const RequirementDocumentList = () => import('@/views/RequirementDocumentList.vue')
const RequirementDocumentDetail = () => import('@/views/RequirementDocumentDetail.vue')
const RequirementTraceMatrix = () => import('@/views/RequirementTraceMatrix.vue')
const RequirementDashboard = () => import('@/views/RequirementDashboard.vue')

// 独立需求详情路由（用于处理 /requirements/requirement_4 这类路径）
const RequirementDetail = () => import('@/views/RequirementDocumentDetail.vue')

// 工作统计详情组件
const WorkStatisticsDetail = () => import('@/views/WorkStatisticsDetail.vue')

// 工作日志组件
const WorkLogList = () => import('@/views/WorkLogList.vue')
const DepartmentLogs = () => import('@/views/DepartmentLogs.vue')
const WorkLogDetail = () => import('@/views/WorkLogDetail.vue')
const WorkLogEdit = () => import('@/views/WorkLogEdit.vue')

// 项目日志组件
const ProjectLogList = () => import('@/views/ProjectLogList.vue')

// 风险问题管理组件
const RiskList = () => import('@/views/RiskList.vue')

// 个人待办事项组件
const MyTodos = () => import('@/views/MyTodos.vue')

// 个人工作计划组件（布局与各功能视图）
const PersonalPlanLayout = () => import('@/views/PersonalPlan/PlanLayout.vue')
const PersonalPlanDashboard = () => import('@/views/PersonalPlan/DashboardView.vue')
const PersonalPlanPlans = () => import('@/views/PersonalPlan/PlansView.vue')
const PersonalPlanInbox = () => import('@/views/PersonalPlan/InboxView.vue')
const PersonalPlanQuadrant = () => import('@/views/PersonalPlan/QuadrantView.vue')
const PersonalPlanCalendar = () => import('@/views/PersonalPlan/CalendarView.vue')
const PersonalPlanGantt = () => import('@/views/PersonalPlan/GanttView.vue')
const PersonalPlanFocus = () => import('@/views/PersonalPlan/FocusView.vue')
const PersonalPlanHabits = () => import('@/views/PersonalPlan/HabitsView.vue')
const PersonalPlanStats = () => import('@/views/PersonalPlan/StatsView.vue')
const PersonalPlanReview = () => import('@/views/PersonalPlan/ReviewView.vue')
const PersonalPlanSettings = () => import('@/views/PersonalPlan/SettingsView.vue')

const MyDepartment = () => import('@/views/MyDepartment.vue')

const MyAttendance = () => import('@/views/MyAttendance.vue')

const routes = [
  {
    path: '/login',
    name: 'Login',
    component: Login,
    meta: { requiresAuth: false }
  },
  {
    path: '/',
    redirect: '/dashboard'
  },
  {
    path: '/dashboard',
    name: 'Dashboard',
    component: Dashboard,
    meta: { requiresAuth: true }
  },
  {
    path: '/work-statistics',
    name: 'WorkStatisticsDetail',
    component: WorkStatisticsDetail,
    meta: { requiresAuth: true }
  },
  {
    path: '/work-logs',
    name: 'WorkLogList',
    component: WorkLogList,
    meta: { requiresAuth: true }
  },
  {
    path: '/department-logs',
    name: 'DepartmentLogs',
    component: DepartmentLogs,
    meta: { requiresAuth: true }
  },
  {
    path: '/work-logs/new',
    name: 'WorkLogCreate',
    component: WorkLogEdit,
    meta: { requiresAuth: true }
  },
  {
    path: '/work-logs/:id/edit',
    name: 'WorkLogEdit',
    component: WorkLogEdit,
    meta: { requiresAuth: true }
  },
  {
    path: '/work-logs/:id',
    name: 'WorkLogDetail',
    component: WorkLogDetail,
    meta: { requiresAuth: true }
  },
  {
    path: '/my-todos',
    name: 'MyTodos',
    component: MyTodos,
    meta: { requiresAuth: true }
  },
  {
    path: '/personal-plan',
    component: PersonalPlanLayout,
    meta: { requiresAuth: true, standalone: true },
    children: [
      { path: '', redirect: '/personal-plan/dashboard' },
      { path: 'dashboard', name: 'PersonalPlanDashboard', component: PersonalPlanDashboard },
      { path: 'plans', name: 'PersonalPlanPlans', component: PersonalPlanPlans },
      { path: 'inbox', name: 'PersonalPlanInbox', component: PersonalPlanInbox },
      { path: 'quadrant', name: 'PersonalPlanQuadrant', component: PersonalPlanQuadrant },
      { path: 'calendar', name: 'PersonalPlanCalendar', component: PersonalPlanCalendar },
      { path: 'gantt', name: 'PersonalPlanGantt', component: PersonalPlanGantt },
      { path: 'focus', name: 'PersonalPlanFocus', component: PersonalPlanFocus },
      { path: 'habits', name: 'PersonalPlanHabits', component: PersonalPlanHabits },
      { path: 'stats', name: 'PersonalPlanStats', component: PersonalPlanStats },
      { path: 'review', name: 'PersonalPlanReview', component: PersonalPlanReview },
      { path: 'settings', name: 'PersonalPlanSettings', component: PersonalPlanSettings }
    ]
  },
  // 兼容旧版直接访问任务列表的链接
  { path: '/personal-plan/legacy', name: 'PersonalPlanLegacy', component: () => import('@/views/PersonalPlan.vue') },
  {
    path: '/my-department',
    name: 'MyDepartment',
    component: MyDepartment,
    meta: { requiresAuth: true }
  },
  {
    path: '/my-attendance',
    name: 'MyAttendance',
    component: MyAttendance,
    meta: { requiresAuth: true }
  },
  // Bug 管理模块 - 嵌套路由
  {
    path: '/bugs',
    name: 'BugManagement',
    redirect: '/bugs/list',
    meta: { requiresAuth: true },
    children: [
      {
        path: 'list',
        name: 'BugList',
        component: BugList,
        meta: { requiresAuth: true }
      },
      {
        path: 'new',
        name: 'BugCreate',
        component: BugForm,
        meta: { requiresAuth: true }
      },
      {
        path: 'statistics',
        name: 'BugStatistics',
        component: BugStatistics,
        meta: { requiresAuth: true }
      },
      {
        path: ':id',
        name: 'BugDetail',
        component: BugDetail,
        meta: { requiresAuth: true }
      },
      {
        path: ':id/edit',
        name: 'BugEdit',
        component: BugForm,
        meta: { requiresAuth: true }
      }
    ]
  },
  // 项目管理模块 - 嵌套路由
  {
    path: '/projects',
    name: 'ProjectManagement',
    redirect: '/projects/list',
    meta: { requiresAuth: true },
    children: [
      {
        path: 'list',
        name: 'ProjectList',
        component: ProjectList,
        meta: { requiresAuth: true }
      },
      {
        path: 'new',
        name: 'ProjectCreate',
        component: ProjectForm,
        meta: { requiresAuth: true }
      },
      {
        path: 'statistics',
        name: 'ProjectStatistics',
        component: ProjectStatistics,
        meta: { requiresAuth: true }
      },
      {
        path: ':projectId/bugs',
        name: 'ProjectBugList',
        component: ProjectBugList,
        meta: { requiresAuth: true }
      },
      {
        path: ':projectId/bugs/new',
        name: 'ProjectBugCreate',
        component: BugForm,
        meta: { requiresAuth: true }
      },
      {
        path: ':projectId/bugs/:id',
        name: 'ProjectBugDetail',
        component: BugDetail,
        meta: { requiresAuth: true }
      },
      {
        path: ':projectId/bugs/:id/edit',
        name: 'ProjectBugEdit',
        component: BugForm,
        meta: { requiresAuth: true }
      },
      {
        path: ':projectId/logs',
        name: 'ProjectLogList',
        component: ProjectLogList,
        meta: { requiresAuth: true }
      },
      {
        path: ':projectId/logs/new',
        name: 'ProjectLogCreate',
        component: WorkLogEdit,
        meta: { requiresAuth: true }
      },
      {
        path: ':projectId/logs/:logId/edit',
        name: 'ProjectLogEdit',
        component: WorkLogEdit,
        meta: { requiresAuth: true }
      },
      {
        path: ':projectId/logs/:logId',
        name: 'ProjectLogDetail',
        component: WorkLogDetail,
        meta: { requiresAuth: true }
      },
      {
        path: ':id',
        name: 'ProjectDetail',
        component: ProjectDetail,
        meta: { requiresAuth: true }
      },
      {
        path: ':id/edit',
        name: 'ProjectEdit',
        component: ProjectForm,
        meta: { requiresAuth: true }
      },
      {
        path: ':projectId/requirements',
        name: 'ProjectRequirementList',
        component: RequirementDocumentList,
        meta: { requiresAuth: true }
      },
      {
        path: ':projectId/requirements/dashboard',
        name: 'ProjectRequirementDashboard',
        component: RequirementDashboard,
        meta: { requiresAuth: true }
      },
      {
        path: ':projectId/requirements/:docId',
        name: 'ProjectRequirementDetail',
        component: RequirementDocumentDetail,
        meta: { requiresAuth: true }
      },
      {
        path: ':projectId/requirements/:docId/trace-matrix',
        name: 'ProjectRequirementTraceMatrix',
        component: RequirementTraceMatrix,
        meta: { requiresAuth: true }
      },
      {
        path: ':projectId/tests/suites',
        name: 'ProjectTestSuiteList',
        component: TestSuiteList,
        meta: { requiresAuth: true }
      },
      {
        path: ':projectId/tests/suites/:suiteId',
        name: 'ProjectTestSuiteDetail',
        component: TestSuiteDetail,
        meta: { requiresAuth: true }
      },
      {
        path: ':projectId/tests/suites/:suiteId/cases',
        name: 'ProjectTestCaseList',
        component: TestCaseList,
        meta: { requiresAuth: true }
      },
      {
        path: ':projectId/tests/suites/:suiteId/cases/new',
        name: 'ProjectTestCaseCreate',
        component: TestCaseDetail,
        meta: { requiresAuth: true }
      },
      {
        path: ':projectId/tests/suites/:suiteId/cases/:caseId',
        name: 'ProjectTestCaseDetail',
        component: TestCaseDetail,
        meta: { requiresAuth: true }
      },
      {
        path: ':projectId/tests/suites/:suiteId/cases/:caseId/edit',
        name: 'ProjectTestCaseEdit',
        component: TestCaseDetail,
        meta: { requiresAuth: true }
      },
      {
        path: ':projectId/tests/executions',
        name: 'ProjectTestExecutionList',
        component: TestExecutionList,
        meta: { requiresAuth: true }
      },
      {
        path: ':projectId/tests/executions/:executionId/report',
        name: 'ProjectTestReport',
        component: TestReport,
        meta: { requiresAuth: true }
      },
      {
        path: ':projectId/tests/dashboard',
        name: 'ProjectTestDashboard',
        component: TestDashboard,
        meta: { requiresAuth: true }
      },
      {
        path: ':projectId/risks',
        name: 'ProjectRiskList',
        component: RiskList,
        meta: { requiresAuth: true }
      },
      {
        path: 'custom-report',
        name: 'ProjectCustomReport',
        component: CustomReport,
        meta: { requiresAuth: true }
      },
      {
        path: 'rd-management',
        name: 'ProjectRDManagement',
        component: () => import('@/views/ProjectRDManagement.vue'),
        meta: { requiresAuth: true }
      }
    ]
  },
  // 考勤管理模块 - 嵌套路由
  {
    path: '/attendance',
    name: 'AttendanceManagement',
    redirect: '/attendance/records',
    meta: { requiresAuth: true },
    children: [
      {
        path: 'records',
        name: 'AttendanceList',
        component: AttendanceList,
        meta: { requiresAuth: true }
      },
      {
        path: 'records/:id',
        name: 'AttendanceDetail',
        component: AttendanceDetail,
        meta: { requiresAuth: true }
      },
      {
        path: 'shifts',
        name: 'ShiftManagement',
        component: ShiftManagement,
        meta: { requiresAuth: true }
      },
      {
        path: 'reports',
        name: 'AttendanceReport',
        component: AttendanceReport,
        meta: { requiresAuth: true }
      },
      {
        path: 'employee-records',
        name: 'EmployeeAttendance',
        component: EmployeeAttendance,
        meta: { requiresAuth: true }
      },
      {
        path: 'leave-application',
        name: 'LeaveApplication',
        component: LeaveApplication,
        meta: { requiresAuth: true }
      },
      {
        path: 'leave-application-form',
        name: 'LeaveApplicationForm',
        component: LeaveApplicationForm,
        meta: { requiresAuth: true }
      },
      {
        path: 'overtime-application',
        name: 'OvertimeApplication',
        component: OvertimeApplication,
        meta: { requiresAuth: true }
      },
      {
        path: 'overtime-application-form',
        name: 'OvertimeApplicationForm',
        component: OvertimeApplicationForm,
        meta: { requiresAuth: true }
      },
      {
        path: 'leave-approval',
        name: 'LeaveApproval',
        component: LeaveApproval,
        meta: { requiresAuth: true }
      },
      {
        path: 'overtime-approval',
        name: 'OvertimeApproval',
        component: OvertimeApproval,
        meta: { requiresAuth: true }
      }
    ]
  },
  // 用户管理模块 - 嵌套路由
  {
    path: '/users',
    name: 'UserManagement',
    redirect: '/users/list',
    meta: { requiresAuth: true },
    children: [
      {
        path: 'list',
        name: 'UserList',
        component: UserList,
        meta: { requiresAuth: true }
      },
      {
        path: ':id',
        name: 'UserDetail',
        component: UserDetail,
        meta: { requiresAuth: true }
      },
      {
        path: 'module-permissions',
        name: 'UserModulePermissions',
        component: () => import('@/views/ModulePermissions.vue'),
        meta: { requiresAuth: true, allowedRoles: ['admin', 'manager'] }
      },
      {
        path: 'permission-templates',
        name: 'UserPermissionTemplates',
        component: () => import('@/views/PermissionTemplates.vue'),
        meta: { requiresAuth: true, allowedRoles: ['admin', 'manager'] }
      },
      {
        path: 'role-permission-matrix',
        name: 'RolePermissionMatrix',
        component: () => import('@/views/RolePermissionMatrix.vue'),
        meta: { requiresAuth: true, allowedRoles: ['admin', 'manager'] }
      }
    ]
  },
  // 个人设置
  {
    path: '/profile',
    name: 'UserProfile',
    component: UserProfile,
    meta: { requiresAuth: true }
  },
  // 通知列表页面
  {
    path: '/notifications',
    name: 'NotificationList',
    component: NotificationList,
    meta: { requiresAuth: true }
  },

  // 物料管理模块 - 嵌套路由
  {
    path: '/materials',
    name: 'MaterialManagement',
    redirect: '/materials/dashboard',
    meta: { requiresAuth: true },
    children: [
      {
        path: 'dashboard',
        name: 'MaterialDashboard',
        component: MaterialDashboard,
        meta: { requiresAuth: true }
      },
      {
        path: 'suppliers',
        name: 'SupplierList',
        component: SupplierList,
        meta: { requiresAuth: true }
      },
      {
        path: 'units',
        name: 'UnitList',
        component: UnitList,
        meta: { requiresAuth: true }
      },
      {
        path: 'requisitions',
        name: 'PurchaseRequisitionList',
        component: PurchaseRequisitionList,
        meta: { requiresAuth: true }
      },
      {
        path: 'purchase-orders',
        name: 'PurchaseOrderList',
        component: PurchaseOrderList,
        meta: { requiresAuth: true }
      },
      {
        path: 'sales-orders',
        name: 'SalesOrderList',
        component: SalesOrderList,
        meta: { requiresAuth: true }
      },
      {
        path: 'goods-receipts',
        name: 'GoodsReceiptList',
        component: MaterialDocumentList,
        meta: { requiresAuth: true }
      },
      {
        path: 'delivery-notes',
        name: 'DeliveryNoteList',
        component: MaterialDocumentList,
        meta: { requiresAuth: true }
      },
      {
        path: 'inventory-checks',
        name: 'InventoryCheckList',
        component: InventoryCheckList,
        meta: { requiresAuth: true }
      },
      {
        path: 'batches',
        name: 'MaterialBatchList',
        component: MaterialBatchList,
        meta: { requiresAuth: true }
      },
      {
        path: 'reservations',
        name: 'StockReservationList',
        component: StockReservationList,
        meta: { requiresAuth: true }
      },
      {
        path: 'boms',
        name: 'MaterialBomList',
        component: MaterialBomList,
        meta: { requiresAuth: true }
      },
      {
        path: 'erp-reports',
        name: 'ErpReport',
        component: ErpReport,
        meta: { requiresAuth: true }
      },
      {
        path: 'categories',
        name: 'MaterialCategoryList',
        component: MaterialCategoryList,
        meta: { requiresAuth: true }
      },
      {
        path: 'list',
        name: 'MaterialList',
        component: MaterialList,
        meta: { requiresAuth: true }
      },
      {
        path: 'warehouses',
        name: 'WarehouseList',
        component: WarehouseList,
        meta: { requiresAuth: true }
      },
      {
        path: 'inventory',
        name: 'InventoryList',
        component: InventoryList,
        meta: { requiresAuth: true }
      },
      {
        path: 'locations',
        name: 'LocationList',
        component: LocationList,
        meta: { requiresAuth: true }
      },
      {
        path: 'serial-numbers',
        name: 'SerialNumberList',
        component: SerialNumberList,
        meta: { requiresAuth: true }
      },
      {
        path: 'relationships',
        name: 'MaterialRelationshipList',
        component: MaterialRelationshipList,
        meta: { requiresAuth: true }
      },
      {
        path: 'reports',
        name: 'MaterialReport',
        component: MaterialReport,
        meta: { requiresAuth: true }
      },
      // v2.0 全链路业务页面
      {
        path: 'stock-documents',
        name: 'StockDocuments',
        component: MaterialFlowHub,
        props: { kind: 'stock-documents' },
        meta: { requiresAuth: true, permission: 'material:inventory_view' }
      },
      {
        path: 'scrap-orders',
        name: 'ScrapOrders',
        component: MaterialFlowHub,
        props: { kind: 'scrap-orders' },
        meta: { requiresAuth: true, permission: 'material:inventory_view' }
      },
      {
        path: 'inspections',
        name: 'Inspections',
        component: MaterialFlowHub,
        props: { kind: 'inspections' },
        meta: { requiresAuth: true, permission: 'material:quality_view' }
      },
      {
        path: 'nonconformities',
        name: 'Nonconformities',
        component: MaterialFlowHub,
        props: { kind: 'nonconformities' },
        meta: { requiresAuth: true, permission: 'material:quality_view' }
      },
      {
        path: 'alerts',
        name: 'MaterialAlerts',
        component: MaterialFlowHub,
        props: { kind: 'alerts' },
        meta: { requiresAuth: true, permission: 'material:inventory_view' }
      },
      {
        path: 'alert-rules',
        name: 'AlertRules',
        component: MaterialFlowHub,
        props: { kind: 'alert-rules' },
        meta: { requiresAuth: true, permission: 'material:alert_manage' }
      },
      {
        path: 'trace',
        name: 'MaterialTrace',
        component: MaterialFlowHub,
        props: { kind: 'trace' },
        meta: { requiresAuth: true, permission: 'material:trace_view' }
      },
      {
        path: 'approvals',
        name: 'MaterialApprovals',
        component: MaterialFlowHub,
        props: { kind: 'approvals' },
        meta: { requiresAuth: true, permission: 'material:approve' }
      },
      {
        path: 'spec-templates',
        name: 'SpecTemplates',
        component: MaterialFlowHub,
        props: { kind: 'spec-templates' },
        meta: { requiresAuth: true, permission: 'material:category_manage' }
      },
      {
        path: 'versions',
        name: 'MaterialVersions',
        component: MaterialFlowHub,
        props: { kind: 'versions' },
        meta: { requiresAuth: true, permission: 'material:edit' }
      },
      {
        path: 'supplier-performance',
        name: 'SupplierPerformance',
        component: MaterialFlowHub,
        props: { kind: 'supplier-performance' },
        meta: { requiresAuth: true, permission: 'material:view_reports' }
      },
      {
        path: 'reports-hub',
        name: 'MaterialReportsHub',
        component: MaterialFlowHub,
        props: { kind: 'reports' },
        meta: { requiresAuth: true, permission: 'material:view_reports' }
      },
      {
        path: 'validation-rules',
        name: 'MaterialValidationRules',
        component: MaterialFlowHub,
        props: { kind: 'validation-rules' },
        meta: { requiresAuth: true, permission: 'material:view' }
      }
    ]
  },
  // 合同管理模块 - 嵌套路由
  {
    path: '/contracts',
    name: 'ContractManagement',
    redirect: '/contracts/list',
    meta: { requiresAuth: true },
    children: [
      {
        path: 'list',
        name: 'ContractList',
        component: ContractList,
        meta: { requiresAuth: true }
      },
      {
        path: 'statistics',
        name: 'ContractStatistics',
        component: ContractStatistics,
        meta: { requiresAuth: true }
      },
      {
        path: ':id',
        name: 'ContractDetail',
        component: ContractDetail,
        meta: { requiresAuth: true }
      }
    ]
  },
  // 统计报表模块 - 嵌套路由
  {
    path: '/reports',
    name: 'ReportManagement',
    redirect: '/reports/bug-statistics',
    meta: { requiresAuth: true },
    children: [
      {
        path: 'bug-statistics',
        name: 'ReportBugStatistics',
        component: BugStatistics,
        meta: { requiresAuth: true }
      }
    ]
  },
  // 活动记录模块
  {
    path: '/activities',
    name: 'ActivityList',
    component: ActivityList,
    meta: { requiresAuth: true }
  },
  // 独立需求路由（用于处理 /requirements/requirement_4 这类路径）
  {
    path: '/requirements/:id',
    name: 'RequirementDetail',
    component: RequirementDetail,
    meta: { requiresAuth: true }
  },
  // 独立测试用例详情路由（活动记录跳转用，仅需 caseId）
  {
    path: '/test-cases/:caseId',
    name: 'TestCaseDetailStandalone',
    component: TestCaseDetail,
    meta: { requiresAuth: true }
  },
  // 知识库模块（新版）
  {
    path: '/knowledge',
    name: 'KnowledgeBase',
    component: () => import('@/views/KnowledgeBase.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/knowledge/articles/new',
    name: 'KnowledgeArticleCreate',
    component: () => import('@/views/KnowledgeArticleEdit.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/knowledge/articles/:id/edit',
    name: 'KnowledgeArticleEdit',
    component: () => import('@/views/KnowledgeArticleEdit.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/knowledge/articles/:id',
    name: 'KnowledgeArticleDetail',
    component: () => import('@/views/KnowledgeArticleDetail.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/knowledge/share/:token',
    name: 'KnowledgeShare',
    component: () => import('@/views/KnowledgeShare.vue'),
    meta: { title: '知识分享', public: true }
  },
  // WIKI 知识文档（从企业 WIKI 完整复制的静态内容）
  {
    path: '/wiki',
    name: 'Wiki',
    component: () => import('@/views/Wiki.vue'),
    meta: { requiresAuth: true }
  },
  {
    path: '/wiki/:slug',
    name: 'WikiPage',
    component: () => import('@/views/Wiki.vue'),
    meta: { requiresAuth: true }
  },
  // 系统监控模块
  {
    path: '/monitoring',
    name: 'MonitoringList',
    component: MonitoringList,
    meta: { requiresAuth: true, allowedRoles: ['admin', 'manager'] }
  },
  // 系统设置模块
  {
    path: '/settings',
    name: 'SystemSettings',
    component: SystemSettings,
    meta: { requiresAuth: true, allowedRoles: ['admin', 'manager'] }
  }
]

const router = createRouter({
  history: createWebHashHistory(),
  routes
})

// 路由守卫
router.beforeEach((to, from, next) => {
  const userStore = useUserStore()
  handleRoute(to, next, userStore)
})

// 权限配置
const permissionConfig = {
  '/users/list': {
    allowedRoles: ['admin', 'manager'],
    errorMessage: '权限不足，只有管理员可以访问用户管理页面'
  },
  '/users/module-permissions': {
    allowedRoles: ['admin', 'manager'],
    errorMessage: '权限不足，只有管理员可以访问模块权限管理页面'
  },
  '/users/permission-templates': {
    allowedRoles: ['admin', 'manager'],
    errorMessage: '权限不足，只有管理员可以访问权限模板管理页面'
  },
  '/users/role-permission-matrix': {
    allowedRoles: ['admin', 'manager'],
    errorMessage: '权限不足，只有管理员可以访问角色权限矩阵页面'
  },
  '/users': {
    allowedRoles: ['admin', 'manager'],
    errorMessage: '权限不足，只有管理员可以访问用户管理页面'
  },

  '/attendance': {
    allowedRoles: ['admin', 'manager', 'project_manager', 'hr', 'department_manager', 'software_engineer', 'test_engineer'],
    errorMessage: '权限不足，无法访问考勤管理页面'
  },

  '/materials': {
    allowedRoles: ['admin', 'manager', 'project_manager'],
    errorMessage: '权限不足，无法访问物料管理页面'
  },

  '/contracts': {
    allowedRoles: ['admin', 'manager', 'project_manager'],
    errorMessage: '权限不足，无法访问合同管理页面'
  },

  '/reports': {
    allowedRoles: ['admin', 'manager', 'project_manager', 'hr', 'department_manager'],
    errorMessage: '权限不足，无法访问统计报表页面'
  }
}

// 路由前缀 -> 大功能模块编码映射（用于模块权限拦截）
// 命中后，即使 route meta 没有 allowedRoles 也会被模块权限拦截
const routeModuleMap = {
  '/projects': 'module:project',
  '/bugs': 'module:bug',
  '/attendance': 'module:attendance',
  '/materials': 'module:material',
  '/contracts': 'module:contract',
  '/users': 'module:user',
  '/settings': 'module:settings',
  '/monitoring': 'module:monitoring',
  '/activities': 'module:activity',
  '/knowledge': 'module:knowledge',
  '/wiki': 'module:knowledge',
  '/my-todos': 'module:todo',
  '/personal-plan': 'module:plan',
  '/my-department': 'module:department'
}

// 根据路径找出对应的大功能模块编码
function getRequiredModuleCode(path) {
  if (!path) return null
  for (const [prefix, code] of Object.entries(routeModuleMap)) {
    if (path === prefix || path.startsWith(prefix + '/')) {
      return code
    }
  }
  return null
}

// 统一角色匹配：兼容 position 权限模型，超管/管理员放行
function roleMatches(user, allowedRoles) {
  if (!Array.isArray(allowedRoles) || allowedRoles.length === 0) return true
  if (!user) return false
  if (user.is_super_admin || user.is_admin) return true
  const role = user.role || user.position || ''
  return allowedRoles.some(r => r === role)
}

// 检查用户是否有权限访问指定路径
function hasPermission(path, user) {
  for (const [routePath, config] of Object.entries(permissionConfig)) {
    if (path.startsWith(routePath)) {
      return roleMatches(user, config.allowedRoles)
    }
  }
  // 未配置的路由不在此处拦截（由模块权限/module 权限与后端最终鉴权负责）
  return true
}

// 获取权限错误信息
function getPermissionErrorMessage(path) {
  for (const [routePath, config] of Object.entries(permissionConfig)) {
    if (path.startsWith(routePath)) {
      return config.errorMessage
    }
  }
  return '权限不足，无法访问该页面'
}

function handleRoute(to, next, userStore, attempts = 0) {
  // 检查是否有 token 存在（即使 currentUser 还没加载完成）
  const hasToken = !!localStorage.getItem('token')

  // 有 token 但用户信息未加载时最多等待 5 秒，避免无上限轮询挂起导航
  if (hasToken && !userStore.currentUser && userStore.userLoading && attempts < 100) {
    setTimeout(() => handleRoute(to, next, userStore, attempts + 1), 50)
    return
  }

  continueHandleRoute(to, next, userStore)
}

function continueHandleRoute(to, next, userStore) {
  // 检查是否是公开路由（不需要认证即可访问）
  if (to.meta?.public) {
    next()
    return
  }

  // 已登录用户访问登录页时重定向到工作台
  if (to.path === '/login') {
    if (userStore.isAuthenticated) {
      next('/dashboard')
    } else {
      next()
    }
    return
  }

  // 对于需要认证的页面，检查用户是否已认证
  if (!userStore.isAuthenticated) {
    next('/login')
    return
  }

  // 强制修改密码拦截：管理员重置密码后，用户必须修改密码才能访问其他页面
  // 白名单：/profile（修改密码页面）、/login
  const forceChangeAllowedPaths = ['/profile', '/login']
  if (userStore.currentUser?.must_change_password && !forceChangeAllowedPaths.includes(to.path)) {
    next('/profile')
    return
  }

  // 系统管理员和管理员拥有所有权限，直接放行
  if (userStore.isSuperAdmin) {
    next()
    return
  }

  // 大功能模块权限拦截
  const requiredModule = getRequiredModuleCode(to.path)
  if (requiredModule) {
    if (!userStore.canAccessModule(requiredModule)) {
      next('/dashboard')
      setTimeout(() => {
        import('element-plus').then(({ ElMessage }) => {
          ElMessage.error('你没有访问该功能的权限')
        })
      }, 100)
      return
    }
  }

  // 路由 meta 上的细分权限要求
  if (to.meta?.permissions) {
    const codes = Array.isArray(to.meta.permissions) ? to.meta.permissions : [to.meta.permissions]
    const needAll = !!to.meta.permissionAll
    const ok = needAll ? userStore.hasAllPermission(codes) : userStore.hasAnyPermission(codes)
    if (!ok) {
      next('/dashboard')
      setTimeout(() => {
        import('element-plus').then(({ ElMessage }) => {
          ElMessage.error('权限不足，无法访问该页面')
        })
      }, 100)
      return
    }
  }

  // 有模块权限码时以其为准；否则再核对旧的角色白名单，避免双重标准误拦
  const currentUser = userStore.currentUser
  if (requiredModule) {
    next()
    return
  }

  if (to.meta?.allowedRoles) {
    if (!roleMatches(currentUser, to.meta.allowedRoles)) {
      next('/dashboard')
      setTimeout(() => {
        import('element-plus').then(({ ElMessage }) => {
          ElMessage.error('权限不足，无法访问该页面')
        })
      }, 100)
      return
    }
  } else if (!hasPermission(to.path, currentUser)) {
    next('/dashboard')
    setTimeout(() => {
      import('element-plus').then(({ ElMessage }) => {
        ElMessage.error(getPermissionErrorMessage(to.path))
      })
    }, 100)
    return
  }

  // 权限检查通过，允许访问
  next()
}

export default router
