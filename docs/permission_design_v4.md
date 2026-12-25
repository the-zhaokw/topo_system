# 权限设计 v4：从「有权限码」到「有数据范围」

> 基线：`backend/instance/topo_system.db`（2026-12-10 19:5x）、554 个端点、19 个职位、206 个权限码
> 前置：v3 已解决「职位不再产生身份」，详见 `permission_design_v3.md`
> 审计：`docs/permission_audit_2026-12-10.md`（可重复生成）
> 脚本：`scripts/audit_permissions.py`（只读）

---

## 一、上一轮留下的五个缺口，本轮的处理结果

| v3 遗留问题 | 本轮处理 | 状态 |
|---|---|---|
| `@scope` 只是字符串后缀，查询层不生效 | 新增 `backend/utils/scope.py`，在缺陷/风险/合同/测试四处落地 | **已修** |
| 测试管理 39 个端点仅 JWT，可跨项目读写 | 蓝图级 `before_request` 守卫：权限码 + 项目范围 | **已修** |
| 缺陷列表直出 `Bug.query` | `apply_project_scope` 按 `bug:view` 收窄 | **已修** |
| 模块可见性与职位授权脱节 | `get_accessible_modules()` 改为从授权域推导 | **已修** |
| 前端无范围信息 | `/auth/me` 新增 `permission_scopes` | **已提供** |
| 267 个端点仍仅 JWT | 未处理，列入下一批（见 §六） | 未动 |

---

## 二、Scope 语义（本轮唯一新增的抽象）

权限码回答「能不能做」，scope 回答「能对哪些行做」。两者缺一，权限就是半残的。

```
SELF < ASSIGNED < PROJECT < DEPT < ALL
```

| scope | 行过滤规则 | 典型岗位 |
|---|---|---|
| `ALL` | 不加条件 | 平台管理员、董事长/总经理 |
| `DEPT` | 项目集合 = 本部门成员参与的项目 ∪ 本部门负责人的项目 | 部门经理、人事经理 |
| `PROJECT` | 项目集合 = 我参与 / 我负责 / 我是项目经理的项目 | 项目经理、工程师 |
| `ASSIGNED` | 只保留「指派给我」或「我创建」的行 | 工程师改缺陷 |
| `SELF` | 只保留「我创建」的行 | 个人事务 |

**关键规则（都写进代码，不靠自觉）**

1. `denied` 永远最先生效，平台管理员也拦（`is_super_admin` 除外）。
2. `custom.allowed` **不会放大范围**：职位里有同码授权就沿用职位的显式 scope；没有则用职位默认 scope；无职位账号降为 `SELF`。
3. `SELF / ASSIGNED` **不能**与项目条件做 `OR`，否则「只看自己」会退化成「看全项目」（本轮修过一次）。
4. 无法判定归属时**返回空集**，绝不退化为 `ALL`。

---

## 三、落地位置

### 1. `backend/utils/scope.py`（新）

| 函数 | 用途 |
|---|---|
| `effective_scope(user, code)` | 返回有效范围或 `None`（无权限） |
| `apply_project_scope(query, project_col, user, code, own_cols)` | 列表查询收窄 |
| `can_access_project(user, code, project_id)` | 单项目判定 |
| `can_access_record(user, code, project_id, owner_ids)` | 单记录判定（含归属列） |

### 2. 缺陷（`backend/api/bugs.py`）

- 列表：`Bug.query` → `apply_project_scope(..., 'bug:view')`
- 详情：`can_access_record(..., 'bug:view')`，看不到就 404/403 而不是返回数据
- 更新：删掉 `role in ['admin','manager']` 兜底，改 `can_access_record(..., 'bug:edit')`
- 状态流转：数据边界用 `bug:view`；**具体流转码仍由 `require_bug_status_permission` 判**
- 删除：`can_access_record(..., 'bug:delete')`
- 新增：改 `assigned_to / resolved_by / verifier_id` 需要 `bug:assign`，防止「能编辑就能改派」

### 3. 风险与合同

- `risks.get_risks()`：按 `risk:view` 收窄（此前任何登录用户可读全公司风险）
- `contracts.ContractListResource.get()`：按 `contract:view` 收窄；框架合同（无 `project_id`）按创建人兜底

### 4. 测试管理（39/39 端点）

`@test_management_bp.before_request` 统一守卫：

1. `OPTIONS` 放行（CORS 预检）
2. JWT 校验 → 401
3. 端点 → 权限码映射（`_TEST_ENDPOINT_CODES`，39 条，缺映射直接 403 并记 error）
4. 从 `view_args` / 请求体反推项目 id（`suite_id`、`case_id`、`execution_id`、`review_id`、`link_id`、批量 ids）
5. `can_access_project` 逐个校验

效果：`developer2` 读项目 1 的测试集 → 403；写项目 1 的测试集 → 403（无 `test:suite_create`）；读自己的项目 4 → 200。

### 5. 模块可见性（`enhanced_app.get_accessible_modules`）

`accessible_modules` 为空时不再一律发默认 12 个，而是：

```
个人工作台（dashboard / todo / plan）
∪ { 域 → module:域 | 该域任一权限码被授权 }
```

避免「菜单能点、进去 403」。无职位账号仍为最小 4 个。

---

## 四、实测结果

`scope` 解析（职位授权 + custom）：

| 账号 | 职位 | bug:view | bug:edit | test:view | 可见缺陷 |
|---|---|---|---|---|---|
| admin | 系统管理员 | ALL | ALL | ALL | 54 |
| lisi | 软件部经理 | DEPT | DEPT | DEPT | 54 |
| zhangsan | 项目经理 | PROJECT | PROJECT | PROJECT | 54 |
| developer2 | 软件工程师 | PROJECT | **ASSIGNED** | PROJECT | 0（项目 4 无缺陷） |
| tester1 | 测试工程师 | PROJECT | **SELF** | PROJECT | 54 / 可编辑 1 |
| shichan | 市场专员 | **None** | None | None | 0 |

接口冒烟（`app.test_client` + 真实 JWT）：

```
developer2  GET  /api/test-management/suites/1   → 403 无权访问该项目的测试数据
developer2  GET  /api/test-management/suites/4   → 200
shichan     GET  /api/test-management/suites/4   → 403 缺少权限：test:view
admin       GET  /api/test-management/suites/1   → 200
developer2  POST /api/test-management/suites      → 403 缺少权限：test:suite_create
```

模块派生：

```
admin 17 | lisi 13 | zhangsan 12 | developer2 12 | tester1 12
shichan 10 | hr_manager 7 | dt_manager2936 4
```

`pytest backend/tests -q`：**7 passed**。

---

## 五、当前覆盖率（审计脚本口径）

| 类别 | 数量 | 占比 |
|---|---|---|
| 端点总数 | 554 | 100% |
| 公开（登录/健康检查/静态） | 20 | 3% |
| 有权限判定 | 215 | 39% |
| 有行级范围 | 46 | 8% |
| **仅 JWT** | **267** | **48%** |
| 未分类 | 6 | 1% |

按蓝图看，最需要补的：`knowledge` 35、`personal_plan` 36、`rd_kanban` 28、`statistics` 19、`users` 19。

---

## 六、下一批（按风险排序）

| 优先级 | 内容 | 验收 |
|---|---|---|
| P0 | `knowledge` 列表/搜索加 `knowledge:view` + 可见范围（公开/部门/私有） | 非授权用户列表为空；私有草稿仅作者可见 |
| P0 | `statistics` 19 个端点：JWT 写在函数内层，需改成装饰器或函数内 `require_perm` | 未授权调用 403 |
| P1 | `personal_plan` / `rd_kanban`：至少加 `plan:view` / `project:view` | 无码用户 403 |
| P1 | `materials` 行级范围（`material:view` 按部门/创建人） | 跨部门不可见 |
| P2 | 前端 46 处 `role/position` 字符串判断改为 `permission_scopes` | 硬编码 = 0 |
| P2 | `filter_query_by_perm` 删除（import 7、调用 0，已死代码） | 引用 = 0 |
| P3 | 122 个未引用权限码：接上或删除 | 空转 ≤ 20 |

### 已知设计债

1. **`DEPT` 依赖 `users.department` 字符串**与 `ProjectMember → User.department` 反推。部门或职位改名会静默断链，需要改成 `department_id`。
2. **合同/物料的「部门」归属**目前靠创建人反推，没有 `department_id` 字段，跨部门场景会偏窄。
3. **前端仍靠 `position_permissions` 显隐按钮**，`permission_scopes` 已下发但尚未消费；会出现「按钮可见、请求 403」的体验落差。
4. **`is_super_admin` 不受 `denied` 约束**（运维兜底），需 DBA 级才可设置。

---

## 七、回归清单（每次改权限都跑）

```bash
python scripts/check_permission_integrity.py   # 配置自检
python scripts/audit_permissions.py            # 覆盖率报告
python -m pytest backend/tests -q              # 冒烟
```

外加三条人工断言：

1. `developer2` 读非成员项目的缺陷/测试 → 必须空或 403
2. `tester1` 改他人缺陷 → 必须 403
3. `shichan`（市场专员）任何缺陷接口 → 必须 403
