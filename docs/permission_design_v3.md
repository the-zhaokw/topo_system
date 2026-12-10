# 权限设计 v3：职位只设「权限码 × 数据范围」，不设身份

> 输入：截图里的 20 个职位 / 10 个部门 + 前两轮的 Principal & Route Policy 方案
> 现状：**19 个职位**（「经理」重复条目已删除）、10 个部门
> 基线：`backend/instance/topo_system.db`（2026-12-10 19:36 实测）、`backend/models/permissions.py`（206 码）
> 配套脚本：`scripts/seed_position_permissions.py`（默认 dry-run）

---

## 0. 一句话结论

你的分层思路是对的，但**不能按"先取消 is_admin、再配权限"的顺序落地** —— 现在 `系统管理员` 的 `permissions` 是字符串 `'all'`，`json.loads` 直接抛异常被 `except: pass` 吞掉，它今天就靠 `is_admin=1` 短路活着。一旦先把它改成 0，它就变成零权限账号。

正确顺序是：**先写权限码（含 scope），一次性压掉 is_admin，再改代码去掉身份短路**。这三步必须由同一个迁移完成，中间不能留空窗。

---

## 1. 先纠正五处：你的方案与系统实际的偏差

| 你的写法 | 系统实际 | 后果 | 修正 |
|---|---|---|---|
| `software:*`、`test:*` 通配 | **没有通配语法**，只有 `域:动作` 精确码；也不存在 `software` 域 | 配上去 `json.loads` 能存，但 `check_permission` 永远命中不了 | 软件部经理的业务面 = `project / requirement / bug / test / code` 五个域展开 |
| `module:todo:view` | 模块码是 `module:todo`，细分码是 `todo:view`，两者不同层 | 拼错就静默失效 | 模块写 `module:xxx`，按钮写 `域:动作` |
| `user:profile:edit` | 不存在。个人资料走 `/auth/profile`，无权限码，任何登录用户可改自己 | 配上无害但也无用 | 删掉 |
| L4 统一 `SELF` | 工程师改 bug 必须能看到**同项目**全部缺陷，SELF 会让他只看到自己提的 | 现场无法协作，一定被业务推翻 | **按动作分范围**：`bug:view@PROJECT` + `bug:edit@ASSIGNED`（见 §3） |
| 「软件部/测试部/项目经理不能勾 is_admin」 | 实际勾了的是 **9 个**：项目经理、人事经理、软件部经理、测试部经理、FPGA经理、总经理、副总经理、部门经理、经理 | 少改一个就漏一个全域越权 | 白名单只留 `超级管理员`、`系统管理员` |

补一条你没提到但更严重的：**董事长 `is_admin=0` 且 `permissions=[]`** —— 他既没有身份也没有能力，登录后连项目列表都打不开。"身份"和"能力"现在完全脱钩，说明这套字段从来没被当作权限用，只是随手勾的。

---

## 2. 数据体检（19 个职位 / 10 个部门的真实状态）

### 2.1 职位表

| id | 职位 | is_admin | is_manager | permissions 实际内容 | 解析结果 |
|---|---|---|---|---|---|
| 13 | 超级管理员 | 1 | 0 | `[]` | 0 条（靠 is_super_admin） |
| 22 | 系统管理员 | 1 | 0 | **`all`** | **0 条**（json 抛异常被吞，靠 is_admin 短路） |
| 19 | 总经理 | **1** | 1 | `[]` | 0 条 |
| 21 | 副总经理 | **1** | 1 | `[]` | 0 条 |
| 20 | 董事长 | 0 | 0 | `[]` | 0 条 |
| 9 | 软件部经理 | **1** | 1 | `[]` | 0 条 |
| 10 | 测试部经理 | **1** | 1 | `[]` | 0 条 |
| 11 | FPGA经理 | **1** | 1 | `[]` | 0 条 |
| 6 | 人事经理 | **1** | 1 | `[]` | 0 条 |
| 24 | 部门经理 | **1** | 1 | **双重编码字符串** `"[\"user:view\", …]"` | 20 条，但 `json.loads` 返回 **str** → 走 `in` 子串匹配，`project:view` 会误命中 `project:view_statistics` |
| 2 | 项目经理 | **1** | 1 | `[]` | 0 条 |
| 7/8 | 高级软件/测试工程师 | 0 | 0 | `[]` | 0 条 |
| 3/4/12 | 软件/测试/FPGA工程师 | 0 | 0 | `[]` | 0 条 |
| 16 | 人事专员 | 0 | 0 | 11 条正常 JSON | 11 条 |
| 5 | 市场专员 | 0 | 0 | `[]` | 0 条 |
| 15 | 普通用户 | 0 | 0 | 8 条正常 JSON | 8 条 |

**结论：19 个职位里 14 个是空权限，真正有权限码的只有 3 个（人事专员、普通用户、部门经理——后者还是坏的）。今天所有人能干活，全靠 `is_admin=1` 短路。**

### 2.2 三个数据陷阱

1. **`is_admin=1` 有 10 个职位**（含已删的「经理」）。`is_system_admin()` 命中即全域放行，所以软件部经理 lisi 能看全部项目、能改 admin 的评论。
2. **`permissions` 三种格式混存**：正常数组 / `'all'` / 双重编码。`check_permission` 里 `try: json.loads(...) except: pass` 把后两种全部静默降级为空 —— **没有报错、没有日志**。
3. **`users.position` 和 `users.department` 都是字符串**，靠 `Position.name` / `Department.name` 精确匹配。**职位或部门改名，所有权限和范围立刻断掉**。这是 Scope=DEPT 落地的最大隐患。
4. **启动流程会重置职位身份**（落地时才发现的致命项）：`init_db()` 的"数据库迁移检查"里有两条逻辑——
   - 按 users.position 补建缺失职位时，用 `is_admin = any(admin_name in 职位名)`，即**名字里含"经理"就自动 is_admin=True**
   - 随后还有一段"职位权限修复"，对**已有职位**逐个比对并按同一规则 `UPDATE positions SET is_admin=...`

   这意味着任何手工把经理改成 `is_admin=0` 的操作，都会在**下次后端启动时被打回 1**。同一段代码还会插入一条 `permissions='all'` 的「经理」职位（id=25），并把 `'[]'` 二次 `json.dumps` 成 `'"[]"'`——双重编码的源头就在这里。三处均已修复。

### 2.3 66 个幽灵用户

`users` 表 60+ 个 `dt_*` 同步账号：`position=''`、`department=''`、`role='user'`、`accessible_modules=NULL`。

- `get_accessible_modules()` 看到 NULL → 返回**默认 12 个模块**
- `check_permission()` 无职位 → **全部 False**
- 于是他们唯一能调的，就是那 340 个"仅 JWT"的接口 —— **包括缺陷列表全库读取**

这批人比在职员工更危险，因为没人会想到给他们配权限。**任何方案都必须先给他们定兜底口径**（见 §4.5）。

### 2.4 role 已与 position 脱钩

| 用户 | position | role | 矛盾 |
|---|---|---|---|
| zhangsan | 项目经理 | `department_manager` | 职位与角色不一致 |
| lisi | 软件部经理 | `project_manager` | 同上 |
| division_leader | 软件工程师 | `division_leader` | role 是"部门负责人"，职位是工程师 |
| zhiliang | 市场专员（质量保障部） | `test_engineer` | 职位、部门、角色三者互不匹配 |

**`users.role` 必须冻结为只读**，不再参与任何鉴权。前两轮方案里这一点是对的，本轮执行时一并落实。

---

## 3. 模型：Position = Grants(code, scope)，没有 identity

### 3.1 表结构变更

```sql
ALTER TABLE positions ADD COLUMN scope VARCHAR(16) NOT NULL DEFAULT 'SELF';
-- 取值：ALL / DEPT / PROJECT / ASSIGNED / SELF
```

`permissions` 字段语义重定义为 **grant 列表**，元素两种写法：

```jsonc
[
  "bug:view",            // 用职位默认 scope
  "bug:edit@ASSIGNED",   // 显式覆盖该条授权的数据范围
  "bug:view@PROJECT"
]
```

向后兼容：纯数组（无 `@`）继续按 `positions.scope` 解释，现有数据不用全量重写也能跑。

### 3.2 为什么必须是 `code@scope`，而不是"一个职位一个 scope"

这是你这版方案最需要修正的一点。

「软件工程师」的真实需求是：

| 动作 | 需要范围 | 理由 |
|---|---|---|
| `bug:view` | **PROJECT** | 要看到同项目别人提的缺陷才能协作 |
| `bug:create` | PROJECT | 在自己项目里提单 |
| `bug:edit` | **ASSIGNED** | 只能改派给自己的 |
| `bug:resolve` | ASSIGNED | 同上 |
| `bug:delete` | —— | 不给 |

如果只给职位一个 `SELF`，他就只能看到自己提的缺陷，改不了别人指派给他的（因为 `created_by != self`）；如果给 `PROJECT`，他就能改全项目的缺陷。**两种极端都错，只有按动作拆范围才对。**

所以：`positions.scope` 是**默认值 / 上限**，`code@scope` 是**精确授权**。`code@scope` 的 scope 不得宽于职位默认 scope（迁移时校验，防越权配置）。

### 3.3 Scope 五级语义与降级链

| scope | 过滤条件 | 典型职位 |
|---|---|---|
| `ALL` | 不过滤 | 董事长、总经理、系统管理员 |
| `DEPT` | `resource.department == user.department` | 各部门经理、人事专员 |
| `PROJECT` | `resource.project_id ∈ {我是成员/owner/manager}` | 项目经理、工程师（读） |
| `ASSIGNED` | `resource.assignee_id == me` ∨ `SELF` | 工程师（改） |
| `SELF` | `resource.created_by == me` ∨ `resource.user_id == me` | 自助类动作 |

**降级链**（`decide` 返回有效范围）：

```
effective = min(grant.scope, resource_scope_capability)
```

- `resource_scope_capability` 由资源本身决定：知识库文章没有 `project_id` → `PROJECT` 自动降为 `ALL`（公开）或 `SELF`（私有）
- 无法判定归属的资源 → **降级为 SELF，而不是 ALL**（宁可少给，不可多给）

### 3.4 职位不再产生身份

```python
def is_platform_admin(u):          # 唯一身份函数
    return bool(u.is_super_admin or u.is_admin)     # 只看 users 表，不看职位

def build_position_grants(u):      # 职位 → 授权，不再短路
    p = u.get_position_info()
    if not p: return []            # 无职位 → 零授权（含 66 个 dt_ 用户）
    return parse_grants(p.permissions, default_scope=p.scope)
```

`position.is_admin` 字段保留但**停止读取**，迁移脚本把它统一置 0，并在管理页隐藏该开关（防止再被勾回去）。

---

## 4. 19 个职位的配置矩阵

> 完整权限码清单见 `scripts/seed_position_permissions.py` 的 `POSITION_PLANS`，均已对照 `PermissionCodes` 校验存在性。
> **禁止项**对所有职位一律生效：`system:admin`、`system:config`、`module_perm:*`、`template:*`、`settings:*`、`user:delete`（仅系统管理员）。

### 4.1 总览

| 梯队 | 职位 | scope | is_admin | 码数 | 模块 | 一句话 |
|---|---|---|---|---|---|---|
| **L0** | 超级管理员 | ALL | **1** | 0 | 17 | 唯一豁免，靠 `is_super_admin` |
| **L1** | 系统管理员 | ALL | **1** | 0 | 17 | 运维专属，不含业务写 |
| L1 | 董事长 | ALL | 0 | 33 | 17 | 全局只读，不审批 |
| L1 | 总经理 | ALL | 0 | 38 | 17 | 全局只读 + 三类审批 |
| L1 | 副总经理 | ALL | 0 | 38 | 17 | 同上 |
| **L2** | 软件部经理 | DEPT | 0 | 47 | 12 | 研发域全流程 |
| L2 | 测试部经理 | DEPT | 0 | 45 | 12 | 测试域全流程 |
| L2 | FPGA经理 | DEPT | 0 | 48 | 12 | 同软件部 + `code:submit` |
| L2 | 人事经理 | DEPT | 0 | 22 | 9 | 人事域全流程 |
| L2 | 部门经理 | DEPT | 0 | 22 | 12 | 通用部门管理 |
| **L3** | 项目经理 | PROJECT | 0 | 71 | 12 | 项目内全流程，无 `project:delete` |
| **L4a** | 高级软件工程师 | PROJECT | 0 | 44 | 12 | 缺陷闭环 + 代码提交 |
| L4a | 高级测试工程师 | PROJECT | 0 | 40 | 12 | 用例/执行全流程 |
| **L4b** | 软件工程师 | SELF | 0 | 37 | 11 | 读项目、写本人/指派 |
| L4b | 测试工程师 | SELF | 0 | 35 | 11 | 执行测试、提交结果 |
| L4b | FPGA工程师 | SELF | 0 | 38 | 11 | 同软件 + `code:submit` |
| L4b | 人事专员 | DEPT | 0 | 30 | 8 | 考勤 + 员工信息 |
| L4b | 市场专员 | SELF | 0 | 25 | 9 | 合同自建自改、物料只读 |
| **L4c** | 普通用户 | SELF | 0 | 15 | 8 | 最小可用集 / 兜底口径 |

> **职位总数已收敛为 19 个**：
> - 「经理」(id=23) 于 19:21 人工删除；
> - 「经理」(id=25) 是 `init_db()` 按名称推断身份时**自动重建**的重复条目，已于 19:35 再次删除，并同步移除了 `default_positions` 与种子脚本中的对应条目，启动流程不会再生成。
>
> 两者与「部门经理」完全重复，删除后配置只在「部门经理」一处维护，避免同名职位权限分叉。

### 4.2 L1 高管：只读 + 审批，不给 :edit / :delete

```jsonc
// 董事长（33 条，纯只读）
"project:view@ALL", "project:view_statistics@ALL", "project:export@ALL",
"requirement:view@ALL", "bug:view@ALL", "bug:view_statistics@ALL",
"test:view@ALL", "test:view_report@ALL",
"risk:view@ALL", "contract:view@ALL", "contract:view_finance@ALL",
"material:view@ALL", "attendance:view@ALL", "attendance:report@ALL",
"statistics:view@ALL", "audit:view@ALL", "data:export@ALL", …
```

```jsonc
// 总经理 / 副总经理 = 上面 + 4 条审批
"contract:approve@ALL",
"attendance:leave_approve@ALL",
"attendance:overtime_approve@ALL",
"attendance:exception_approve@ALL"
```

**刻意不给**：`project:edit`、`bug:edit`、`user:*`。高管要改数据必须走业务流程，不能直接改库。

### 4.3 L2 中层：DEPT 内全流程，跨域只读

以软件部经理为例（47 条）：

```jsonc
// 项目：可建可改，不可删
"project:view@DEPT", "project:create@DEPT", "project:edit@DEPT",
"project:assign_member@DEPT", "project:view_statistics@DEPT", "project:export@DEPT",

// 需求：文档全流程
"requirement:doc_create@DEPT", "requirement:doc_edit@DEPT", "requirement:doc_review@DEPT",
"requirement:item_create@DEPT", "requirement:item_edit@DEPT", "requirement:view_matrix@DEPT",

// 缺陷：可派单、可关闭，不可删
"bug:view@DEPT", "bug:create@DEPT", "bug:edit@DEPT", "bug:assign@DEPT",
"bug:resolve@DEPT", "bug:close@DEPT", "bug:reopen@DEPT", "bug:view_statistics@DEPT",

// 测试：只读 + 建套件
"test:view@DEPT", "test:suite_create@DEPT", "test:case_create@DEPT", "test:view_report@DEPT",

// 团队管理
"task:assign@DEPT", "worklog:review@DEPT",
"attendance:leave_approve@DEPT", "attendance:overtime_approve@DEPT",
"knowledge:article_review@DEPT"
```

**刻意不给**：`project:delete`（删项目归系统管理员）、`bug:delete`、`user:*`、`system:*`、`module_perm:*`。

> 这里和你的方案有一处不同：你写"本模块的业务全流程 create/edit/delete/approve"。我把 `:delete` 拿掉了 —— 项目/缺陷的删除属于不可逆动作，经理层保留 `close`（可追溯）就够了，删除权收归系统管理员。

### 4.4 L3 项目经理：PROJECT 内全流程

71 条，覆盖 `project / requirement / bug / test / risk / task / worklog / attendance(审批) / knowledge`。

```jsonc
"project:create@SELF",                       // 只能建，不能删
"project:edit@PROJECT", "project:assign_member@PROJECT",
"project:remove_member@PROJECT", "project:manage_settings@PROJECT",
"requirement:*@PROJECT", "bug:*@PROJECT", "test:*@PROJECT", "risk:*@PROJECT",
"task:assign@PROJECT", "worklog:review@PROJECT", "attendance:leave_approve@PROJECT"
```

**关键**：`PROJECT` 范围的判定是 `owner_id = me ∨ manager_id = me ∨ me ∈ ProjectMember` —— 与今天刚收紧的 `_can_view_all_projects` 完全同源，不再经过 `is_system_admin`。

### 4.5 L4 基层：读 PROJECT、写 ASSIGNED/SELF

软件工程师（37 条）：

```jsonc
// 读：项目内全部
"project:view@PROJECT", "requirement:view@PROJECT", "bug:view@PROJECT",
"test:view@PROJECT", "risk:view@PROJECT", "task:view@PROJECT",

// 写：仅本人或指派给自己
"bug:create@PROJECT",          // 提单
"bug:edit@ASSIGNED",           // 只能改派给自己的
"bug:resolve@ASSIGNED",
"bug:comment@PROJECT",         // 评论不限
"requirement:doc_edit@SELF",   // 只能改自己写的文档
"worklog:create@SELF", "task:update_status@ASSIGNED",

// 自助
"attendance:clock_in@SELF", "attendance:leave_apply@SELF",
"todo:handle@SELF", "plan:task_create@SELF"
```

**刻意不给**：`bug:delete`、`bug:assign`（派单归经理）、`bug:close`（关闭归经理/高级）、`project:edit`。

> 与你的方案差异：你把 L4 整体设为 `SELF`。实测这样工程师连指派给自己的 bug 都打不开（`created_by` 不是他）。必须用 `@PROJECT` 读 + `@ASSIGNED` 写。

### 4.6 兜底：无职位用户（含 66 个 dt_* 账号）

`build_position_grants()` 对 `position=''` 返回 `[]`。同时在 `get_accessible_modules()` 里加一条：

```python
if not self.position:                      # 无职位 → 最小模块，不是默认 12
    return ["module:dashboard", "module:todo", "module:plan", "module:knowledge"]
```

并给这批账号显式写 `accessible_modules`（不要留 NULL），避免它们继续落在"默认 12 模块 + 340 个仅 JWT 接口"的敞口里。若要让他们能提缺陷，再按「普通用户」口径单独下发（15 条码 + 8 模块）。

---

## 5. 落地：一个迁移完成三件事

```bash
# 1) 加 scope 列
sqlite3 backend/instance/topo_system.db \
  "ALTER TABLE positions ADD COLUMN scope VARCHAR(16) NOT NULL DEFAULT 'SELF';"

# 2) dry-run 看差异（不写库）
python scripts/seed_position_permissions.py

# 3) 执行（自动备份 -> 一次性写入 permissions + is_admin + is_manager）
python scripts/seed_position_permissions.py --apply
```

脚本做四件事：

1. 按矩阵写入 19 个职位的 `permissions`（统一 JSON 数组 + `code@scope`）与 `scope`
2. 把 9 个不该有身份的职位 `is_admin` 压到 0（白名单只剩超级管理员/系统管理员）
3. 修复脏数据：`'all'` → 显式空 + 依赖身份短路；双重编码 → 还原 20 条
4. 打印 `is_admin=1` 的职位清单与 66 个幽灵用户的统计

**顺序要求**：脚本必须在改代码**之前**跑完。因为它同时写入 `permissions` 和 `is_admin`，不会出现"身份没了、权限也没了"的空窗。之后再改 `is_system_admin` 的调用点，才安全。

### 验收断言（建议做成启动自检）

```python
# 1) 身份白名单
assert {p.name for p in Position.query.filter_by(is_admin=True)} <= {"超级管理员", "系统管理员"}

# 2) 权限码合法性（防拼错静默失效）
for p in Position.query.all():
    for code, scope in parse_grants(p.permissions, p.scope):
        assert code in ALL_CODES, f"{p.name}: 未知权限码 {code}"
        assert SCOPE_ORDER[scope] >= SCOPE_ORDER[p.scope], f"{p.name}: {code} 范围超出职位上限"

# 3) 格式合法性（防 'all' / 双重编码）
assert isinstance(json.loads(p.permissions), list), f"{p.name}: permissions 必须是数组"

# 4) 越权用例
#    lisi(软件部经理) /auth/me 的 is_system_admin == False
#    lisi 可见项目 == 2（NSM, IPRAN）
#    tester1 调 bugs.get_bugs 只返回其项目缺陷
#    developer2 调 tests.* 写接口 → 403
```

---

## 6. 与 Route Policy 的衔接（前两轮方案不变，只补一处）

第三轮方案里 `build_position_grants()` 的来源，现在明确了：**就是本文件的 `positions.permissions × scope`**。

```
positions(19) ──parse──> Grants[(code, scope)] ──decide──> 有效 scope ──> apply_scope(query)
```

新增一条约束：**`ROUTE_POLICY` 里声明的 scope 是上限，职位 grant 不能突破它。**

```python
Policy(perm='bug:view', scope=Scope.PROJECT)     # 路由层面最高只允许 PROJECT
# 即使职位配了 "bug:view@ALL"，实际有效范围仍是 PROJECT
```

这条能防止"配置层越权"—— 有人把某个职位的 `bug:view` 改成 `@ALL`，接口层仍然只返回项目内数据。**配置错误不应等于数据泄露。**

---

## 7. 风险清单

| 风险 | 影响 | 缓解 |
|---|---|---|
| `users.department` / `users.position` 是字符串 | 改名即断权限 | 迁移中加 `department_id` / `position_id` 外键（P2），短期在部门/职位改名接口里做级联更新 |
| 10 个职位今天靠 `is_admin` 短路，实际权限码是空的 | 压掉 is_admin 后若 permissions 没写进去，全员失能 | 脚本单事务完成两件事；先 dry-run 核对条数 |
| 66 个 dt_ 用户无人负责 | 长期敞口 | 显式下发最小模块；或加"账号来源"字段区分同步账号 |
| 项目经理 71 条码偏多 | 与"20–30 条"目标不符 | 其中 40 条是 `:view`，读权限不构成写风险；若要压缩，需先支持 `域:*` 通配语法 |
| 高管 `@ALL` 只读 | 能看到全公司合同金额 | `contract:view_finance` 是否给董事长单独确认 |

---

## 8. 需要你确认的三件事

1. **删除权收归系统管理员**：`project:delete` / `bug:delete` 不给经理层（用 `close` 替代），是否接受？
2. **董事长是否看合同金额**：`contract:view_finance@ALL` 默认给了，要不要去掉？
3. **66 个 dt_ 账号**：是"外部同步账号，只该看自己参与的项目"，还是"根本不该能登录"？
