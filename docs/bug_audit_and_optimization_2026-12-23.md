# 系统设计与实现排查、缺陷修复及优化报告（2026-12-23）

> 排查对象：`D:/topo_system`（Flask 后端 36 个 API 模块 / 556 端点、Vue 3 前端 96 个活跃页面、Taro 小程序）
> 基线：`pytest backend/tests` 21 passed；`check_permission_integrity.py` 通过；`check_api_contract.py` 63 项历史基线缺口
> 原则：**不改变核心功能与既有 URL/响应契约**，先复现后修复，每个修复配套回归验证。

---

## 一、排查方法与范围

| 维度 | 手段 | 发现 |
|---|---|---|
| 模块职责与路由 | 基于真实 `app.url_map` 全量检查端点、重复注册、视图签名 | 1 处重复 GET 路由、16 处路径参数签名不匹配 |
| 静态分析 | `pyflakes` 全量扫描、`compileall`、AST 异常传播分析 | 35 处 `except Exception` 吞掉 `HTTPException` |
| 动态探测 | 临时 SQLite + 真实应用，遍历全部 317 个 GET 路由及边界参数 | 修复前 5 个必现 500；分页/非法参数无新增 500 |
| 数据权限 | 构造 `SELF` 范围账号、比对列表与详情判定 | 列表按 SELF 收窄为 0 条，详情接口却返回 200（越权） |
| 历史证据 | 分析 `backend/logs/errors/errors.log`、`enhanced_app.log` | 确认合同/里程碑签名错误在真实运行中多次触发 |
| 前端流程 | 路由守卫、Pinia 状态、axios 刷新令牌、生产构建 | 无感刷新后 `userStore.token` 未同步；`api.js` 重复键 |

---

## 二、问题清单（按严重程度）

### P0-1　Flask-RESTful 路由参数与视图方法签名不匹配（必现 500）

- **根因**：`add_resource` 同时注册集合路径与详情路径（如 `/<int:contract_id>/deliveries` 与 `/<int:contract_id>/deliveries/<int:delivery_id>`），使所有 HTTP 方法都绑定到两个 URL；但 `get`/`post` 方法未声明详情路径变量，Flask 调用时抛出 `TypeError: got an unexpected keyword argument`。
- **影响范围**：16 处（4 个文件），涉及合同交付/付款/风险、交付里程碑、知识产权条款分析、物料大类/物料/仓库/库位/库存交易/序列号/物料关系/盘点单的 POST 与部分 GET。历史错误日志中 `ContractDeliveryResource.get()`、`ContractPaymentResource.get()`、`DeliveryMilestoneResource.get()`、`ContractRiskResource.get()`、`IntellectualPropertyAnalysisResource.get()` 均有真实触发记录。
- **复现**：`GET /api/contracts/1/deliveries/1`、`GET /api/contracts/1/payments/1`、`GET /api/contracts/delivery/milestones/1/1` → 修改前均返回 500 `UNHANDLED_ERROR`。
- **优化建议**：集合与详情资源尽量拆分注册；若维持现有 URL 结构，方法签名必须显式声明可选路径参数，并新增自动化契约巡检防回归。
- **修复内容**：
  - `backend/api/contracts.py`：`ContractDeliveryResource.get/post` 增加可选 `delivery_id`（GET 传入时返回单条或 404）；`ContractPaymentResource.get/post` 增加可选 `payment_id`；`ContractRiskResource.post` 增加可选 `risk_id`。
  - `backend/api/delivery_tracking.py`：`DeliveryMilestoneResource.get/post` 增加可选 `milestone_key`（GET 传入时按 key 过滤或 404）。
  - `backend/api/contracts_enhanced.py`：`IntellectualPropertyAnalysisResource.post` 增加可选 `clause_type`。
  - `backend/api/materials.py`：8 个 Resource 的 `post()` 增加对应可选 `*_id` 参数。
  - 新增 `scripts/check_route_contract.py`，将签名与重复路由检查固化为常态巡检。
- **验证结果**：巡检 664 个路由方法组合，`签名不匹配: 0`；317 个 GET 路由动态探测 `5xx/exceptions: 0`；新增回归测试 `test_all_route_parameters_are_declared`、`test_contract_resource_detail_routes_do_not_500` 通过。

### P0-2　`except Exception` 吞掉 `HTTPException`，404 被伪装成 500

- **根因**：`backend/api/requirements.py` 中 35 个视图函数使用 `X.query.get_or_404(...)` 后统一 `except Exception as e: return jsonify({'error': str(e)}), 500`。`werkzeug.exceptions.NotFound` 继承自 `Exception`，被捕获后转换为 500 并泄露内部异常文本。
- **影响范围**：需求文档/条目/版本/评论/关联/评审/影响分析等全部 35 个详情类接口；任何不存在的 ID 都返回 500 而非 404，前端误报「服务器内部错误」，监控指标失真。
- **复现**：`GET /api/requirement-versions/99999999`、`GET /api/requirement-reviews/99999999` → 修改前返回 `500 {"code":"HTTP_ERROR","error":"404 Not Found: ..."}`。
- **优化建议**：业务层 `except Exception` 必须先放行 `HTTPException`，交由全局错误处理器统一渲染；避免把 `str(e)` 直接暴露给客户端。
- **修复内容**：`backend/api/requirements.py` 引入 `HTTPException`，在全部 43 处 `except Exception as e:` 之前增加 `except HTTPException: raise`。
- **验证结果**：上述两个接口返回标准 404，且响应体不含 `404 Not Found` 内部异常文本；`test_requirement_http_not_found_is_not_wrapped_as_500` 通过。

### P0-3　`SELF` 数据范围在记录级判定中退化为「看整个项目」（越权）

- **根因**：`backend/utils/scope.py:can_access_record` 在 `scope in ('SELF','ASSIGNED')` 且当前用户不是归属人时，未直接拒绝，而是继续 fall through 到 `can_access_project()`；与 `apply_project_scope()` 的严格归属过滤口径相矛盾。
- **影响范围**：`backend/api/bugs.py` 4 处调用（`bug:view` 详情、`bug:edit` 更新、`bug:delete` 删除等）。`SELF` 用户列表查询返回 0 条，却能通过详情接口读取/修改/删除同项目内他人缺陷。
- **复现**：授予用户 `bug:view@SELF` 并加入项目，访问他人 Bug 的 `GET /api/bugs/{id}` → 修改前返回 200 完整详情。
- **优化建议**：所有数据范围判定统一遵循「最窄优先、无法判定归为空集」，`can_access_record` 与 `apply_project_scope` 使用同一语义。
- **修复内容**：`can_access_record` 对 `SELF/ASSIGNED` 直接按 `owner_ids` 判定，命中本人放行，否则返回 `False`；不再回退到项目范围。
- **验证结果**：同一复现场景 `GET /api/bugs/{other_id}` → 403 `无权查看此缺陷`，`GET /api/bugs/{own_id}` → 200；`test_self_scope_cannot_access_others_bug_detail` 通过。权限完整性检查仍全部通过。

---

### P1-1　`GET /api/users/positions` 重复注册，管理员职位详情接口不可达

- **根因**：`backend/api/users.py` 中 `get_positions`（1976 行）与 `get_position_list`（2363 行）同时绑定 `GET /positions`，Flask 静默采用先注册者，后者永远不被调用。
- **影响范围**：管理员职位详情（含 `description`、`is_admin`、`is_manager`、`user_count`）无法访问；前端 `api.js` 中重复的 `getPositions` 键遮蔽了语义。
- **修复内容**：保留 `get_positions` 的既有契约（返回职位名字符串列表，供前端下拉使用），将 `get_position_list` 迁移至 `GET /api/users/positions/detail`；清理 `api.js` 重复键并新增 `getPositionDetails`。
- **验证结果**：`/users/positions` 返回字符串数组，`/users/positions/detail` 管理员返回对象数组、普通用户 403；`test_positions_routes_are_distinct` 与 `test_no_duplicate_route_method_registration` 通过。

### P1-2　无感刷新令牌后 Pinia 状态未同步

- **根因**：`vue-frontend/src/services/api.js:doRefreshToken` 刷新成功后只写 `localStorage.setItem('token', newToken)`，未同步 `useUserStore().token`；而 `App.vue` 多处（通知轮询、WebSocket 初始化、watch 登录态）依赖 `userStore.token`。
- **影响范围**：access token 过期并自动刷新后，应用内部分模块继续使用过期 token，导致偶发 401 与通知轮询中断。
- **修复内容**：在 `doRefreshToken` 成功后同步 `userStore.token`（try/catch 兼容 Pinia 未初始化场景）。
- **验证结果**：前端 `npm run build` 通过，无语法与打包错误。

---

### P2　健壮性、性能与可维护性优化

| 编号 | 问题 / 根因 | 影响范围 | 落地内容 | 验证 |
|---|---|---|---|---|
| P2-1 | 全局 `@app.errorhandler(Exception)` 将 `HTTPException`（404/400 等预期客户端错误）记录为 ERROR 并打印完整堆栈 | 错误日志噪音大，掩盖真实 500 | `enhanced_app.py` 将 HTTPException 判断前移，4xx 记 INFO、5xx 记 ERROR，响应结构不变 | 全量 GET 探测与测试通过 |
| P2-2 | `get_position_list` 对每个职位单独执行 `COUNT(*)`，典型 N+1 查询 | 19 个职位 → 19 次数据库往返 | 改为一次 `GROUP BY` 聚合统计，2 次查询完成 | `test_positions_routes_are_distinct` 通过 |
| P2-3 | 缺少路由契约层面的自动化防回归检查 | 同类签名/重复路由问题易复发 | 新增 `scripts/check_route_contract.py`（664 组合，JSON 输出 + 退出码） | 巡检通过，纳入回归清单 |
| P2-4 | `vue-frontend/src/services/api.js` 中 `getPositions` 键重复定义 | 可维护性 | 删除重复键，补充 `getPositionDetails` | 构建通过 |

---

## 三、关键边界情况覆盖

| 场景 | 处理方式 | 验证结果 |
|---|---|---|
| 合同交付/付款详情 ID 不存在 | 返回 404 与明确中文提示，不抛 500 | 测试通过 |
| 里程碑 key 不存在 | 返回 404 `里程碑不存在` | 测试通过 |
| 需求版本/评审 ID 不存在 | 返回 404，不泄露内部异常文本 | 测试通过 |
| `SELF` 用户访问他人记录 / 本人记录 | 403 / 200 分别正确 | 测试通过 |
| 管理员 / 普通用户访问职位详情 | 200 / 403 | 测试通过 |
| 分页 `page=0`、`per_page=0/-1/abc` | 各模块 `clamp_pagination` 或 ORM 兜底 | 抽样 9 个接口无 500 |
| 全部 317 个 GET 路由（含路径参数） | 临时库真实请求 | 0 个 5xx / 异常 |
| 前端生产构建 | `npm run build` | 21.5s 构建成功 |

---

## 四、遗留问题与后续优化建议（未改动，附原因）

1. **API 契约基线 63 项历史缺口**：`scripts/check_api_contract.py` 仍报 63 项，与修改前基线完全一致。经交叉核对 96 个活跃路由页面，主要来自 `api.js` 中重构后未清理的历史方法（如 `requirement-sets`、`issues`）及未启用视图；活跃页面调用均有后端实现。建议后续清理僵尸方法并收敛基线，避免噪声掩盖真实缺口。
2. **权限审计待办（沿用既有设计文档）**：`users` 19、`requirements` 17、`attendance` 9 个仅 JWT 端点补权限码；106 个未引用权限码接上或清理；`DEPT` 依赖 `users.department` 字符串的 schema 迁移。涉及权限模型与数据回填，需独立评估后推进。
3. **分页参数收敛不统一**：约 20 处仍直接使用 `request.args.get('per_page', ..., type=int)` 而无上限，存在 `per_page=1000000` 拖库风险；建议分批替换为现成的 `utils.api_response.clamp_pagination`。
4. **数据库提交方式**：`safe_commit()` 已定义但 316 处仍直接 `db.session.commit()`；建议在高并发写链路（ERP 库存、考勤审批）统一事务边界与失败回滚策略。
5. **前端遗留角色字符串判断**：`stores/user.js:canAccessModule` 仍有 `role === 'admin' || role === 'manager'` 放行；后端已统一 `is_system_admin`，彻底对齐需先确认 `manager` 角色用户的 `is_admin` 下发情况，避免菜单误隐，故本轮未改。

---

## 五、第一轮回归验证汇总

```bash
.venv/Scripts/python.exe -m pytest backend/tests -q                  # 27 passed
.venv/Scripts/python.exe scripts/check_route_contract.py             # 664 组合，0 不匹配 / 0 重复
.venv/Scripts/python.exe scripts/check_permission_integrity.py       # 全部检查通过
.venv/Scripts/python.exe scripts/check_api_contract.py               # 63 项与基线一致，无新增
cd vue-frontend && npm run build                                     # 构建成功
```

### 变更文件清单

| 文件 | 变更 |
|---|---|
| `backend/api/contracts.py` | 修复 6 处 Resource 方法签名，GET 支持单条查询 |
| `backend/api/delivery_tracking.py` | 修复里程碑 GET/POST 签名，GET 支持按 key 过滤 |
| `backend/api/contracts_enhanced.py` | 修复知识产权分析 POST 签名 |
| `backend/api/materials.py` | 修复 8 处 Resource POST 签名 |
| `backend/api/requirements.py` | 43 处异常处理放行 `HTTPException` |
| `backend/api/users.py` | 拆分重复职位路由；职位人数统计改 GROUP BY |
| `backend/utils/scope.py` | 修复 SELF/ASSIGNED 记录级越权 |
| `backend/enhanced_app.py` | HTTPException 日志分级 |
| `vue-frontend/src/services/api.js` | 刷新令牌同步 Pinia；清理重复键 |
| `backend/tests/test_regressions_audit.py` | 新增 6 个回归测试（新建） |
| `scripts/check_route_contract.py` | 新增路由契约巡检脚本（新建） |
| `docs/bug_audit_and_optimization_2026-12-23.md` | 本报告（新建） |

> 说明：运行权限/契约巡检脚本时，SQLite 连接对 `backend/instance/topo_system.db` 执行了 WAL checkpoint（未跟踪的 `-wal`/`-shm` 文件被正常清理），主库逻辑数据未作任何业务修改。

---

## 六、第二轮：遗留项全部落地（2026-12-23 追加）

用户对第四节所列遗留项要求「全部修复」，本轮逐项落地如下。

### 6.1 前后端 API 契约缺口清零（63 → 0）

| 项 | 根因 | 修复内容 |
|---|---|---|
| 巡检脚本误报 | `check_api_contract.py` 行号用 `content.find(path)` 定位子串，重复路径导致行号错位；`fetch` 一律按 GET 处理 | 改用 `match.start('path')` 计算行号；从 `fetch` 调用窗口解析 `method: 'PUT/DELETE/POST'`，消除 4 项误报 |
| `api.js` 50 项缺口 | 重构后遗留的僵尸方法（如 `requirements.*`、`issues.*`、`attendance.*` 旧接口），无任何活跃组件引用 | 精确删除 50 个未被引用且含缺失请求的方法；`--update-baseline` 将基线收敛为 `[]` |
| 死组件 8 项缺口 | `KnowledgeEnhanced.vue`、`VersionHistory.vue` 无任何路由/组件引用 | 删除 2 个死组件；对应后端接口保留，可从 git 历史恢复 |
| 自定义报表 1 项缺口 | `bugStatisticsService.getCustomReport` 无引用 | 删除该僵尸方法 |

结果：`check_api_contract.py` → `[PASS] 前端调用的接口均能在后端找到`（661 后端路由 / 518 前端调用，0 缺口）。

### 6.2 分页参数全量收敛

- 将 `attendance.py`(5)、`knowledge.py`(4)、`contracts.py`(2)、`audit.py`(1)、`materials.py`(2)、`materials_erp.py`(1) 共 15 处直接解析 `page`/`per_page` 的代码统一替换为 `utils.api_response.clamp_pagination`，保留各自默认每页条数（10/20），上限统一 100（ERP 200）。
- `materials.py` 列表接口原有「非数字返回 400」契约保持不变。
- 回归：`test_pagination_is_clamped_for_non_admin_endpoints` 验证非法值回退与上限收敛。

### 6.3 事务提交与失败回滚统一

- 复现确认：SQLAlchemy `commit()` 失败后 `Session.is_active=False`，同请求内后续查询抛 `PendingRollbackError`；182 处 `commit` 位于宽泛 `except Exception` 内。
- 修复：
  - `safe_commit()` 增加对 SQLite `database is locked` 的退避重试（最多 3 次），其余异常回滚后原样抛出。
  - 注册 `@app.teardown_request` 钩子 `_rollback_unfinished_transaction`，请求结束时自动回滚未提交/失败事务，防止脏 session 污染后续请求。
- 回归：`test_safe_commit_rolls_back_on_integrity_error` 验证失败后 `is_active=True` 且数据无重复。

### 6.4 权限守卫补齐与身份判定对齐

- 新增 `backend/utils/permission_guard.py`：
  - 提供蓝图级守卫工厂 `register_blueprint_guard` 与集中映射 `BLUEPRINT_GUARDS`，默认 fail-closed；
  - 提供 app 级资源守卫 `register_resource_guard` 与 `RESOURCE_GUARDS`，覆盖 Flask-RESTful 资源（父蓝图 `before_request` 不作用于子蓝图路由，故挂 app 层）。
- 仅映射**实例库中已有职位授权覆盖**的权限码；管理域零覆盖码（`template:*`、`module_perm:*`、`monitoring:*`、`perf:*` 等）统一要求 `is_system_admin`，避免误伤合法用户。
- 覆盖 16 个蓝图 + 17 类资源：bug_statistics、requirements、users、attendance、activities、work_logs、risks、todos、notifications、monitoring、performance、data、export、contracts_statistics、delivery_tracking、contracts_enhanced、wiki。
- 保留仅 JWT 的接口为合理的自服务/通用入口（登录改密、头像、站内通知读写、项目级判定已内建的 rd_kanban、搜索历史等）。
- 前端身份判定与后端权威字段对齐：
  - `stores/user.js:canAccessModule` 移除 `role === 'admin'/'manager'` 字符串放行，改用 `is_super_admin || is_admin || is_system_admin`；
  - `utils/position.js:isAdmin/isSystemAdmin` 移除「总经理」职位名兜底，仅保留后端 `is_admin` 职位名精确匹配。
- 权限审计量化变化：`scoped 136 → 268`，`jwt_only 177 → 45`，`未引用权限码 105 → 83`；`check_permission_integrity.py` 全部通过；真实 JWT 冒烟验证管理员 200 / 普通用户 403。

> **唯一未做破坏性迁移的设计债**：`DEPT` 范围依赖 `users.department` 字符串（User 模型无 `department_id` 列，合同/物料表亦无）。改为 `department_id` 需要 schema 迁移 + 66 个无职位账号与 19 个职位的数据回填，属于核心数据结构变更；当前 `scope._department_project_ids` 对无法反推的项目一律返回空集，安全边界成立。建议作为独立迁移专项推进。

### 6.5 第二轮回归验证汇总

```bash
.venv/Scripts/python.exe -m pytest backend/tests -q                  # 30 passed
.venv/Scripts/python.exe scripts/check_route_contract.py             # 664 组合，0 不匹配 / 0 重复
.venv/Scripts/python.exe scripts/check_api_contract.py               # [PASS] 0 缺口
.venv/Scripts/python.exe scripts/check_permission_integrity.py       # 全部检查通过
.venv/Scripts/python.exe scripts/audit_permissions.py --out ...       # scoped=268, jwt_only=45
全量 GET 路由动态探测（317 个）                                       # 0 个 5xx
cd vue-frontend && npm run build                                     # 构建成功
```

### 6.6 第二轮新增/变更文件

| 文件 | 变更 |
|---|---|
| `backend/utils/permission_guard.py` | 新建：蓝图守卫工厂、集中映射与 Flask-RESTful 资源守卫 |
| `backend/utils/permission_guard.py` / `backend/enhanced_app.py` | 接入守卫与 `teardown_request` 事务回滚、增强 `safe_commit` |
| `backend/api/attendance.py`, `audit.py`, `contracts.py`, `knowledge.py`, `materials.py`, `materials_erp.py` | 分页参数统一 `clamp_pagination` |
| `vue-frontend/src/services/api.js`, `bugStatisticsService.js` | 清理僵尸方法 |
| `vue-frontend/src/views/KnowledgeEnhanced.vue`, `src/components/VersionHistory.vue` | 删除无引用死组件 |
| `vue-frontend/src/stores/user.js`, `src/utils/position.js` | 身份判定对齐后端权威字段 |
| `scripts/check_api_contract.py`, `scripts/api_contract_baseline.json` | 修正行号与 fetch 方法识别；基线清零 |
| `backend/tests/test_regressions_audit.py` | 追加分页、事务回滚、权限守卫 3 个回归测试（共 9 个） |

---

## 七、第三轮：性能、索引与交互优化（2026-12-23 追加）

### 7.1 监控/性能接口阻塞式 CPU 采样（性能 P0）

- **根因**：`monitoring.py` 两次 `psutil.cpu_percent(interval=1)`、`performance.py` 一次 `psutil.cpu_percent(interval=1)` 在 HTTP 请求内同步阻塞 1~2 秒；`/api/monitoring/dashboard` 内部调用 `get_performance_metrics()`，同样受累。
- **影响**：三个接口稳定 1~2 秒，拖慢监控面板且高并发下堆积线程。
- **修复**：新增 `backend/utils/system_metrics.py`，改为 `interval=None` 非阻塞采样 + 1 秒 TTL 缓存（模块加载时建立初始基准），返回结构与字段完全不变；`monitoring.py` 与 `performance.py` 共用该工具。
- **量化**：最慢接口 **2023ms → 104ms（约 19 倍）**；317 个 GET 路由平均耗时 **21.57ms → 5.62ms（约 3.8 倍）**。

### 7.2 监控数据库统计的无效表查询

- **根因**：`monitoring.get_database_stats` 硬编码了历史表名 `tasks`、`attendance`，当前 ORM 中不存在，每次调用都会触发 `OperationalError: no such table` 并打印完整 WARNING 堆栈。
- **修复**：按 `db.metadata.tables` 过滤候选表，仅统计已注册 ORM 表；保留正则表名校验与失败降级。

### 7.3 高频查询索引补齐

- 在 `backend/utils/db_maintenance.py:PERFORMANCE_INDEXES` 补充 9 项索引定义（幂等、启动时自动补建）：
  - `projects(status, created_at)`、`projects(owner_id)`、`projects(manager_id)`
  - `knowledge_articles(status, created_at)`
  - `users(is_active)`、`users(department)`、`users(position)`
  - `attendance_records(record_date)`、`contracts(risk_level)`
- 已对实例库执行补建（`created: 9`，复查缺失为 0），逻辑数据不变。

### 7.4 权限审计口径与管理员判定统一

- `scripts/audit_permissions.py` 增加对 app 层 `_guard_api_resources` 守卫的识别，使 Flask-RESTful 资源不再被误计为「仅 JWT」：`scoped 268 → 283`，`jwt_only 45 → 26`（剩余均为合理的自服务/通用入口）。
- `performance.py` 4 处遗留 `user.role != 'admin'` 统一改为 `is_system_admin(user)`，与 app 层资源守卫口径一致。

### 7.5 前端交互与源码清理

- `vue-frontend/src/services/api.js` 响应拦截器：下载类请求失败时响应体为 Blob，先解析其 JSON 文本再进入各状态码分支，统一使用 `errorData`，让用户看到后端真实错误原因而非笼统提示。
- 删除源码目录残留备份 `backend/api/projects.py.bak`。

### 7.6 第三轮回归验证

```bash
.venv/Scripts/python.exe -m pytest backend/tests -q                  # 32 passed（新增 2 个）
.venv/Scripts/python.exe scripts/check_route_contract.py             # 664 组合，0 不匹配 / 0 重复
.venv/Scripts/python.exe scripts/check_api_contract.py               # [PASS] 0 缺口
.venv/Scripts/python.exe scripts/check_permission_integrity.py       # 全部检查通过
.venv/Scripts/python.exe scripts/audit_permissions.py --out ...       # scoped=283, jwt_only=26
全量 GET 路由动态探测（317 个）                                       # 0 个 5xx
cd vue-frontend && npm run build                                     # 构建成功
```

### 7.7 第三轮新增/变更文件

| 文件 | 变更 |
|---|---|
| `backend/utils/system_metrics.py` | 新建：非阻塞 CPU 采样 + 1 秒缓存 |
| `backend/api/monitoring.py` | 改用非阻塞 CPU 采样；按 ORM 元数据过滤统计表 |
| `backend/api/performance.py` | 改用非阻塞 CPU 采样；4 处管理员判定统一 |
| `backend/utils/db_maintenance.py` | 补充 9 项高频查询索引定义 |
| `scripts/audit_permissions.py` | 识别 app 层资源守卫 |
| `vue-frontend/src/services/api.js` | Blob 错误响应解析 |
| `backend/api/projects.py.bak` | 删除备份残留 |
| `backend/tests/test_regressions_audit.py` | 追加监控耗时与索引定义 2 个回归测试（共 11 个） |
