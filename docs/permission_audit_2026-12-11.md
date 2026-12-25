# 权限审计报告（2026-12-11）

> 由 `scripts/audit_permissions.py` 自动生成，基于 `app.url_map` 与实例数据库，非静态 grep。

## 一、路由覆盖

- 端点总数：**554**
- public: **20** (3%)
- perm: **215** (38%)
- scoped: **46** (8%)
- jwt_only: **267** (48%)
- unknown: **6** (1%)

说明：`perm` = 有权限码/管理员判定；`scoped` = 额外做了行级范围过滤；`jwt_only` = 任何登录用户可调用（本轮改造重点）。

按蓝图统计端点数量（括号内为端点数）：

| 蓝图 | 端点数 | 其中仅 JWT |
|---|---|---|
| users | 43 | 19 |
| requirements | 43 | 17 |
| attendance | 40 | 9 |
| knowledge | 40 | 35 |
| test_management | 39 | 0 |
| personal_plan | 36 | 36 |
| materials_erp | 31 | 0 |
| materials | 28 | 0 |
| rd_kanban | 28 | 16 |
| contracts | 23 | 0 |
| bugs | 21 | 0 |
| statistics | 19 | 19 |

## 二、数据范围（scope）执行点

| 文件 | 命中 |
|---|---|
| attendance.py | filter_query_by_perm×2 |
| audit.py | filter_query_by_perm×2 |
| bugs.py | apply_project_scope×2, can_access_record×8, filter_query_by_perm×2 |
| contracts.py | apply_project_scope×2, filter_query_by_perm×2 |
| materials.py | filter_query_by_perm×2 |
| projects.py | filter_query_by_perm×2 |
| risks.py | apply_project_scope×2 |
| system.py | filter_query_by_perm×2 |
| test_management.py | can_access_project×2 |

> `filter_query_by_perm` 若仅出现在定义处、调用为 0，说明统一行级过滤仍未启用。

## 三、职位配置

- 职位总数：**19**
- `is_admin=1`：**['超级管理员', '系统管理员']**

| 职位 | scope | is_admin | is_manager | 授权条数 | 格式 |
|---|---|---|---|---|---|
| 项目经理 | PROJECT | 0 | 1 | 71 | ok |
| 软件工程师 | SELF | 0 | 0 | 37 | ok |
| 测试工程师 | SELF | 0 | 0 | 35 | ok |
| 市场专员 | SELF | 0 | 0 | 25 | ok |
| 人事经理 | DEPT | 0 | 1 | 22 | ok |
| 高级软件工程师 | PROJECT | 0 | 0 | 44 | ok |
| 高级测试工程师 | PROJECT | 0 | 0 | 40 | ok |
| 软件部经理 | DEPT | 0 | 1 | 49 | ok |
| 测试部经理 | DEPT | 0 | 1 | 47 | ok |
| FPGA经理 | DEPT | 0 | 1 | 50 | ok |
| FPGA工程师 | SELF | 0 | 0 | 38 | ok |
| 超级管理员 | ALL | 1 | 0 | 0 | ok |
| 普通用户 | SELF | 0 | 0 | 15 | ok |
| 人事专员 | DEPT | 0 | 0 | 30 | ok |
| 总经理 | ALL | 0 | 1 | 38 | ok |
| 董事长 | ALL | 0 | 1 | 33 | ok |
| 副总经理 | ALL | 0 | 1 | 38 | ok |
| 系统管理员 | ALL | 1 | 0 | 0 | ok |
| 部门经理 | DEPT | 0 | 1 | 24 | ok |

## 四、用户配置异常

- 无职位用户：**66**（应显式下发最小模块，不能留 NULL）
- allowed 超过 60 条：**0** []
- `accessible_modules` 为 NULL：**75**（走默认 12 模块）

## 五、权限码使用

- 定义：**206**
- 接口层未引用：**122**
  - `requirement` (16): comment, doc_change_status, doc_create, doc_delete, doc_edit, doc_review, doc_rollback, doc_version, export, item_change_status, item_create, item_delete, item_edit, link, view, view_matrix
  - `module` (15): activity, attendance, contract, dashboard, department, knowledge, material, monitoring, plan, requirement, risk, settings, test, todo, user
  - `knowledge` (14): article_create, article_delete, article_edit, article_publish, article_review, category_manage, comment, download, export, like_favorite, share_manage, upload, view, view_statistics
  - `plan` (8): focus_manage, habit_manage, settings, task_create, task_delete, task_edit, time_block_manage, view
  - `user` (8): create, delete, disable, edit, export, import, reset_password, view
  - `monitoring` (7): alert_manage, alert_rule, database, health, logs, performance, view
  - `task` (6): assign, create, delete, edit, update_status, view
  - `department` (5): create, delete, edit, member_view, view
  - `position` (5): assign, create, delete, edit, view
  - `risk` (5): create, delete, edit, view_matrix, view_statistics
  - `role` (5): assign_permission, create, delete, edit, view
  - `worklog` (5): create, delete, edit, review, view
  - `activity` (4): create, delete, export, view
  - `attendance` (3): clock_out, exception_handle, manage
  - `project` (3): export, manage_settings, view_statistics
  - `data` (2): export, import
  - `notification` (2): send, view
  - `settings` (2): log_manage, notification
  - `todo` (2): handle, view
  - `bug` (1): view_statistics
  - `code` (1): submit
  - `permission` (1): view
  - `statistics` (1): view
  - `system` (1): admin

## 六、遗留身份判断

- 后端 `role` / `position` 字符串比较：**102** 处
- 前端 `role ===` / `position.includes`：**152** 处

## 七、结论与待办

- [ ] 267 个端点仅 JWT，需按写操作优先补权限码
- [ ] 用户级 allowed 膨胀 / 无职位账号需要统一归口
- [ ] role/position 字符串判断仍在生效，与 scope 口径并存
