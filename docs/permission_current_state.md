# 权限系统实现现状（代码审读，2026-12-10）

> 依据：`backend/models/permissions.py`、`backend/enhanced_app.py`、`backend/utils/permission_unified.py`、`backend/api/*.py`、`vue-frontend/src/{stores,router,directives,utils,views}`，以及 `backend/instance/topo_system.db` 的实际数据。

## 0. 结论摘要

1. **一套模型、两套口径**：权限码/模块/职位三套机制并存，但后端 `is_system_admin()` 把「职位管理员」等同于系统管理员，是当前最多越权现象的根因。
2. **接口层只覆盖了约 17%**：437 个路由中约 75 个带权限码或管理员装饰器，其余约 340 个只校验"已登录"。
3. **权限码大量空转**：定义 206 个，接口层实际引用 69 个，137 个只存在于常量、默认角色和模板里。
4. **数据级权限没有统一实现**：项目/需求/风险按成员过滤，缺陷列表、测试管理、知识库、活动记录基本不过滤；`filter_query_by_perm()` 被 7 个文件 import，调用次数 0。
5. **前端只做展示优化**：17 处 `v-permission` 对 46 处基于 role/position 的硬编码判断；101 条路由里 `meta.permissions` 声明为 0，该分支是死代码。

## 1. 存储模型

| 位置 | 字段 | 作用 | 备注 |
|---|---|---|---|
| `users` | `is_super_admin` | 超级管理员，绝对放行 | 模板不作用于超管 |
| `users` | `is_admin` | 管理员标记 | 接口层返回时被"或"上职位判定（见 §3） |
| `users` | `role` | 遗留角色字符串 | 仍被 90 处后端代码、46 处前端代码使用 |
| `users` | `position` | 职位名，关联 `positions.name` | 鉴权主入口 |
| `users` | `custom_permissions` | `{"allowed":[],"denied":[]}` | 用户级加/减权 |
| `users` | `accessible_modules` | `["module:xxx", ...]`，`NULL` 表示未配置 | 显式配置（含空数组）优先 |
| `users` | `must_change_password` | 强制改密闸门 | 全局 `before_request` 拦截 |
| `positions` | `permissions` | JSON 数组，职位权限码 | `is_admin=1` 时该数组被跳过（直接全放行） |
| `positions` | `is_admin` / `is_manager` | 管理员职位 / 经理职位 | `is_manager` 不参与系统级放行（代码注释明确） |
| `permission_templates` | `modules`/`allowed_permissions`/`denied_permissions`/`role` | 一键套用的预设 | 应用为**覆盖写**，共 6 张 |

实际数据快照：

| 用户 | 职位 | is_admin | accessible_modules | allowed | denied |
|---|---|---|---|---|---|
| admin | 系统管理员 | 1（super=1） | `NULL` | 0 | 0 |
| zhangsan | 项目经理 | 0 | 12 项 | 187 | 0 |
| lisi | 软件部经理（职位 is_admin=1） | 0 | 13 项 | 187 | 0 |
| tester1 | 测试工程师 | 0 | 12 项 | 29 | 1（`bug:delete`） |
| developer2 | 软件工程师 | 0 | 12 项 | 0 | 0 |

## 2. 权限码体系

- 共 **206 个**：17 个顶层模块码 `module:*` + 189 个细分码。
- 细分码命名 `域:动作`：`view/create/edit/delete/export/import` 为主，另有业务动词（`resolve/close/reopen/comment/approve/assign/rollback/result_submit/clock_in/...`）。
- 管理类特殊码：`module_perm:view|edit|reset|view_all`、`template:view|create|edit|delete|apply`、`system:admin|config`。
- `MODULE_CATALOG` 17 个模块：默认可见 12 个（工作台、待办、计划、考勤、项目、缺陷、需求、测试、风险、部门、活动、知识库），默认隐藏 5 个（物料、合同、用户、设置、监控）。
- **接口层实际引用 69/206**；未引用集中在：`requirement`(16/17)、`test`(15/16)、`knowledge`(14/14)、`plan`(8/8)、`department`(5/5)、`role`(5/5)、`monitoring`(7/7)、`activity`(4/4)、`position`(5/5)、`module`(15/17 仅前端用)。

## 3. 判定链路

### 3.1 后端 `User.check_permission()`（`enhanced_app.py:571`）

```
is_super_admin                → True
position.is_admin             → True   ← 到此返回，denied 不可见
position.permissions 含该码   → True
custom_permissions.allowed    → True
custom_permissions.denied     → False
否则 False
```

`is_system_admin()`（`utils/permission_unified.py:43`）= `is_super_admin` ∨ `users.is_admin` ∨ `positions.is_admin`。

### 3.2 模块可见性 `User.get_accessible_modules()`（`enhanced_app.py:631`）

1. `accessible_modules` 非 `NULL` → 原样返回（空数组也算显式配置）；
2. 否则系统管理员/职位管理员 → 全部 17 个模块；
3. 否则 `get_default_accessible_modules()`（12 个）。

`check_module()` 先判 `is_system_admin`，命中即放行，**绕过 accessible_modules**。

### 3.3 认证与生效时机

- JWT 只存 `identity=user.id`，有效期 2 小时（`JWT_ACCESS_TOKEN_EXPIRES=timedelta(hours=2)`），另有 refresh token。
- 每次请求由装饰器回库读 `User`，**后端权限改动立即生效**。
- 前端把 user 整体缓存在 `localStorage.user`，**不刷新/不重新登录就看不到权限变化**。

### 3.4 模板应用（`models/permission_template.py:100`）

`apply_to_user()`：覆盖写 `accessible_modules` + `custom_permissions`（allowed/denied），可选覆盖 `users.role`；`is_super_admin` 用户被跳过。

## 4. 接口层覆盖

统计口径：`@xxx.route` 装饰器 437 处。

| 类别 | 数量 | 说明 |
|---|---|---|
| 带权限码/管理员装饰器 | ~75 | `require_perm`、`require_*_perm`、`require_admin` 等 |
| 仅 `@jwt_required()` | ~340 | 任何登录用户可调，含大多数增删改 |
| 无装饰器 | ~22 | `login/register/health/time/知识库分享令牌`；`statistics.py` 19 个把 JWT 写在函数内层包装里 |

分模块现状：

| 模块 | 后端鉴权方式 | 数据范围 | 前端门控 | 现状 |
|---|---|---|---|---|
| 项目 | `require_project_permission('project:view'/'create'/...)` | 成员 / owner / manager（本轮收紧） | `module:project` + 路由 | 较好 |
| 缺陷 | `require_bug_permission('bug:*')`，颗粒最细 | **列表无项目成员过滤**（`Bug.query` 直出）；统计按成员 | `v-permission` 4 处 + 业务判断 | 中 |
| 需求 | 仅 JWT + `check_project_permission()`（成员或 role ∈ admin/manager/project_manager） | 按项目成员 | 无模块映射 | 弱 |
| 测试 | 仅 JWT | **无任何成员/项目校验** | 无模块映射 | 弱 |
| 风险 | `risk:view` + `ProjectMember` 9 处 | 按成员 | 无模块映射 | 中 |
| 考勤 | 本地 `require_permission('attendance:*')` 30+ 处 | 非 `role=='admin'` 仅看本人 | 1 处 `v-permission` | 中 |
| 物料 | `require_material_perm('material:*')` | 无行级范围 | 身份判断 | 中 |
| 合同 | `require_contract_perm('contract:*')`（`contract:view` 重复 15 处） | 无行级范围 | 身份判断 | 中 |
| 知识库 | 仅 JWT + 作者/`check_admin()` 判断 | 编辑删除看作者，读全开 | 身份判断 | 弱 |
| 用户/模块/模板 | 权限码 + 字段白名单 + 审计 | 部门/角色约束 | 页面级 `hasPermission` | 较好 |
| 统计 | 仅 JWT；`role != 'admin'` 收窄项目 | 依赖遗留 role | — | 中 |
| 活动/待办/计划/通知/监控 | 多为仅 JWT 或 role 判断 | 无 | 身份判断 | 弱 |

## 5. 前端执行点

1. `stores/user.js`：`hasPermission / hasAnyPermission / hasAllPermission / canAccessModule`；`is_super_admin || is_admin` 直接放行；`canAccessModule` 还额外放行 `role === 'admin' || 'manager'`。
2. `utils/position.js`：`hasPerm()` 顺序为 **denied → allowed → position_permissions**（与后端相反）；另有 `isAdmin/isSystemAdmin/...` 以职位名精确匹配兜底。
3. `v-permission` 指令：仅 **17 处**（缺陷列表 4、考勤 1、模块权限管理 7、权限模板 5）。
4. 路由守卫 `router.beforeEach`：登录态 → 强制改密 → **超管直接放行** → `routeModuleMap` 模块码 → `meta.permissions` → 遗留 `allowedRoles`/`permissionConfig`。
   - `routeModuleMap` 只有 **14 条**，缺 `/requirements`、`/test-management`、`/risks`；
   - 101 条路由中 `meta.permissions` 声明 **0 条**，该分支永不触发；
   - 兜底依赖 `roleMatches()`（legacy role / position 精确匹配）。
5. `App.vue`：菜单 `hasModule()` 先放行 `is_admin`，再读 `accessible_modules`；另有 8 个 `role === ...` 组合判断控制子菜单。
6. `PermissionWrapper.vue`：包裹式显隐，实际使用极少。

## 6. 管理面

- 页面：`ModulePermissions.vue`（模块权限管理 + 细分权限 Tab）、`PermissionTemplates.vue`（6 张模板）。
- 接口：`/users/module-permissions/catalog`、`/users/module-permissions/users`、`/users/<id>/module-permissions`(GET/PUT/reset)、`/users/permission-templates/*`。
- 守卫：`module_perm:view/edit/reset/view_all`、`template:*`。
- 防提权：`users.py:807` 起，非管理员不可改 `position/role/is_active/is_admin/is_super_admin/custom_permissions/accessible_modules`；仅超管可分配管理员/经理职位；不可修改其他管理员账号。
- 审计：`update_user_permissions`、`user_permissions_updated` 均写审计日志与业务日志。
- 模板应用：`apply_to_user()` 覆盖写，超管跳过，失败逐用户记录 `skipped`。

## 7. 问题清单

### P0

1. **`is_system_admin()` 把职位管理员当系统管理员**：`positions.is_admin=1`（软件部经理、项目经理、总经理等 13 个职位）即全域放行。已导致评论编辑删除、项目列表两处越权；其余数百接口仍沿用旧口径。
2. **数据级缺口**：缺陷列表 `get_bugs()` 从 `Bug.query` 直出，无项目成员约束（有 `bug:view` 即可看全库缺陷）；测试管理全部接口无项目校验，任意登录用户可读写任意项目的套件/用例；知识库、活动、待办、计划、监控无细分码强制。
3. **`denied` 语义不一致且对管理员无效**：前端 denied 最先判定，后端垫底且被 `position.is_admin` 短路。给经理设"限制权限"在后端完全无效。

### P1

4. **模块可见性被身份短路**：`check_module` / `hasModule` / `canAccessModule` 均先判 `is_admin`，`accessible_modules` 对职位管理员形同虚设。
5. **137 个权限码空转**：`requirement:*`、`test:*`、`knowledge:*`、`plan:*`、`department:*`、`role:*`、`monitoring:*`、`activity:*`、`position:*` 几乎没有接口消费。
6. **`filter_query_by_perm()` 0 调用**：7 个文件只 import 未使用，行级权限没有真正落地的统一入口。
7. **路由模块映射不完整**：需求/测试/风险三个模块未纳入 `routeModuleMap`，只能靠菜单显隐；`meta.permissions` 全项目未声明。
8. **前端口径漂移**：46 处身份硬编码 vs 17 处权限指令；`role === 'admin'/'manager'` 与后端 position 模型不等价。

### P2

9. **模板滥用导致最小权限失效**：zhangsan/lisi 的 `allowed` 各 187 条（≈ 全量 189）。
10. **权限变更不即时**：后端即时、前端需刷新或重登（localStorage 缓存 user）。
11. **遗留双轨**：`DEFAULT_ROLES`、`users.role`、`require_roles`、`roleMatches`、`statistics.py` 的 `role != 'admin'` 仍在工作，与 position 模型并存。

## 8. 关键文件索引

| 文件 | 内容 |
|---|---|
| `backend/models/permissions.py` | `PermissionCodes`(206)、`MODULE_CATALOG`(17)、`DEFAULT_ROLES`(8)、`PERMISSION_CATEGORIES`(35 组) |
| `backend/enhanced_app.py:459-681` | `User` 模型、`check_permission`、`get_custom_permissions`、`get_accessible_modules`、`can_access_module`；`:247` 强制改密钩子；`:81` JWT 2h |
| `backend/utils/permission_unified.py` | `is_system_admin`、`check_perm`、`check_module`、7 个装饰器、`filter_query_by_perm` |
| `backend/models/permission_template.py` | 模板模型与 `apply_to_user()` 覆盖语义 |
| `backend/api/auth.py` | 登录/注册/`/auth/me` 的用户 payload（含 `is_admin`、`accessible_modules`、`custom_permissions`、`position_permissions`） |
| `backend/api/users.py` | 模块权限与模板接口、字段白名单、防提权、审计 |
| `backend/api/projects.py` | 项目列表/详情判权（本轮 `_can_view_all_projects`） |
| `backend/api/bugs.py` | 缺陷列表查询与评论判权（本轮 `_is_comment_admin`） |
| `vue-frontend/src/stores/user.js` | 前端四项权限 getter |
| `vue-frontend/src/utils/position.js` | `checkPermission` 与身份兜底 |
| `vue-frontend/src/directives/permission.js` | `v-permission` 指令 |
| `vue-frontend/src/router/index.js:857-1025` | 模块映射、守卫链路 |
| `vue-frontend/src/App.vue:574-637` | 菜单可见性与角色组合判断 |

## 9. 本轮已调整（与本文件同日）

| 位置 | 改动 | 目的 |
|---|---|---|
| `backend/api/auth.py` | 用户 payload 新增 `is_system_admin = bool(is_super_admin or is_admin)` | 提供不含职位判定的严格口径 |
| `backend/api/bugs.py` | 新增 `_is_comment_admin()`，评论 PUT/DELETE 改用它 | 评论只对作者与真管理员开放 |
| `backend/api/projects.py` | 新增 `_can_view_all_projects()`，列表/详情改用它；详情放行成员/owner/manager | 非成员项目不再出现在列表与首页 |
| `vue-frontend/src/views/BugDetail.vue` | `isSystemAdmin()` 改用 `is_super_admin/is_system_admin` | 非作者不显示编辑删除 |
