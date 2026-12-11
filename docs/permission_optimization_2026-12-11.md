# 权限与职位设计排查优化报告（2026-12-11）

> 基线：`docs/permission_design_v4.md` 的待办清单与 `docs/permission_audit_2026-12-10.md`
> 验证脚本：`scripts/check_permission_integrity.py`（通过）、`scripts/audit_permissions.py`、`pytest backend/tests`（7 passed）

## 一、本轮完成的改造

按 v4「下一批」的 P0/P1 优先级，给 4 个此前「仅 JWT」的蓝图补了统一权限守卫，模式复用已验证的 `test_management.before_request`：

| 蓝图 | 端点数 | 改造前仅 JWT | 改造后 | 权限映射 |
|---|---|---|---|---|
| statistics | 19 | 19 | 0 | 读 `statistics:view`，导出 `data:export`；`/dashboard` 保留仅 JWT（首页数据源） |
| knowledge | 40 | 35 | 0 | 按动作映射 14 个知识库权限码；外部分享链接（share_token）免登录放行 |
| personal_plan | 36 | 36 | 0 | `plan:view`（数据在函数内已按 user_id 隔离） |
| materials | 28 | 0（但权限工具导入未调用） | 0 | 按 HTTP 方法 + 特殊端点映射物料权限码 |

另外修正 `rd_kanban._is_admin_user`：移除 `role == 'admin'` 字符串放行，统一走 `permission_unified.is_system_admin()`，消除遗留身份判断与职位授权的口径冲突。

前端 `stores/user.js` 新增 `scopeFor` / `canActOn` getter，开始消费后端已下发但一直闲置的 `permission_scopes`，为按范围显隐操作入口提供能力（纯新增，不改现有组件行为）。

## 二、量化结果

| 指标 | 改造前 | 改造后 |
|---|---|---|
| 行级范围端点（scoped） | 46 (8%) | **136 (24%)** |
| 仅 JWT 端点 | 267 (48%) | **177 (31%)** |
| 未引用权限码 | 122 | **106** |

改造的 4 个蓝图 jwt_only 全部归零。`rd_kanban` 仍有 16 个被计为 jwt_only，但其端点内均调用 `_check_project_access` 做项目级判定，属审计脚本口径未识别，非真实敞口。

## 三、冒烟验证（真实 app + 实例库 JWT）

```
admin   GET  /api/statistics/bugs              → 200
shichan GET  /api/statistics/bugs              → 403 缺少权限：statistics:view
admin   POST /api/statistics/export            → 400（权限已过，业务参数校验）
shichan POST /api/statistics/export            → 403 缺少权限：data:export
shichan GET  /api/statistics/dashboard         → 200（首页保留）
shichan GET  /api/knowledge/statistics         → 403 缺少权限：knowledge:view_statistics
anon    GET  /api/knowledge/enhanced/share/*   → 404（分享链接免登录，边界由 token 有效性控制）
shichan POST /api/materials/                   → 403（有 material:view 无 material:create）
shichan GET  /api/materials/                   → 200
```

## 四、确认过但本轮未改的事项（含原因）

1. **66 个无职位用户 / 75 个 NULL accessible_modules**：多为 `dt_` 演示同步账号。`scope.py` 已对无职位账号降为 SELF，`get_accessible_modules()` 已给最小 4 模块集，安全边界成立；属数据治理而非代码缺陷，需管理侧补职位或重置模块。
2. **前端 85 处 role/position 字符串判断**：`utils/position.js` 已改造为「后端权威字段优先 + 精确匹配」，剩余多在 App.vue / 各详情页做 UI 展示判断，后端守卫兜底，非越权漏洞。彻底清理需逐页替换，列为后续。
3. **`DEPT` 依赖 `users.department` 字符串**：v4 已知设计债，改成 `department_id` 涉及 schema 迁移和数据回填，风险高，本轮不动。
4. **statistics/dashboard 保留仅 JWT**：作为登录首页数据源，若加 `statistics:view` 会使约 10 个职位首页报错，属产品取舍。

## 五、剩余待办（沿用 v4 优先级）

- P1：`users` 19、`requirements` 17、`attendance` 9 个仅 JWT 端点补码
- P2：前端 role/position 判断改消费 `permission_scopes`（本轮已铺好 getter）
- P3：106 个未引用权限码接上或清理
- 设计债：DEPT 改 department_id；合同/物料补 department_id 字段

## 六、回归清单（每次改权限都跑）

```bash
.venv/Scripts/python.exe scripts/check_permission_integrity.py
.venv/Scripts/python.exe scripts/audit_permissions.py --out docs/permission_audit_YYYY-MM-DD.md
.venv/Scripts/python.exe -m pytest backend/tests -q
```
