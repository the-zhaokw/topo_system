# TOPO 系统物料管理全面完善方案（通信网络设备行业版 v2.0）

| 项目 | 内容 |
|---|---|
| 文档版本 | v2.0（2026-12-25） |
| 代码基线 | `TOPO系统v1.0开发`（提交 `aa2ed92`） |
| 关联文档 | `docs/database_schema.md` §13、`docs/USER_GUIDE.md` §物料管理、`docs/mysql_migration_plan.md`、`docs/permission_design_v4.md` |
| 适用范围 | 通信网络设备制造企业的研发、采购、仓储、生产、质量、销售、售后与财务核算 |
| 目标 | 在**不推翻现有 28 张物料表与 12 个权限码**的前提下，补齐从主数据到报废处置的全链路闭环，统一术语与数据口径，细化到字段、状态、规则、角色、页面、接口，可直接排期实施 |

---

## 目录

1. [现状基线与缺口清单](#1-现状基线与缺口清单)
2. [统一术语与数据口径](#2-统一术语与数据口径)
3. [总体业务架构与流程闭环](#3-总体业务架构与流程闭环)
4. [模块一：物料分类与编码体系](#4-模块一物料分类与编码体系)
5. [模块二：物料主数据与规格参数](#5-模块二物料主数据与规格参数)
6. [模块三：版本、替代与物料关系](#6-模块三版本替代与物料关系)
7. [模块四：BOM 关联与多版本管理](#7-模块四bom-关联与多版本管理)
8. [模块五：供应商与采购信息](#8-模块五供应商与采购信息)
9. [模块六：仓储、库位与库存台账](#9-模块六仓储库位与库存台账)
10. [模块七：入库 / 领用 / 出库 / 退料 / 调拨 / 盘点 / 报废](#10-模块七入库--领用--出库--退料--调拨--盘点--报废)
11. [模块八：批次与序列号全链路追溯](#11-模块八批次与序列号全链路追溯)
12. [模块九：质检与不合格品处理](#12-模块九质检与不合格品处理)
13. [模块十：库存预警与通知闭环](#13-模块十库存预警与通知闭环)
14. [模块十一：审批流引擎](#14-模块十一审批流引擎)
15. [模块十二：角色权限与职责分离](#15-模块十二角色权限与职责分离)
16. [模块十三：报表统计与看板](#16-模块十三报表统计与看板)
17. [模块十四：数据校验、异常处理与审计日志](#17-模块十四数据校验异常处理与审计日志)
18. [落地实施路线与改造清单](#18-落地实施路线与改造清单)
19. [附录：接口总表与状态字典](#19-附录接口总表与状态字典)

---

## 1. 现状基线与缺口清单

### 1.1 现有资产盘点

系统当前存在**两代并存**的物料代码与表结构，共用 `/api/materials` 前缀和同一套权限码：

| 分类 | 表/模块 | 关键内容 | 现状数据量 |
|---|---|---|---|
| 基础主数据 | `material_categories`、`materials`、`warehouses`、`locations` | 分类树、物料主数据、仓库、库位 | 5 / 3 / 2 / 0 |
| 基础库存 | `inventories`、`inventory_transactions`、`serial_numbers`、`material_relationships` | 库存余额、出入库流水、序列号、物料关系 | 0 / 0 / 0 / 0 |
| 基础盘点 | `inventory_checks`、`inventory_check_details` | 盘点单头/明细 | 1 / 0 |
| ERP 主数据 | `erp_measurement_units`、`erp_unit_conversions`、`erp_suppliers`、`erp_supplier_materials` | 计量单位、换算、供应商、供货价格清单 | 全 0 |
| ERP 采购 | `erp_purchase_requisitions`/`_items`、`erp_purchase_orders`/`_items`、`erp_goods_receipts`/`_items` | 采购申请、采购订单、采购收货 | 1 / 1 / 0 |
| ERP 销售 | `erp_sales_orders`/`_items`、`erp_delivery_notes`/`_items` | 销售订单、发货单 | 1 / 1 / 0 |
| ERP 库存扩展 | `erp_material_batches`、`erp_stock_reservations`、`erp_material_boms`/`_items` | 批次效期、库存预留、BOM | 全 0 |

- **代码位置**：`backend/enhanced_app.py:1862-2240`（基础模型）、`backend/models/materials_erp.py`（ERP 模型）、`backend/api/materials.py`（基础 API，17 个 Resource + 5 个路由）、`backend/api/materials_erp.py`（ERP API，29 个 Resource）、`vue-frontend/src/router/index.js:570-705`（21 个页面路由）、`vue-frontend/src/services/materials.js`。
- **权限码（12 个）**：`material:view`、`material:category_manage`、`material:create`、`material:edit`、`material:delete`、`material:inventory_view`、`material:inventory_edit`、`material:warehouse_manage`、`material:serial_manage`、`material:import`、`material:export`、`material:view_reports`，定义于 `backend/models/permissions.py:170-181`。
- **已具备能力**：分类树 CRUD、物料 Excel 导入导出、仓库/库位、库存查询、通用 `in/out/transfer` 过账、序列号增删查与伪溯源、物料关系、全盘/循环盘点录入、低库存/超储/呆滞预警、采购申请→采购订单→采购收货→库存/批次同步、销售订单→审批预留→发货→释放预留、ERP 工作台与采购/销售/ABC/库龄报表。

### 1.2 代码级一致性缺陷（实施前必须修正）

| 编号 | 位置 | 问题 | 修正要求 |
|---|---|---|---|
| D-01 | `api/materials.py` `InventoryAlertResource.get()`（约 2544 行） | 查询列是 `Material.code`，序列化却取 `row.material_code`，触发 `AttributeError` | 列别名改为 `Material.code.label('material_code')`，或序列化改取 `row.code` |
| D-02 | `api/materials.py` `InventoryTransactionResource.delete()` | 允许物理删除已过账流水，破坏账实一致与审计追溯 | 禁止删除，改为红字冲销单（§17.3） |
| D-03 | `api/materials.py` 与 `api/materials_erp.py` | 两套过账逻辑并存：前者直接改 `inventories`，后者 `_post_stock()` 按预留重算可用量；前者入库未更新 `total_cost`、出库未更新 `total_cost` | 统一收敛至 §9.3 的唯一过账服务 `post_stock()`，旧接口改造为调用同一服务 |
| D-04 | `api/materials.py` `_process_inbound_transaction` | 入库不校验批次/效期/质检状态，不写批次表 | 入库统一经收货/质检放行并联动批次与 SN |
| D-05 | `api/materials.py` `InventoryCheckResource.put()` | `completed` 仅改状态，不生成库存调整流水，账实永远不一致 | 差异审批通过后生成盘盈/盘亏调整单并过账（§10.6） |
| D-06 | `api/materials.py` `MaterialRelationshipResource.post()` | 去重只按 `source_material_id + target_material_id`，忽略 `relationship_type` | 唯一键改为 `(source, target, relationship_type, effective_from)` |
| D-07 | `models/materials_erp.py` `MaterialBatch` | 同物料/批号/仓库/库位无数据库唯一约束；无质检状态与冻结标志 | 加唯一约束与 `qc_status/lock_status` 字段 |
| D-08 | `api/materials.py` `SerialNumberTraceResource` | 用「同物料全部交易」冒充序列号轨迹，非单件精准追溯 | 新增 `erp_sn_events` 事件表，按 SN 精确串联（§11.3） |
| D-09 | 全模块 | 无请求幂等键、无乐观锁、无统一错误码、物料模块几乎未调用 `log_action()` | 按 §17 统一补齐 |

### 1.3 需求覆盖缺口矩阵

| 用户要求模块 | 现状 | 补齐策略 |
|---|---|---|
| 物料主数据 | 基础字段齐，缺生命周期/生效/变更/合规 | 扩展 `materials` 合规与生命周期字段 + 新建 `erp_material_versions`，结构化合规属性写入 `erp_spec_values` |
| 分类编码 | 仅树结构，无编码规范与属性模板 | 增加编码规则、排序、停用、分类参数模板绑定 |
| 规格参数 | 单字段 `spec` 字符串 | 新建 `erp_spec_templates`、`erp_spec_values`（结构化参数 + 公差 + 检验方法） |
| 版本与替代关系 | 无版本管理，关系表语义弱 | 新建 `erp_material_versions`、`erp_material_substitutes` |
| BOM 关联 | 有单层 BOM，无版本生效/ECN/替代组/多层展开 | 扩展 `erp_material_boms`/`_items`，新增 BOM 变更与齐套计算 |
| 供应商与采购信息 | 有供货清单/PR/PO/GR，无准入资质/阶梯价/变更/交期/对账 | 新建资质、价格阶梯、订单变更、收货质检联动 |
| 入库 | 仅收货入库与通用 `in` | 统一入库单类型（采购/生产/退料/盘盈/样品/调拨入） |
| 领用 | **缺失** | 新建领料单（生产/研发/项目/售后/超领补料） |
| 出库 | 仅销售发货与通用 `out` | 统一出库单类型与 FEFO/批次/SN 拣配规则 |
| 退料 | **缺失** | 新建退料单（生产退料/领用退回/客户退货），良品/不良分流 |
| 调拨 | API 拆成 out+in 两条流水，无单头与在途 | 新建调拨单，支持调出→在途→签收→差异 |
| 盘点 | 有录入，无差异审批与库存调整，无复盘/冻结 | 补齐冻结、盲盘、复盘、差异审批、调整过账 |
| 报废 | **缺失** | 新建报废申请、技术鉴定、审批、处置、核销闭环 |
| 批次与序列号追溯 | 有基础表，无绑定与全链事件 | 新建 SN 事件/绑定表，实现正反向追溯与召回 |
| 质检与不合格处理 | **缺失** | 新建 IQC/IPQC/OQC 检验单与不合格品 MRB 处置 |
| 库存预警 | 有 3 类预警，无规则配置/分级/消警闭环 | 新建规则表与预警实例表，接入通知中心 |
| 审批流 | 仅单步 approve/reject | 新建通用审批实例/步骤，按金额与风险分级 |
| 角色权限 | 12 码、无行级范围、无职责分离 | 扩展权限码 + RACI + 仓储/质检/审批职责分离 |
| 报表统计 | 有库存/收发存/ABC/库龄/采购/销售 | 补齐齐套率、质量、追溯、预警闭环、盘点差异、报废、供应商绩效 |
| 数据校验/异常处理/审计 | 散落且弱 | 统一校验规则库、错误码、冲销机制、审计事件清单 |

> **阅读说明**：模块一至模块十四按同一结构展开——「字段口径 → 状态流转 → 业务规则（R-xx）→ 角色职责 / 页面需求 / 接口需求」，其中「角色 / 页面 / 接口」小节即对应角色职责、页面需求与接口需求；通用校验、异常与审计统一收敛于 §17。

---

## 2. 统一术语与数据口径

### 2.1 统一术语表

| 术语 | 英文/代码 | 定义与边界 |
|---|---|---|
| 物料 | Material | 通信网络设备产业链中可独立管理、可计价或可追溯的实体与授权，含整机、单板、光模块、芯片/FPGA、电源、结构件、线缆、连接器、包材、辅料、工装治具、软件授权/固件 |
| 物料编码 | `material.code` | 全局唯一、终身不变的业务主键；版本升级不换码，仅新增版本记录 |
| 物料版本 | `MaterialVersion` | 同一物料编码下的技术状态迭代，由 ECN/ECR 驱动，含生效日期与替代关系 |
| 规格参数 | `SpecValue` | 按分类模板结构化的技术属性（如工作波长、速率、接口类型、公差、测试条件），与自由文本 `materials.spec` 并存，后者作摘要展示 |
| 替代料 | Substitute | 在特定条件下可替换主用物料的物料，分完全替代/条件替代/单向替代/双向替代 |
| BOM | Bill of Materials | 成品/半成品与其子件组成关系；`base_qty` 为基准成品数量下子件用量，`loss_rate` 为损耗率 |
| 齐套 | Kitting | 按 BOM 与工单/项目需求核算全部子件可用量是否满足成套生产 |
| 仓库 / 库位 | Warehouse / Location | 仓库为物理或逻辑存储组织；库位为仓库内最小定位单元，必须归属一个仓库 |
| 存储区类型 | `location.type` | `qualified` 合格区、`inspection` 待检区、`quarantine` 隔离区、`nonconforming` 不良品区、`return` 退货区、`scrap` 报废区、`slow_moving` 呆滞区、`vmi` 寄售区 |
| 批次 | Batch | 同供应商、同生产批号、同到货批次的质量与效期追溯单元，用于元器件/辅料/线缆 |
| 序列号 | Serial Number（SN） | 一物一码的单件标识，用于整机、单板、光模块等需单件保修与追溯的物料 |
| 现有量（账面量） | `on_hand_qty` | `inventories.quantity` 之和，含合格、待检、隔离、冻结等全部实物库存，未扣预留 |
| 锁定量 | `locked_qty` | 有效预留（`erp_stock_reservations.status='active'`）+ 质检冻结 + 盘点冻结之和 |
| 可用量 | `available_qty` | `max(0, on_hand_qty - locked_qty)`，是领料/发货/齐套/预警的唯一判定基准 |
| 在途量 | `in_transit_qty` | 已调出未签收的调拨量 + 已批准未收齐的采购订单量 |
| 质检量 | `inspection_qty` | 位于 `inspection` 库位或 `qc_status='pending'` 的待检库存 |
| 不合格量 | `nonconforming_qty` | 位于 `quarantine`/`nonconforming` 库位、等待 MRB 处置的库存 |
| 移动加权平均成本 | `moving_avg_cost` | 每次入库按 `(原数量×原单价 + 入库数量×入库单价)/(原数量+入库数量)` 重算；出库按移动加权价结转 |
| 安全库存 | `safety_stock` | 触发低库存预警的下限，按物料+仓库维度比较**可用量** |
| 再订货点 | `reorder_point` | 触发采购申请的建议点，通常 ≥ 安全库存 + 交期日均耗用 |
| 呆滞天数 | `stagnant_days` | 自最近一次**出库/领用**交易至统计日的自然天数（入库/盘点不计入） |
| 批次效期 | `expiry_date` | 临期预警阈值由物料合规属性或规则配置（默认 30/60/90 天三级） |
| ECN / ECR | 工程变更通知/申请 | 驱动物料版本、BOM 版本、替代关系生效的正式变更依据 |
| IQC / IPQC / OQC | 来料/制程/出货检验 | 质检三阶段，本方案重点落地 IQC 与 OQC，IPQC 预留接口 |
| MRB | 物料评审委员会 | 对不合格品作出退货、让步接收、挑选、返工、报废处置的跨部门评审机制 |
| 让步接收 | Concession | 不合格但未影响整机功能，经质量+研发+客户（必要时）书面批准有限量/限期使用 |
| 红字冲销 | Reverse Entry | 已过账单据发现错误时，生成数量/金额相反的单据抵消，禁止物理删除与直接改数 |

### 2.2 数据精度、编码与时区口径

| 项目 | 统一口径 | 与现有代码的一致性 |
|---|---|---|
| 数量 | `Decimal(18,3)`，三位小数归一，四舍五入 `ROUND_HALF_UP` | 沿用 `materials_erp.py:_qty()` |
| 单价 | `Decimal(18,4)`，四位小数 | 沿用 `_price()` |
| 金额 | `Decimal(18,2)`，两位小数 | 沿用 `_money()` |
| 税率 | 百分比数值，`0 ≤ tax_rate < 100`；行金额 = `数量×未税单价×(1+税率/100)` | 沿用 `PurchaseOrderItem.amount` 计算 |
| 时间存储 | 库内统一存储**北京日历 naive DATETIME**（`naive_now()` / `now_china()`），不使用 UTC 偏移 | 沿用项目统一口径，与 `mysql_migration_plan.md` 的 `+08:00` 保持一致 |
| 时间输出 | API 统一 `to_utc_iso()` 输出 ISO 8601；报表按北京自然日/自然月切分 | 沿用 `to_utc_iso()` |
| 单据编号 | `{PREFIX}-{YYYYMMDD}-{0000}`，取当日最大流水 +1；删除单据不复用编号 | 沿用 `_next_no()`；盘点单历史 `CHK{YYYYMMDDHHMMSS}` 兼容保留 |
| 单据前缀 | `PR` 采购申请、`PO` 采购订单、`GR` 收货单、`IQC` 检验单、`NC` 不合格品单、`IN` 入库单、`MR` 领料单、`OUT` 出库单、`RET` 退料单、`TRF` 调拨单、`CHK` 盘点单、`SCR` 报废单、`SO` 销售订单、`DN` 发货单、`ECN` 工程变更 | 新增前缀与现有 `_next_no()` 完全兼容 |
| 分类编码 | `CAT-{大类2位}-{中类2位}-{小类2位}`，如 `CAT-EQ-OP-01`（设备-光模块-10G） | 扩展 `material_categories.code` |
| 物料编码 | `{类别码2位}-{大类2位}-{6位流水}`，示例见 §4.2；**禁用中文、空格、下划线连续符** | 沿用 `materials.code` 唯一约束 |
| 仓库编码 | `WH-{厂区2位}-{类型1位}-{3位流水}`，如 `WH-SZ-M-001`（深圳-主料仓） | 沿用 `warehouses.code` |
| 库位编码 | `{仓库编码}-{区}-{货架}-{层}-{位}`，如 `WH-SZ-M-001-A-03-02-01` | 沿用 `locations.code` |
| 批次号 | 来料沿用供应商批号并前置供应商代码；生产批次 `{工厂}{YYMMDD}{线别}{流水}` | 沿用 `erp_material_batches.batch_no` |
| 序列号 | 全局唯一字符串，按物料序列策略（手工导入/规则生成/供应商提供），不得复用 | 沿用 `serial_numbers.serial_number` 唯一约束 |
| 幂等键 | 所有过账与审批接口支持请求头 `Idempotency-Key`，服务端留存 24h 结果 | 新增 |

### 2.3 统一状态机规范

所有单据遵循一致的生命周期，具体枚举见各模块与附录 B：

```
draft（草稿，可编辑/删除）
  ──submit──▶ pending（待审批，锁定不可编辑）
                 ├─approve──▶ approved / processing（已批准/执行中，可部分执行）
                 │               ├─完成──▶ completed / closed / received / shipped（终态）
                 │               └─部分执行──▶ partial（可继续分批执行）
                 ├─reject──▶ rejected（可修订后重新提交）
                 └─cancel──▶ cancelled（终态，释放预留/冻结）
```

**刚性规则**：终态单据禁止修改、删除、再次过账；状态变更必须写入审计日志与审批轨迹；已过账的库存变更只能通过红字冲销纠正。

---

## 3. 总体业务架构与流程闭环

### 3.1 全链路闭环视图

```
【主数据闭环】
分类/编码规则 → 参数模板 → 物料申请 → 审批 → 编码分配 → 版本发布(ECN)
                                                  ├─▶ 替代关系/物料关系
                                                  └─▶ BOM 版本 → 生效 → 齐套/领料依据

【采购与入库闭环】
库存预警/PR → 审批 → PO → 供应商发货 → 到货登记 → IQC 检验
                                                  ├─合格──▶ GR → 入库过账 → 批次/SN 建档 → 可用库存
                                                  └─不合格─▶ NC/MRB → 退货 | 让步接收 | 挑选 | 返工 | 报废
                                                                └─处置结果回写 IQC/GR/库存

【生产与项目领用闭环】
工单/项目/研发/售后需求 → 齐套校验 → 领料单(MR) → 定额/可用量校验 → 审批
   → FEFO/批次/SN 拣配 → 发料过账 → 成本归集到工单/项目 → 余料退料(RET) → 良品回库/不良隔离

【销售与售后闭环】
SO → 可用量校验 → 审批 → 库存预留 → DN 发货 → SN 出库登记 → 客户签收/保修起算
   └─RMA 退货 → 检测 → 良品入库 | 维修 | 报废

【仓储维护闭环】
调拨：调出 → 在途 → 签收 → 差异处理
盘点：计划 → 冻结/盲盘 → 实盘 → 复盘 → 差异审批 → 盘盈/盘亏过账 → 关闭
报废：申请 → 技术鉴定 → 审批 → 隔离出库 → 残值/处置 → 财务核销 → 归档

【贯穿全链路】
批次/SN 追溯 · 库存预警与通知 · 分级审批 · 权限与职责分离 · 数据校验 · 红字冲销 · 审计日志
```

### 3.2 单据体系总表

| 单据 | 前缀 | 头表（建议） | 是否过账库存 | 上游 | 下游 | 审批 |
|---|---|---|---|---|---|---|
| 采购申请 | `PR` | `erp_purchase_requisitions` | 否 | 预警/工单/项目 | PO | 是 |
| 采购订单 | `PO` | `erp_purchase_orders` | 否 | PR | GR/IQC | 是 |
| 到货/收货单 | `GR` | `erp_goods_receipts` | **是（合格放行后）** | PO | IQC→库存/批次/SN | 是（异常时） |
| 检验单 | `IQC` | `erp_inspections` | 否（冻结/放行） | GR | NC / 放行入库 | 质量判定 |
| 不合格品单 | `NC` | `erp_nonconformities` | 按处置 | IQC/IPQC/OQC | 退货/让步/返工/报废 | MRB |
| 入库单 | `IN` | `erp_stock_documents` | **是（+）** | GR/生产/退料/盘盈/样品 | `inventories` | 按类型 |
| 领料单 | `MR` | `erp_stock_documents` | **是（-）** | 工单/项目/研发/售后 | `inventories`/成本归集 | 是 |
| 出库单 | `OUT` | `erp_stock_documents` | **是（-）** | SO/调拨/报废/售后 | DN/在途 | 是 |
| 退料单 | `RET` | `erp_stock_documents` | **是（+/-）** | 生产/领用/客户退货 | 良品入库/不良隔离 | 是 |
| 调拨单 | `TRF` | `erp_stock_documents` | **是（两段）** | 库存需求 | 在途→调入 | 是 |
| 盘点单 | `CHK` | `inventory_checks` | **是（差异审批后）** | 盘点计划 | 盘盈/盘亏调整单 | 是 |
| 报废单 | `SCR` | `erp_scrap_orders` | **是（-）** | 呆滞/不良/过期 | 残值/核销 | 是（多级） |
| 销售订单 | `SO` | `erp_sales_orders` | 否（生成预留） | 客户 | DN | 是 |
| 发货单 | `DN` | `erp_delivery_notes` | **是（-）** | SO | SN 客户绑定 | 是 |

> **设计取舍**：入库/领用/出库/退料/调拨统一采用 `erp_stock_documents` + `erp_stock_document_items` 单据模型，以 `doc_type` + `biz_type` 区分，所有单据共享状态机、审批、过账、冲销与审计能力；保留现有 `inventory_transactions` 作为不可变流水账。这样既避免每类单据重复建表，又能与既有 `POST /api/materials/transactions` 平滑过渡。

---

## 4. 模块一：物料分类与编码体系

### 4.1 字段口径

**现有表 `material_categories` 扩展**：

| 字段 | 类型 | 必填 | 默认 | 口径与校验 | 现状 |
|---|---|---|---|---|---|
| `id` | INTEGER PK | 是 | — | 自增 | 已有 |
| `code` | VARCHAR(50) UNIQUE | 是 | — | 匹配 `^CAT-[A-Z0-9]{2}(-[A-Z0-9]{2}){0,2}$`；全系统唯一，启用后不可修改 | 已有 |
| `name` | VARCHAR(100) | 是 | — | 同级下唯一 | 已有 |
| `parent_id` | FK→`material_categories.id` | 否 | NULL | 不允许形成环；最多 3 级 | 已有 |
| `level` | INTEGER | 是 | 1 | `= 1 + parent.level`，与树深度强校验 | 已有 |
| `sort_order` | INTEGER | 是 | 0 | 同级展示排序 | **新增** |
| `code_prefix` | VARCHAR(8) | 是 | — | 该分类下物料编码的类别码，如 `EQ`/`BD`/`OP`/`IC` | **新增** |
| `spec_template_id` | FK→`erp_spec_templates.id` | 否 | NULL | 绑定规格参数模板，子类可继承 | **新增** |
| `status` | VARCHAR(20) | 是 | `active` | `active` / `inactive`；有子分类或关联物料时禁止停用 | **新增** |
| `description` | TEXT | 否 | NULL | — | 已有 |
| `created_at`/`updated_at` | DATETIME | 是 | now | — | 已有 |

### 4.2 通信行业推荐分类树与编码示例

| 一级（大类） | 二级（中类） | 三级（小类） | 物料编码示例 | 追溯策略 |
|---|---|---|---|---|
| `EQ` 整机设备 | `SW` 交换机 | `01` 核心/汇聚 | `EQ-SW-000001` | SN 单件 + 批次 |
| `BD` 单板/板卡 | `L2` 二层线卡 | `01` 业务板 | `BD-L2-000012` | SN 单件 + 批次 |
| `OP` 光模块 | `10G` / `100G` | `01` 单模 | `OP-10G-000035` | SN 单件 + 供应商批次 |
| `IC` 芯片器件 | `FP` FPGA | `01` 逻辑芯片 | `IC-FP-000108` | 批次 + 效期/MSL |
| `PW` 电源与散热 | `PS` 电源模块 | `01` 交流模块 | `PW-PS-000021` | 批次 + SN |
| `CB` 线缆连接 | `FC` 光纤跳线 | `01` LC-LC | `CB-FC-000077` | 批次 |
| `ST` 结构件/包材 | `CH` 机箱 | `01` 19英寸 | `ST-CH-000004` | 批次 |
| `AU` 辅料/工装 | `FL` 辅料 | `01` 锡膏/胶水 | `AU-FL-000009` | 批次 + 效期/MSL |
| `SF` 软件授权 | `FW` 固件/License | `01` 授权码 | `SF-FW-000003` | 授权密钥/版本 |

### 4.3 业务规则

- **R-CAT-01**：编码一经启用不可修改；停用分类必须先迁出全部关联物料。
- **R-CAT-02**：分类删除采用逻辑停用；存在子分类或物料时返回 `409 CATEGORY_IN_USE`。
- **R-CAT-03**：新增物料编码由分类 `code_prefix` + 大类码 + 6 位流水自动分配，人工指定须由物料管理员审批且不得与既有编码重名。
- **R-CAT-04**：分类参数模板向下继承，子分类可覆盖但不可删除父级必填参数。

### 4.4 角色 / 页面 / 接口

- **角色**：物料主数据管理员（创建/调整/停用）、研发与工艺（提出分类与编码申请）、系统管理员（权限配置）、全员（只读）。
- **页面**：`/materials/categories` 支持树形展示、拖拽排序、编码规则预览、参数模板绑定、停用校验提示。
- **接口**：`GET/POST /api/materials/categories`、`GET/PUT/DELETE /api/materials/categories/{id}`、`GET /api/materials/categories/{id}/next-code`；权限 `material:category_manage`（写）、`material:view`（读）。

---

## 5. 模块二：物料主数据与规格参数

### 5.1 物料主数据字段口径

**现有表 `materials` 扩展**（保留所有既有字段，不破坏兼容性）：

| 字段 | 类型 | 必填 | 默认 | 口径与校验 |
|---|---|---|---|---|
| `id` | INTEGER PK | 是 | — | 已有 |
| `code` | VARCHAR(100) UNIQUE | 是 | — | 已有，启用后不可改 |
| `name` | VARCHAR(255) | 是 | — | 同一分类下名称去重校验 |
| `spec` | VARCHAR(255) | 否 | NULL | 已有，作为规格摘要；结构化参数以 `erp_spec_values` 为准 |
| `unit` | VARCHAR(20) | 是 | — | 已有，须存在于 `erp_measurement_units.code` |
| `category_id` | FK→`material_categories.id` | 是 | — | 已有，必须为末级分类 |
| `description` | TEXT | 否 | NULL | 已有 |
| `safety_stock` | DECIMAL(18,3) | 是 | 0 | 已有，≥0；按物料+仓库维度预警（仓库维度可由 `erp_stock_alert_rules` 覆盖） |
| `supplier` / `supplier_code` | VARCHAR(255/100) | 否 | NULL | 已有，兼容旧数据；正式采购关系以 `erp_supplier_materials` 为准，禁止与新主数据冲突 |
| `unit_cost` | DECIMAL(18,4) | 是 | 0 | 已有，作为参考成本；库存实际成本以 `inventories.unit_cost` 移动加权价为准 |
| `status` | VARCHAR(20) | 是 | `active` | 已有，扩展为 `draft / pending / active / inactive / discontinued / obsolete` |
| `created_by` / `created_at` / `updated_at` | — | 是 | now | 已有 |
| **新增扩展字段** | | | | |
| `material_type` | VARCHAR(20) | 是 | `component` | `finished_goods` 整机 / `semi_finished` 半成品 / `board` 单板 / `component` 元器件 / `raw` 原料辅料 / `packaging` 包材 / `tooling` 工装治具 / `software` 软件授权 |
| `trace_mode` | VARCHAR(20) | 是 | `batch` | `serial` 单件 / `batch` 批次 / `none` 不追溯 / `both` 批次+SN；决定入库/出库是否强制录入 SN |
| `default_warehouse_id` | FK→`warehouses.id` | 否 | NULL | 默认收发货仓库 |
| `reorder_point` | DECIMAL(18,3) | 否 | NULL | 再订货点，空则取 `safety_stock × 1.2` |
| `max_stock` | DECIMAL(18,3) | 否 | NULL | 最高库存，用于超储预警 |
| `standard_lead_time_days` | INTEGER | 否 | 0 | 标准采购/制造提前期 |
| `shelf_life_days` | INTEGER | 否 | NULL | 保质期天数，入库时推算 `expiry_date` |
| `is_sensitive` | BOOLEAN | 是 | false | 是否温湿度/ESD/MSL 敏感 |
| `revision` | VARCHAR(20) | 是 | `A` | 当前生效版本代号，与 `erp_material_versions` 联动 |
| `effective_from` / `effective_to` | DATETIME | 否 | NULL | 生效/停用时间窗 |
| `version` | INTEGER | 是 | 1 | 乐观锁版本号 |

### 5.2 结构化规格参数

**新建 `erp_spec_templates`（参数模板头）**、**`erp_spec_fields`（参数定义）**、**`erp_spec_values`（物料参数值）**：

| 表 | 字段 | 类型 | 口径 |
|---|---|---|---|
| `erp_spec_templates` | `id, code(UNIQUE), name, category_id, status, created_at, updated_at` | — | 按分类绑定，如「光模块参数模板」「FPGA 参数模板」 |
| `erp_spec_fields` | `id, template_id, field_code, field_name, data_type, unit, tolerance, required, is_key, check_method, enum_options, sort_order, status` | `data_type ∈ number/string/boolean/enum/range` | `is_key=1` 关键参数必填且纳入 IQC 检验；`tolerance` 形如 `±0.1dB` |
| `erp_spec_values` | `id, material_id, field_id, value_text, value_num, value_min, value_max, unit, version_id, effective_from, created_at, updated_at` | 唯一 `(material_id, field_id, version_id)` | 按物料版本记录参数快照，历史版本不可改 |

**通信行业关键参数与合规属性示例**（纳入模板）：

| 类别 | 参数示例 | 合规/质量属性 |
|---|---|---|
| 光模块 | 速率、波长、传输距离、接口类型、发光功率、接收灵敏度、工作温度 | RoHS、REACH、ESD 等级、激光等级 |
| 单板/FPGA | 主频、逻辑资源、封装、功耗、工作电压、引脚数 | MSL 湿度敏感等级、烘烤时长、ESD |
| 电源 | 输入/输出电压、额定功率、效率、纹波、认证 | 安规认证（CCC/UL/CE）、保质期 |
| 线缆/连接器 | 阻抗、损耗、插拔次数、屏蔽类型、长度 | RoHS、阻燃等级 |
| 辅料（锡膏/胶水） | 合金成分、黏度、固化条件 | 保质期、存储温度、MSL、批次效期 |

### 5.3 状态流转与规则

```
draft ──submit──▶ pending ──approve──▶ active ──inactive──▶ discontinued → obsolete
                     └─reject──▶ draft                └─（无库存/无在途单据）──▶ inactive
```

- **R-MAT-01**：物料生效（`active`）前必须完成分类、单位、参数模板必填项、追溯策略、默认仓库配置。
- **R-MAT-02**：`trace_mode='serial'` 或 `both` 的物料，入库/出库/退料必须逐件录入 SN，数量与 SN 条数不一致时拒绝过账。
- **R-MAT-03**：物料停用/废弃前校验：`inventories.quantity = 0`、`erp_stock_reservations` 无 active、无未完成 PR/PO/SO/工单；否则返回 `409 MATERIAL_IN_USE`。
- **R-MAT-04**：物料已产生库存交易后，禁止修改 `code`、`unit`、`trace_mode`、`category_id`；技术变更必须走 ECN 新版本（§6）。
- **R-MAT-05**：Excel 导入沿用现有 `/materials/import` 表头映射，扩展列可选；导入不直接置 `active`，统一进入 `draft` 待审批，导入结果返回逐行成功/失败明细。

### 5.4 角色 / 页面 / 接口

- **角色**：研发/工艺（发起物料与参数定义）、物料主数据管理员（审核编码与生效）、质量（确认关键参数与合规属性）、采购/仓储（只读引用）。
- **页面**：`/materials/list`（列表、高级筛选、状态标签、导入导出、详情抽屉含「基本/参数/版本/替代/供应商/质检/库存」七页签）、`/materials/spec-templates`（新增，参数模板配置）。
- **接口**：`GET/POST /api/materials/`、`GET/PUT/DELETE /api/materials/{id}`、`POST /api/materials/{id}/submit|approve|reject|disable`、`GET/PUT /api/materials/{id}/spec-values`、`GET/POST/PUT /api/materials/spec-templates`；权限 `material:create/edit/delete/view`、`material:import/export`、`material:category_manage`（模板）。

---

## 6. 模块三：版本、替代与物料关系

### 6.1 物料版本

**新建 `erp_material_versions`**：

| 字段 | 类型 | 必填 | 口径与校验 |
|---|---|---|---|
| `id` | INTEGER PK | 是 | — |
| `material_id` | FK→`materials.id` | 是 | 同一物料同一 `version_no` 唯一 |
| `version_no` | VARCHAR(20) | 是 | 如 `A` / `B` / `1.0` / `2.0` |
| `ecn_no` | VARCHAR(50) | 是 | 关联工程变更单号，格式 `ECN-YYYYMMDD-0000` |
| `change_reason` | TEXT | 是 | 变更原因（器件停产、性能升级、成本优化、合规要求等） |
| `spec_snapshot` | JSON/TEXT | 否 | 该版本 `erp_spec_values` 快照，保证历史可查 |
| `effective_from` | DATETIME | 是 | 生效日期（北京日历） |
| `effective_to` | DATETIME | 否 | 失效日期，空表示当前有效 |
| `status` | VARCHAR(20) | 是 | `draft / pending / active / superseded / cancelled` |
| `approved_by` / `approved_at` / `created_by` / `created_at` | — | — | 审批与创建轨迹 |

**业务规则**：
- **R-VER-01**：同一物料同一时点仅允许一个 `active` 版本；新版本生效时旧版本自动转 `superseded`。
- **R-VER-02**：旧版本库存按「先进先出/版本优先消耗」策略处理，可由 ECN 指定 `phase_out_qty` 上限或强制停用日期；到期未耗尽的旧版本进入呆滞/报废预警。
- **R-VER-03**：BOM 与替代关系必须引用具体版本，避免只看物料编码导致错料。

### 6.2 替代关系

**保留 `material_relationships` 兼容旧数据，新建 `erp_material_substitutes`** 承载强语义替代：

| 字段 | 类型 | 必填 | 口径与校验 |
|---|---|---|---|
| `id` | INTEGER PK | 是 | — |
| `source_material_id` | FK→`materials.id` | 是 | 被替代物料（主用） |
| `source_version_id` | FK→`erp_material_versions.id` | 否 | 指定版本，空表示全版本 |
| `target_material_id` | FK→`materials.id` | 是 | 替代物料，禁止与 source 相同 |
| `target_version_id` | FK→`erp_material_versions.id` | 否 | — |
| `substitute_type` | VARCHAR(20) | 是 | `full` 完全替代 / `conditional` 条件替代 / `one_way` 单向替代 / `two_way` 双向替代 |
| `replace_ratio` | DECIMAL(18,6) | 是 | 换算比，默认 1.000000；`source_qty × replace_ratio = target_qty` |
| `priority` | INTEGER | 是 | 同物料多替代料时的优先级，1 最高 |
| `condition_desc` | TEXT | 否 | 条件替代限定（如仅特定机型/特定批次/客户批准） |
| `effective_from` / `effective_to` | DATETIME | 是/否 | 生效期 |
| `status` | VARCHAR(20) | 是 | `draft / pending / active / expired / cancelled` |
| `approved_by` / `approved_at` / `created_by` / `created_at` | — | — | — |

**业务规则**：
- **R-SUB-01**：替代关系须经研发 + 质量审批生效；`conditional` 类型必须在领料/发料时展示条件确认项并由工艺/质量复核。
- **R-SUB-02**：领料/齐套缺料时，系统按 `priority` 与 `effective_from/to` 自动推荐可用替代料，但**不得自动替换**，必须由操作员显式选择并记录来源物料。
- **R-SUB-03**：替代料发料时在 `erp_stock_document_items` 同时记录 `requested_material_id`（原需求）与 `material_id`（实发），用于成本归集、BOM 差异分析与质量追溯。
- **R-SUB-04**：防止循环替代（A→B→A 且未标记 `two_way`）与自替代。

### 6.3 通用物料关系（兼容）

`material_relationships` 保留用于装配依赖、配套使用、互斥等非替代关系；唯一约束修正为 `(source_material_id, target_material_id, relationship_type)`，`relationship_type` 枚举收敛为 `substitute`（迁移至新表）、`companion`（配套）、`compatible`（兼容）、`incompatible`（互斥）、`depends_on`（依赖）。

### 6.4 角色 / 页面 / 接口

- **角色**：研发工程师（发起 ECN/替代）、质量工程师（验证与批准）、物料管理员（发布版本）、计划/仓储（查询生效关系）。
- **页面**：`/materials/relationships`（升级为「版本与替代关系」页，含版本时间线、替代推荐、ECN 详情）。
- **接口**：`GET/POST /api/materials/{id}/versions`、`POST /api/materials/versions/{vid}/approve`、`GET/POST/PUT /api/materials/substitutes`、`GET /api/materials/{id}/substitutes?available=1`；权限 `material:edit`（写）、`material:view`（读）。

---

## 7. 模块四：BOM 关联与多版本管理

### 7.1 字段口径

**现有 `erp_material_boms` 扩展**：

| 字段 | 类型 | 必填 | 口径与校验 |
|---|---|---|---|
| `bom_no` / `name` / `product_material_id` / `version` / `status` / `remark` / `created_by` / `created_at` / `updated_at` | — | — | 已有；`version` 默认 `1.0` |
| `ecn_no` | VARCHAR(50) | 否 | 关联 ECN |
| `effective_from` / `effective_to` | DATETIME | 是/否 | 生效期；同一成品同一时点仅一个 `active` BOM |
| `base_qty` | DECIMAL(18,3) | 是 | 基准产出量，默认 1，用量按 `base_qty` 折算 |
| `bom_level` | INTEGER | 是 | 层级标识（保留单层存储，支持递归展开多层） |
| `approved_by` / `approved_at` | — | 否 | 审批轨迹 |

**现有 `erp_material_bom_items` 扩展**：

| 字段 | 类型 | 必填 | 口径与校验 |
|---|---|---|---|
| `bom_id` / `material_id` / `quantity` / `unit` / `loss_rate` / `remark` | — | — | 已有；`quantity > 0`，`loss_rate` 为百分比数值 `0 ≤ x < 100` |
| `position_no` | VARCHAR(50) | 否 | 位号/层次路径，如 `U1`/`1.2.3` |
| `is_key` | BOOLEAN | 是 | 关键器件，影响齐套与替代审批 |
| `substitute_group` | VARCHAR(50) | 否 | 同组替代料共用分组号，领料时按组选配 |
| `phase_in_date` / `phase_out_date` | DATETIME | 否 | 子件切入/切出日期，支持 ECN 切换窗口 |
| `version_id` | FK→`erp_material_versions.id` | 否 | 锁定子件物料版本 |

### 7.2 业务规则与计算口径

- **R-BOM-01**：`BOM 唯一性` = `(product_material_id, version, effective_from)`；已生效 BOM 不可直接修改，须新建版本并关联 ECN。
- **R-BOM-02**：`展开用量 = 父件需求量 / base_qty × 子件 quantity × (1 + loss_rate/100)`，多层 BOM 按层级递归汇总，同物料多父件用量累加；循环引用检测拒绝保存。
- **R-BOM-03**：齐套核算口径 `齐套率 = 满足可用量的子件行数 / 关键子件总行数`；替代料按生效替代关系计入可用量并单独标注。
- **R-BOM-04**：BOM 变更须评估旧版本库存影响，生成「待消耗旧料清单」并联动预警。
- **R-BOM-05**：BOM 与项目/合同 BOM（`contract_boms`）保持边界：本模块为**制造/研发 BOM**，合同 BOM 为交付范围清单，二者可通过 `product_material_id` 映射但不互写。

### 7.3 角色 / 页面 / 接口

- **角色**：研发/工艺（编制与变更 BOM）、质量（关键件与替代确认）、计划/生产（齐套核算只读）、物料管理员（版本发布）。
- **页面**：`/materials/boms`（BOM 列表、树形展开、多层用量汇总、齐套模拟、版本对比、ECN 关联）。
- **接口**：`GET/POST /api/materials/boms`、`GET/PUT/DELETE /api/materials/boms/{id}`、`GET /api/materials/boms/{id}/explode?quantity=&date=`、`GET /api/materials/boms/kitting?material_id=&quantity=`；权限 `material:category_manage`/`material:edit`（写）、`material:view`（读）。

---

## 8. 模块五：供应商与采购信息

### 8.1 供应商主数据与准入

**现有 `erp_suppliers` 扩展 + 新建 `erp_supplier_qualifications`**：

| 表.字段 | 类型 | 口径与校验 |
|---|---|---|
| `erp_suppliers.code/name/short_name/supplier_type/contact/phone/email/address/tax_no/bank/bank_account/payment_terms/lead_time_days/rating/status/remark/created_by/created_at/updated_at` | 已有 | `status` 扩展为 `draft / pending / qualified / active / suspended / blacklisted`；`rating` 1–5 |
| `erp_suppliers.qualification_status` | VARCHAR(20) | `none / pending / valid / expired`，与资质表联动 |
| `erp_suppliers.qualified_category_ids` | TEXT(JSON) | 准入分类范围，限定可供货分类 |
| `erp_suppliers.business_license_no` / `license_expiry` | VARCHAR / DATE | 营业执照与到期日 |
| `erp_suppliers.on_time_rate` / `quality_pass_rate` | DECIMAL(5,2) | 由收货/IQC/订单数据定期刷新，用于绩效考核 |
| `erp_supplier_qualifications.id/supplier_id/cert_type/cert_no/issuer/issued_at/expiry_at/attachment_url/status` | 新增 | 资质类型：营业执照、ISO9001、ISO14001、RoHS/REACH 报告、安规认证、代理授权；到期前 30 天预警 |

### 8.2 供货清单与价格体系

**现有 `erp_supplier_materials` 扩展 + 新建 `erp_supplier_price_tiers`**：

| 表.字段 | 类型 | 口径与校验 |
|---|---|---|
| `erp_supplier_materials.supplier_id/material_id/supplier_sku/price/currency/moq/lead_time_days/status/remark` | 已有 | `currency` 默认 `CNY`；`price` 为基准含税/未税价须统一口径，约定 **`price` 为未税单价**，税率在 PO 行维护 |
| `erp_supplier_materials.effective_from` / `effective_to` | DATETIME | 价格有效期；同一供应商+物料同一时点仅一个 `active` 价格 |
| `erp_supplier_materials.is_preferred` | BOOLEAN | 主供/备供标记；同一物料可多供应商 |
| `erp_supplier_price_tiers.id/supplier_material_id/min_qty/max_qty/unit_price/effective_from/effective_to/status` | 新增 | 阶梯价区间左闭右开 `[min_qty, max_qty)`，`max_qty` 空表示无上限；PO 创建时按数量自动取价 |

### 8.3 采购申请 / 订单 / 变更 / 交期

沿用 `erp_purchase_requisitions`、`erp_purchase_orders` 及明细表，扩展与新表：

| 表.字段 | 类型 | 口径与校验 |
|---|---|---|
| `erp_purchase_orders.contract_no` / `payment_terms` / `incoterm` / `buyer_id` / `confirmed_date` | 新增 | 合同号、付款条款、贸易术语、采购员、供应商确认交期 |
| `erp_purchase_orders.approved_by` / `approved_at` / `status` | 已有 | 状态：`draft → pending → approved → partial → received`，另 `rejected / cancelled / closed` |
| `erp_purchase_order_items.tax_rate` / `received_quantity` / `inspected_quantity` / `rejected_quantity` / `unit_price` | 已有+扩展 | `received_quantity` 到货量、`inspected_quantity` 合格量、`rejected_quantity` 不合格量；`可收数量 = quantity - received_quantity` |
| `erp_purchase_order_changes.id/order_id/change_no/change_type/before_json/after_json/reason/approved_by/approved_at/created_by/created_at` | 新增 | 已批准订单的数量/交期/单价变更必须走变更单并审批，禁止直接改原单 |

**业务规则**：
- **R-PUR-01**：PO 由 PR 转生时校验 PR 为 `approved`，且累计转生量不超过 PR 明细数量。
- **R-PUR-02**：PO 只能向 `status='active'` 且资质有效、该物料在供货清单内的供应商下达；主供缺货时可向备供下单并记录原因。
- **R-PUR-03**：单价默认取供应商价格阶梯，人工改价低于/高于基准价 ±10% 须追加采购经理审批。
- **R-PUR-04**：到货登记后先进入 `inspection` 待检库位/状态，**不直接计入可用库存**；IQC 放行后才生成 `GR` 与入库单过账（§12）。
- **R-PUR-05**：交期逾期由系统每日扫描生成预警并通知采购员与计划员；供应商准时交付率 = 按确认交期收货行数 / 应收货行数。
- **R-PUR-06**：采购对账按 `GR` 合格量 × PO 未税单价 + 税额生成月度对账单，与财务应付口径一致。

### 8.4 角色 / 页面 / 接口

- **角色**：采购员（PR/PO/跟单）、采购经理（价格与订单审批）、质量（供应商准入与 IQC）、物料管理员（供货清单维护）、财务（对账只读）。
- **页面**：`/materials/suppliers`（资质、供货清单、绩效评分）、`/materials/requisitions`、`/materials/purchase-orders`（含变更单、交期跟踪、收货/IQC 联动）、新增 `/materials/supplier-performance`。
- **接口**：沿用现有 `GET/POST /api/materials/suppliers|supplier-materials|requisitions|purchase-orders|goods-receipts` 及 `POST /api/materials/purchase-orders/{id}/submit|approve|reject|cancel|receive|change`；新增 `GET /api/materials/suppliers/{id}/qualifications`、`GET /api/materials/purchase-orders/{id}/changes`、`GET /api/materials/suppliers/performance`；权限复用 `material:view`、`material:create`、`material:edit`、`material:delete`、`material:inventory_edit`。

---

## 9. 模块六：仓储、库位与库存台账

### 9.1 仓库与库位

沿用 `warehouses`、`locations`，补充口径：

| 字段 | 口径与校验 |
|---|---|
| `warehouses.code/name/location/contact/phone/description/status` | 已有；`status ∈ active / inactive / frozen`；`frozen` 时禁止一切过账 |
| `warehouses.warehouse_type` | **新增**：`raw` 原材料仓 / `wip` 线边仓 / `finished` 成品仓 / `spare` 备件仓 / `defective` 不良品仓 / `scrap` 报废仓 / `vmi` 寄售仓 |
| `locations.code/warehouse_id/name/area/zone/rack/level/capacity/type/status` | 已有；`code` 全局唯一，`type` 取 §2.1 存储区类型；`status ∈ active / frozen / disabled` |
| `locations.batch_rule` | **新增**：`fifo` / `fefo` / `none`，指导拣配 |

**规则**：`inspection`/`quarantine`/`nonconforming`/`scrap` 类型库位**不计入可用量**；盘点冻结可针对仓库/库位/物料范围设置。

### 9.2 库存台账 `inventories`

| 字段 | 类型 | 口径与校验 |
|---|---|---|
| `id/material_id/warehouse_id/location_id/quantity/unit_cost/total_cost/available_quantity/locked_quantity/created_at/updated_at` | 已有 | 唯一键 `UNIQUE(material_id, warehouse_id, location_id)`；`total_cost = quantity × unit_cost` |
| `batch_no` | VARCHAR(100) | **新增**：按批次核算时写入，与 `erp_material_batches` 联动；唯一键扩展为 `(material_id, warehouse_id, location_id, batch_no)` |
| `qc_status` | VARCHAR(20) | **新增**：`released` 合格放行 / `pending` 待检 / `blocked` 冻结 / `nonconforming` 不合格 |
| `frozen_quantity` | DECIMAL(18,3) | **新增**：盘点冻结/质量冻结量，计入 `locked_qty`，不可被领用或发货 |
| `last_in_date` / `last_out_date` | DATETIME | **新增**：用于库龄与呆滞天数计算 |
| `version` | INTEGER | **新增**：乐观锁版本号 |

> 迁移兼容：既有 `inventories` 表若已有无 `batch_no` 的数据，迁移时以空串 `''` 回填并保留唯一键兼容；新写入强制按追溯策略带批次或 SN。

### 9.3 唯一库存过账服务（核心收敛点）

**所有**影响库存的操作必须调用 `post_stock()`（建议实现于 `backend/services/stock_service.py`），在**单个数据库事务**内完成：

```
post_stock(doc_no, doc_type, lines, operator_id, idempotency_key):
  1. 幂等校验：Idempotency-Key 已存在 → 直接返回原单结果
  2. 逐行校验：物料 active、仓库/库位 active、数量 > 0、qc_status 允许、SN 条数匹配、批次余量充足
  3. 行级锁（SELECT ... FOR UPDATE / SQLite BEGIN IMMEDIATE + version 乐观锁）
  4. 更新 inventories（数量、移动加权单价、total_cost、last_in/out_date、frozen_quantity）
  5. 写不可变流水 inventory_transactions（transaction_type、方向数量正负、reference_no、成本）
  6. 同步批次 erp_material_batches 与序列号 serial_numbers / erp_sn_events
  7. 重算 available_quantity / locked_quantity（= max(0, quantity - 预留 - 冻结)）
  8. 更新单据头/行状态，写审计日志与预警触发事件
  9. commit；任一异常整体 rollback 并返回统一错误码
```

**统一数量口径（唯一权威定义）**：

| 指标 | 公式 |
|---|---|
| 现有量 `on_hand_qty` | `SUM(inventories.quantity)`（按物料/仓库/库位/批次过滤） |
| 预留量 `reserved_qty` | `SUM(erp_stock_reservations.quantity WHERE status='active')` |
| 冻结量 `frozen_qty` | `SUM(inventories.frozen_quantity)` |
| 锁定量 `locked_qty` | `reserved_qty + frozen_qty`（与 `inventories.locked_quantity` 保持一致） |
| **可用量 `available_qty`** | `max(0, on_hand_qty - locked_qty)`，且仅统计 `qc_status='released'` 的库存 |
| 在途量 `in_transit_qty` | 调拨在途 + 已批准未收齐 PO 量 |
| 库存价值 | `SUM(inventories.quantity × inventories.unit_cost)` |

> 与现有代码的对齐：现有 `materials_erp.py:_post_stock()` 与 `_refresh_available()` 已按「实物 - 预留」重算可用量，新服务保留该算法并叠加质检/冻结口径；`materials.py` 旧 `_process_*_transaction()` 改造为调用同一服务，消除 D-03 分叉。

### 9.4 角色职责 / 页面需求 / 接口需求

- **角色职责**：仓储主管负责仓库/库位规划、冻结与盘点范围设置；仓管员负责日常收发与库位维护，无审批权；物料管理员负责库存台账口径与异常核对；质量负责质检/隔离库位状态；财务负责库存价值与冻结金额复核。
- **页面需求**：`/materials/warehouses`、`/materials/locations` 增加库位类型、容量、拣配规则与冻结开关；`/materials/inventory` 展示现有量/锁定量/可用量/在途量/质检量/批次/库龄/成本，支持按仓库与库位下钻、冻结/解冻操作及导出。
- **接口需求**：`GET/POST /api/materials/warehouses`、`GET/PUT/DELETE /api/materials/warehouses/{id}`、`GET/POST /api/materials/locations`、`GET/PUT/DELETE /api/materials/locations/{id}`、`GET /api/materials/inventory`、`GET /api/materials/inventory/stats`、`POST /api/materials/inventory/{id}/freeze`；权限 `material:warehouse_manage`、`material:inventory_view`、`material:inventory_edit`。

---

## 10. 模块七：入库 / 领用 / 出库 / 退料 / 调拨 / 盘点 / 报废

### 10.0 统一库存单据模型

**新建 `erp_stock_documents`（头）与 `erp_stock_document_items`（行）**：

| 字段 | 类型 | 必填 | 口径与校验 |
|---|---|---|---|
| `doc_no` | VARCHAR(50) UNIQUE | 是 | `{PREFIX}-{YYYYMMDD}-{0000}` |
| `doc_type` | VARCHAR(20) | 是 | `inbound` 入库 / `issue` 领用 / `outbound` 出库 / `return` 退料 / `transfer` 调拨 / `adjustment` 盘点调整 / `scrap` 报废 |
| `biz_type` | VARCHAR(30) | 是 | 见 §10.1–10.7 各子类型 |
| `status` | VARCHAR(20) | 是 | 统一状态机 `draft/pending/approved/partial/completed/rejected/cancelled/void` |
| `source_type` / `source_no` | VARCHAR(50/100) | 否 | 上游来源（PO/GR/IQC/MR/SO/工单/项目/CHK/SCR） |
| `from_warehouse_id` / `to_warehouse_id` | FK | 按类型 | 调拨/出库必填源仓，入库/调拨必填目标仓 |
| `department` / `project_id` / `work_order_no` | — | 否 | 成本与责任归集维度 |
| `handler_id` / `approved_by` / `approved_at` / `completed_at` / `remark` / `created_by` / `created_at` / `updated_at` | — | — | 经办/审批/执行轨迹 |
| **明细 `erp_stock_document_items`** | | | |
| `document_id` / `line_no` / `material_id` / `requested_material_id` | — | 是/否 | `requested_material_id` 记录替代前需求物料 |
| `from_location_id` / `to_location_id` / `batch_no` / `serial_numbers`(JSON) | — | 按类型 | SN 追踪物料必填 SN 列表 |
| `quantity` / `done_quantity` / `unit_cost` / `amount` | DECIMAL | 是 | `done_quantity ≤ quantity`，支持分批执行 |
| `inspection_id` / `qc_result` | — | 否 | 关联质检单与判定结果 |
| `reason` / `remark` | TEXT | 否 | 差异/退料/报废原因 |

---

### 10.1 入库（IN）

| 子类型 `biz_type` | 触发场景 | 上游 | 质检要求 | 库位 |
|---|---|---|---|---|
| `purchase` 采购入库 | PO 到货经 IQC 放行 | GR + IQC | 强制 IQC（免检物料白名单除外） | 合格区 |
| `production` 生产入库 | 工单完工成品/半成品入库 | 生产工单 | OQC/完工检验 | 成品区 |
| `return_from_issue` 退料入库 | 领料退回良品 | RET | 外观/数量复核 | 原库位或合格区 |
| `surplus` 盘盈入库 | 盘点差异审批通过 | CHK | 差异复核 | 原库位 |
| `sample` 样品入库 | 研发样品/客户寄样 | 样品登记 | 按需 | 待检/合格区 |
| `transfer_in` 调拨入库 | 调拨单签收 | TRF | 在途完好确认 | 目标库位 |

**状态流转**：`draft → pending → approved → partial → completed`（采购入库由 GR/IQC 放行自动触发 `approved`）。

**业务规则**：
- **R-IN-01**：合格入库数量 = IQC 合格数 + 让步接收批准数；不合格部分不得入库，转 `NC` 隔离。
- **R-IN-02**：入库时按物料 `shelf_life_days` 或供应商提供的 `manufacture_date/expiry_date` 生成批次效期；无生产日期的按到货日推算。
- **R-IN-03**：`trace_mode ∈ {serial, both}` 必须逐件录入 SN 并校验全局唯一、与物料匹配；SN 初始状态 `in_stock`。
- **R-IN-04**：移动加权成本按 §2.1 公式重算；退货/让步接收成本按实际结算价入账并标注差异。
- **R-IN-05**：入库后自动消减对应低库存预警并触发通知。

---

### 10.2 领用（MR）

| 子类型 `biz_type` | 场景 | 审批重点 |
|---|---|---|
| `production` 生产领料 | 按工单 + BOM 定额领料 | 超定额比例 |
| `project` 项目工程领料 | 通信工程/交付项目领料 | 项目预算与归属 |
| `rd_sample` 研发样品领料 | 研发调试/试制 | 研发负责人 + 样品台账登记 |
| `spare_part` 售后备件领料 | 售后维修/备件更换 | 工单/RMA 关联 |
| `over_issue` 超领/补料 | 超 BOM 定额或损耗补领 | 原因说明 + 部门经理/生产经理加签 |

**状态流转**：`draft → pending → approved → partial → completed`（支持按行分批发料）。

**业务规则**：
- **R-MR-01**：领料前执行齐套校验，展示需求/现有/可用/锁定/批次/替代推荐；可用量不足禁止审批通过（除非走超领/紧急放行流程）。
- **R-MR-02**：按 BOM 定额校验 `累计领用量 ≤ 工单数量 × 单位用量 × (1 + 损耗率)`；超出自动转 `over_issue` 并升级审批。
- **R-MR-03**：拣配策略默认 FEFO（临期先出）+ FIFO，可指定批次/库位；批次余量与 SN 逐件校验。
- **R-MR-04**：发料过账同时扣减库存、写 SN 事件（绑定工单/项目）、归集成本到工单/项目；禁止从 `inspection/quarantine/nonconforming/scrap` 库位发料。
- **R-MR-05**：余料必须在完工后 N 个工作日内退料（默认 3 天），逾期生成提醒。

---

### 10.3 出库（OUT）

| 子类型 `biz_type` | 场景 | 下游 |
|---|---|---|
| `sales` 销售出库 | SO 批准发货 | DN → SN 客户绑定/保修起算 |
| `transfer_out` 调拨出库 | TRF 调出 | 在途 |
| `scrap_out` 报废出库 | SCR 审批后隔离移出 | 报废处置 |
| `return_to_supplier` 退货出库 | NC 判定退货 | 供应商退货单 |
| `sample_out` 样品寄送出库 | 研发/市场寄样 | 样品跟踪 |

**规则**：出库可用量 = 现有量 - 预留 - 冻结；销售出库先消耗本单预留再扣减库存（与现有 `_consume_reservations()` 逻辑一致）；SN 物料必须扫描逐件出库并校验 SN 状态为 `in_stock`/`reserved`；已出库 SN 状态转 `in_use`/`shipped`。

---

### 10.4 退料（RET）

| 子类型 `biz_type` | 场景 | 质检分流 |
|---|---|---|
| `production_return` 生产余料退料 | 工单完工余料 | 良品复核 → 回原库位 |
| `issue_return` 领用退回 | 领多/错领退回 | 良品复核 |
| `defective_return` 不良退料 | 生产发现来料不良/制程不良 | 不良检验 → `quarantine` → MRB |
| `customer_return` 客户退货（RMA） | 售后/客户退回 | RMA 检测 → 良品/维修/报废 |

**规则**：
- **R-RET-01**：退料数量不得超过对应原领料/发货未退数量；需关联原单据号与原批次/SN。
- **R-RET-02**：SN 物料实行**一进一出一一核销**，退回 SN 须与原发出 SN 一致，否则拒绝。
- **R-RET-03**：良品按原出库成本或当前移动加权价回冲（成本口径由财务参数统一配置，默认当前移动加权价），不良品仅回冲数量不回冲可用库存。
- **R-RET-04**：不良退料自动生成 `NC` 不合格品单进入 MRB 流程，并关联供应商索赔。

---

### 10.5 调拨（TRF）

**状态流转**：`draft → pending → approved → in_transit → partial → completed`（另 `rejected / cancelled`）。

**规则**：
- **R-TRF-01**：调拨单必须指定源仓/源库位与目标仓/目标库位，禁止同仓同库位调拨；跨仓调拨生成两段流水（源仓 `out`、目标仓 `in`），通过 `doc_no` 关联。
- **R-TRF-02**：调出后库存进入 `in_transit`（可用量已扣减），目标仓签收后确认入库；在途超时（默认 3 天）预警。
- **R-TRF-03**：签收数量与调出数量不一致时记录差异原因，按审批结果补发、退回或盘盈/盘亏调整。
- **R-TRF-04**：SN/批次物料调拨必须携带原 SN/批次，不得在途中变更。

> 与现状对齐：现有 `POST /api/materials/transactions`（`transaction_type='transfer'`）拆成 `out+in` 两条即时流水。改造后保留该接口兼容，但内部转为创建 `TRF` 单据；正式流程使用调拨单的「调出/签收」两步。

---

### 10.6 盘点（CHK）

沿用 `inventory_checks`、`inventory_check_details`，补齐差异闭环：

**状态流转**：`draft（草稿）→ counting（盘点中/已冻结）→ reviewing（差异复核）→ pending_approval（差异待审批）→ completed（已调整关闭）`（另 `cancelled`）。

| 新增字段 | 类型 | 口径 |
|---|---|---|
| `inventory_checks.frozen_at` / `frozen_by` | DATETIME / INT | 盘点范围冻结时间，冻结期间禁止相关物料/库位过账 |
| `inventory_checks.blind_count` | BOOLEAN | 盲盘模式，录入界面隐藏 `system_quantity` |
| `inventory_checks.recheck_count` | INTEGER | 复盘次数 |
| `inventory_check_details.approved_by` / `approved_at` / `adjustment_doc_no` | — | 差异审批与调整单关联 |

**业务规则**：
- **R-CHK-01**：盘点范围可按仓库/库位/分类/物料/批次生成明细；全盘 `full`、循环 `cycle`、抽盘 `sample`、动碰 `spot`。
- **R-CHK-02**：`actual_quantity` 录入以 `checked_at` 非空为准；实盘 0 也视为已盘（与现有代码一致）。未完成全部行时禁止提交完成。
- **R-CHK-03**：`variance_quantity = actual_quantity - system_quantity`；`variance_amount = variance_quantity × unit_cost`；差异率超阈值（默认 ±2% 或金额超 5000 元）触发复盘与上级审批。
- **R-CHK-04**：差异审批通过后自动生成 `erp_stock_documents`（`doc_type='adjustment'`）并按 §9.3 过账，盘盈/盘亏流水 `reference_no=CHK 单号`，**禁止直接改 `inventories.quantity`**。
- **R-CHK-05**：调整过账后解除冻结，`completed` 为终态；建议保留至少 3 年盘点记录供审计。

---

### 10.7 报废（SCR）

**新建 `erp_scrap_orders`（头）与 `erp_scrap_items`（行）**：

| 字段 | 类型 | 口径与校验 |
|---|---|---|
| `scrap_no` | VARCHAR(50) UNIQUE | `SCR-{YYYYMMDD}-{0000}` |
| `reason_type` | VARCHAR(30) | `damaged` 损坏 / `expired` 过期失效 / `obsolete` 技术淘汰 / `slow_moving` 呆滞 / `nonconforming` 不合格 / `ecn_phaseout` ECN 淘汰 |
| `source_type` / `source_no` | VARCHAR/INT | NC 单、盘点单、预警单或手工申请 |
| `status` | VARCHAR(20) | `draft → pending_tech → pending_approval → approved → disposed → scrapped`（另 `rejected/cancelled`）；金额 ≥ 阈值追加总经理审批 |
| `technical_assessment` / `assessor_id` / `assessed_at` | TEXT/INT | 技术鉴定意见（是否可返工/再利用） |
| `recovery_value` | DECIMAL(18,2) | 残值/回收金额，由财务或行政确认 |
| `disposal_method` | VARCHAR(30) | `destroy` 销毁 / `recycle` 变卖回收 / `return_vendor` 退供应商 / `hazardous` 危废处置 |
| `approved_by` / `approved_at` / `disposed_by` / `disposed_at` / `financial_posted` / `created_by` / `created_at` | — | 审批、处置、财务核销轨迹 |
| **明细** `id/scrap_id/material_id/warehouse_id/location_id/batch_no/serial_numbers/quantity/unit_cost/total_cost/reason` | — | SN 物料逐件登记并核对当前位置 |

**业务规则**：
- **R-SCR-01**：报废须先技术鉴定，再由仓储/财务核对账面价值，按金额分级审批（§14.2）。
- **R-SCR-02**：审批通过后执行 `scrap_out` 过账，实物移入 `scrap` 隔离区并锁定，SN 状态置 `scrapped`，批次状态置 `scrapped`。
- **R-SCR-03**：报废单不可修改/删除；发现误报废只能通过管理层特批的「报废恢复」流程并留痕，不得直接改回库存。
- **R-SCR-04**：财务按 `total_cost - recovery_value` 计提报废损失，报表纳入质量成本与呆滞损失分析。

### 10.8 角色职责 / 页面需求 / 接口需求

- **角色职责**：仓管员制单与实物收发；部门/工单主管审批领用与超领；仓储主管审批调拨与盘点差异；质量负责来料放行、不良隔离与报废技术鉴定；财务复核盘点差异金额与报废核销；总经理终审大额报废与盘点差异（金额阈值见 §14.1）。
- **页面需求**：新增 `/materials/stock-documents`（统一单据工作台，按「入库/领用/出库/退料/调拨」页签切换，含明细拣配、批次/SN 扫码录入、可用量实时校验、审批进度条、冲销入口）；升级 `/materials/inventory-checks`（冻结、盲盘、复盘、差异审批与调整单下钻）；新增 `/materials/scrap-orders`（技术鉴定、残值、审批、处置与核销状态）。
- **接口需求**：`GET/POST /api/materials/stock-documents`、`GET/PUT /api/materials/stock-documents/{id}`、`POST /api/materials/stock-documents/{id}/submit|approve|post|complete|reverse`、`GET/POST /api/materials/inventory-checks`、`POST /api/materials/inventory-checks/{id}/freeze|recheck|approve-variance`、`GET/POST /api/materials/scrap-orders`、`POST /api/materials/scrap-orders/{id}/submit|assess|approve|dispose`；兼容旧 `POST /api/materials/transactions`；权限 `material:inventory_view/inventory_edit/approve/scrap_approve`。

---

## 11. 模块八：批次与序列号全链路追溯

### 11.1 批次管理

**现有 `erp_material_batches` 扩展**：唯一约束 `(material_id, batch_no, warehouse_id, location_id)`；新增字段：

| 字段 | 口径 |
|---|---|
| `supplier_id` / `supplier_lot_no` | 供应商及原厂批号，用于质量问题回溯到供应商 |
| `qc_status` | `pending / released / blocked / nonconforming`；与库存行 `qc_status` 联动 |
| `lock_status` | `none / quality_hold / recall / expiry_hold` |
| `msl_level` / `bake_hours` / `bake_expiry_at` | 湿度敏感等级、烘烤时长与烘烤有效期（通信器件关键管控） |
| `coa_url` / `rohs_report_url` | 材质证明 COA / 环保报告附件 |
| `inspection_id` | 关联 IQC 检验单 |

**规则**：默认 FEFO 拣配，临期/过期/冻结批次禁止发料；同批次跨库位数量汇总展示，出库按指定批次扣减并校验余量；批次号在供应商+原厂批号维度可追溯多次到货。

### 11.2 序列号管理与绑定

**现有 `serial_numbers` 扩展 + 新建 `erp_sn_bindings`、`erp_sn_events`**：

| 表.字段 | 口径与校验 |
|---|---|
| `serial_numbers.id/material_id/serial_number/status/warehouse_id/location_id/transaction_id/created_at/updated_at` | 已有；`serial_number` 全局唯一终身不复用 |
| `serial_numbers.status` | 统一为 `in_stock / reserved / in_use / shipped / rma / repair / scrapped / quarantined`（兼容旧值 `available / in_use`，迁移映射 `available→in_stock`） |
| `serial_numbers.batch_no` / `supplier_id` / `manufacture_date` / `expiry_date` / `warranty_start` / `warranty_end` / `project_id` / `work_order_no` / `customer` | **新增**：关联批次、供应商、保修期、项目/工单/客户 |
| `erp_sn_bindings.id/serial_number/parent_sn/binding_type/related_type/related_no/created_at/released_at/status` | **新增**：整机↔单板↔光模块父子装配绑定、SN↔工单/项目/订单/客户/RMA 绑定 |
| `erp_sn_events.id/serial_number/event_type/doc_type/doc_no/from_status/to_status/from_location/to_location/operator_id/event_time/detail` | **新增**：不可变 SN 事件流水，一次出入库/调拨/盘点/质检/维修/报废写一条 |

### 11.3 正向与反向追溯

- **正向追溯**（由批次/SN 查去向）：输入 `batch_no` 或 `serial_number` → 返回入库来源（PO/GR/供应商/IQC）→ 历次库存移动（IN/MR/OUT/TRF/RET/CHK/SCR）→ 绑定对象（整机/工单/项目/SO/DN/客户）→ 当前位置与状态。
- **反向追溯**（由成品 SN/客户查组成）：输入成品 SN → 通过 `erp_sn_bindings.parent_sn` 展开子件 SN 与批次 → 反查子件供应商批号与 IQC 记录。
- **召回影响分析**：按 `batch_no` 一键生成受影响成品 SN 清单、客户清单、库存分布，辅助召回决策。
- **接口**：升级 `GET /api/materials/serial-trace/{serial_number}`（改为基于 `erp_sn_events` 精准轨迹），新增 `GET /api/materials/batches/{batch_no}/trace`、`GET /api/materials/recall-impact?batch_no=`；权限 `material:serial_manage`（原）/ `material:view`（只读摘要）。

### 11.4 角色职责 / 页面需求 / 接口需求

- **角色职责**：仓管员在收发/调拨/盘点时采集并核对 SN 与批次；质量负责 SN 绑定关系、批次冻结/解冻与召回判定；售后负责 RMA 与保修起止维护；研发/工艺维护整机与单板父子绑定关系；质量经理与分管副总审批召回影响处置。
- **页面需求**：升级 `/materials/serial-numbers`（SN 台账、状态、绑定对象、事件时间线、保修信息）与 `/materials/batches`（批次效期/MSL/COA/质检状态、FEFO 排序）；新增 `/materials/trace`（输入 SN 或批号的正向/反向追溯图谱与召回影响清单导出）。
- **接口需求**：`GET/POST /api/materials/serial-numbers`、`GET/PUT/DELETE /api/materials/serial-numbers/{id}`、`GET/POST /api/materials/batches`、`GET/PUT/DELETE /api/materials/batches/{id}`、`GET /api/materials/serial-trace/{sn}`、`GET /api/materials/batches/{batch_no}/trace`、`GET /api/materials/recall-impact`、`GET/POST /api/materials/sn-bindings`；权限 `material:serial_manage`、`material:trace_view`、`material:view`。

---

## 12. 模块九：质检与不合格品处理

### 12.1 检验单

**新建 `erp_inspections`（头）与 `erp_inspection_items`（行）**：

| 字段 | 类型 | 口径与校验 |
|---|---|---|
| `inspection_no` | VARCHAR(50) UNIQUE | `IQC-{YYYYMMDD}-{0000}` / `IPQC-` / `OQC-` |
| `inspection_type` | VARCHAR(20) | `iqc` 来料 / `ipqc` 制程 / `oqc` 出货 / `return` 退货检验 / `recheck` 复检 |
| `source_type` / `source_no` | VARCHAR/INT | GR/生产工单/DN/RET |
| `supplier_id` / `warehouse_id` / `location_id` | FK | 来料检验必填供应商与待检库位 |
| `sample_plan` | VARCHAR(30) | `full` 全检 / `sampling` 抽检（GB/T 2828.1 AQL 水平）/ `exempt` 免检（需白名单审批） |
| `sample_qty` / `qty` | DECIMAL(18,3) | 抽检数与送检数 |
| `status` | VARCHAR(20) | `pending → inspecting → qualified / unqualified / concession / pending_mrb` |
| `result` | VARCHAR(20) | `pass / fail / concession` |
| `inspector_id` / `inspected_at` / `reviewer_id` / `reviewed_at` / `remark` | — | 检验与复核 |
| **明细** `id/inspection_id/material_id/batch_no/serial_number/spec_item/qty_checked/qty_pass/qty_fail/defect_code/measure_value/conclusion` | — | 关键参数按 `erp_spec_fields` 逐项记录实测值与判定 |

**状态流转**：`pending（待检，库存冻结在 inspection 区）→ inspecting → qualified（放行入库）/ unqualified（转 NC）/ concession（让步接收审批后放行）/ pending_mrb`。

### 12.2 不合格品与 MRB 处置

**新建 `erp_nonconformities`（头）与 `erp_mrb_decisions`（处置明细）**：

| 字段 | 口径 |
|---|---|
| `nc_no` / `inspection_id` / `source_type` / `source_no` / `supplier_id` / `material_id` / `batch_no` / `serial_number` / `qty` / `defect_code` / `defect_desc` / `severity` | `severity ∈ critical / major / minor` |
| `status` | `open → quarantined → mrb_pending → decision_made → disposed → closed` |
| `quarantine_location_id` / `quarantined_at` | 隔离库位与隔离时间，隔离库存不计可用量 |
| `erp_mrb_decisions.disposition` | `return_supplier` 退货 / `concession` 让步接收 / `sorting` 挑选 / `rework` 返工 / `scrap` 报废 / `downgrade` 降级使用 |
| `erp_mrb_decisions.approved_qty` / `condition_desc` / `claim_amount` / `mrb_members`(JSON) / `decision_reason` / `approved_at` | 处置数量、限定条件、索赔金额、评审成员 |

**业务规则**：
- **R-QC-01**：待检物料在 IQC 完成前 `qc_status='pending'`，位于 `inspection` 库位，**不计入可用量**，禁止领用/发货。
- **R-QC-02**：`qualified` 自动放行并生成 `IN` 入库单与 `GR` 记录；`unqualified` 自动移入 `quarantine` 并生成 `NC` 单。
- **R-QC-03**：`concession`（让步接收）必须由质量 + 研发 + 采购（关键件加生产/客户）会签，注明限量、限期与后续跟踪要求，放行量不得超批准量。
- **R-QC-04**：`return_supplier` 生成 `OUT(return_to_supplier)` 并冲减收货；`rework`/`sorting` 复检合格后方可入库，复检不合格转 `scrap`；`scrap` 联动 `SCR` 报废流程。
- **R-QC-05**：质量缺陷按 `defect_code` 与供应商维度统计，自动刷新 `erp_suppliers.quality_pass_rate` 并触发供应商索赔/降级/暂停准入。
- **R-QC-06**：关键参数检验值与 `erp_spec_values` 的公差自动比对，超差自动判 `unqualified` 并标记 `is_key` 参数。

### 12.3 角色 / 页面 / 接口

- **角色**：IQC/OQC 检验员（检验录入）、质量工程师（判定与复核、MRB 召集）、研发/工艺（让步技术评估）、采购（退货与索赔）、仓库（隔离与收发）、MRB 组长（终裁）。
- **页面**：新增 `/materials/inspections`（检验任务与结果）、`/materials/nonconformities`（不合格台账与 MRB 处置）。
- **接口**：`GET/POST /api/materials/inspections`、`GET/PUT /api/materials/inspections/{id}`、`POST /api/materials/inspections/{id}/conclude`、`GET/POST /api/materials/nonconformities`、`POST /api/materials/nonconformities/{id}/mrb-decision`；权限扩展 `material:quality_view`、`material:quality_edit`、`material:quality_approve`（§15.2）。

---

## 13. 模块十：库存预警与通知闭环

### 13.1 预警类型与判定口径

| 类型 | 代码 | 判定口径（默认） | 级别 | 通知对象 |
|---|---|---|---|---|
| 低库存 | `low_stock` | `available_qty < 仓库级安全库存`（未配置则取 `materials.safety_stock`） | 可用量 ≤0 为 `critical`，否则 `warning` | 计划员、采购员 |
| 低于再订货点 | `reorder_point` | `available_qty + in_transit_qty < reorder_point` | `warning` | 采购员 |
| 超储 | `over_stock` | `on_hand_qty > max_stock`（未配置则 `> safety_stock × 3`） | `warning` | 计划员、财务 |
| 呆滞料 | `stagnant` | 最近一次出库/领用距今天数 ≥ 90 天（可配置 90/180/365）且 `on_hand_qty > 0` | 按金额分级 | 计划、物料、财务 |
| 临期/过期 | `expiry` | `expiry_date - today ≤ 30/60/90` 或已过期且批次余量 >0 | 过期 `critical` | 仓库、质量、计划 |
| 质检超期 | `qc_timeout` | 待检库位停留 > 3 个工作日 | `warning` | 质量主管 |
| 采购逾期 | `po_overdue` | `PO.expected_date / confirmed_date < today` 且未收齐 | `warning` | 采购员、采购经理 |
| 调拨在途超时 | `transfer_timeout` | `TRF` 调出后 > 3 天未签收 | `warning` | 调出/调入仓管 |
| 盘点差异未闭环 | `check_variance` | `CHK` 处于 `reviewing/pending_approval` 超 2 天 | `warning` | 仓储主管、财务 |
| 资质到期 | `cert_expiry` | 供应商资质到期前 30 天 | `warning` | 采购、质量 |
| 退料逾期 | `return_overdue` | 工单完工超 3 天仍有未退余料 | `info` | 生产、仓库 |
| 序列号异常 | `sn_anomaly` | 重复 SN、状态与位置不符、未绑定即出库 | `critical` | 质量、仓储主管 |

### 13.2 表结构

**新建 `erp_alert_rules`（规则）与 `erp_inventory_alerts`（预警实例）**：

| 表 | 关键字段 | 口径 |
|---|---|---|
| `erp_alert_rules` | `id, rule_code, rule_name, scope_type(global/category/material/warehouse), scope_id, threshold_json, severity, enabled, notify_roles, cooldown_hours, created_at, updated_at` | 支持按物料/分类/仓库覆盖全局阈值 |
| `erp_inventory_alerts` | `id, rule_code, alert_type, severity, material_id, warehouse_id, location_id, batch_no, current_value, threshold_value, status(active/acknowledged/resolved/ignored), first_triggered_at, last_triggered_at, acknowledged_by/at, resolved_by/at, resolve_note, doc_no` | 唯一活跃实例 `(rule_code, material_id, warehouse_id, location_id, batch_no, status='active')`，避免重复推送；消警需填写原因或关联处理单据 |

### 13.3 通知与闭环

- 复用系统 `notifications` 表与站内信/WebSocket 通知；`critical` 级同时支持邮件/企业微信扩展接口。
- 预警产生 → 推送责任人 → 确认（acknowledge）→ 生成处理单据（PR/PO/TRF/CHK/SCR/MRB）→ 条件恢复后自动 `resolved` 或人工消警并留痕。
- 修复 D-01：`/api/materials/alerts` 与 `/api/materials/reports/material-alerts` 统一基于 `erp_inventory_alerts` 输出，字段口径一致。
- **接口**：`GET /api/materials/alerts`、`GET/PUT /api/materials/alert-rules`、`POST /api/materials/alerts/{id}/acknowledge|resolve|ignore`、`GET /api/materials/alerts/history`；权限 `material:inventory_view`（读）、`material:inventory_edit`（处置）。

### 13.4 角色职责 / 页面需求 / 接口需求

- **角色职责**：计划员负责低库存/超储/呆滞与齐套预警处理；采购员负责低于再订货点、采购逾期与资质到期处理；仓管负责临期/过期、质检超期与调拨超时处理；质量负责序列号异常与召回预警；物料管理员配置全局规则，仓储主管/计划经理配置本部门阈值；预警确认与消警必须留存处理说明或关联单据。
- **页面需求**：`/materials/alerts` 预警中心（按级别/类型/物料/仓库筛选、确认、生成处理单、消警、历史趋势）；新增 `/materials/alert-rules`（规则配置、阈值、通知对象、冷却期、启用开关）；`/materials/dashboard` 顶部增加预警角标与待办入口。
- **接口需求**：见 §13.3；新增 `POST /api/materials/alerts/scan`（手动触发扫描，供定时任务调用）、`GET /api/materials/alerts/statistics`；权限 `material:alert_manage`、`material:inventory_view`、`material:inventory_edit`。

---

## 14. 模块十一：审批流引擎

### 14.1 审批矩阵（按单据 × 金额/风险分级）

| 单据 | 一级审批 | 二级审批 | 三级审批 | 触发条件（建议阈值，可由系统配置调整） |
|---|---|---|---|---|
| 物料新增/版本发布 | 物料管理员 | 研发+质量会签 | — | 所有物料；关键器件/新供应商物料加签质量 |
| 分类/参数模板变更 | 物料管理员 | — | — | — |
| 替代关系/BOM 变更 | 研发主管 | 质量主管 | — | 关键件或影响在途库存时 |
| 供应商准入 | 采购经理 | 质量经理 | — | — |
| 采购申请 PR | 部门经理 | 采购经理 | 财务/总经理 | 金额 > ¥10,000 / > ¥50,000 |
| 采购订单 PO | 采购经理 | 财务 | 总经理 | 金额 > ¥20,000 / > ¥100,000；改价超 ±10% 加签 |
| 来料让步接收 | 质量工程师 | 研发主管 | 客户（必要时） | 关键特性不合格 |
| 领料 MR | 部门/工单主管 | 生产经理 | — | 超定额 > 5% 或研发样品 |
| 超领/紧急放行 | 生产经理 | 质量经理 | 分管副总 | 超定额 > 10% 或影响关键交付 |
| 调拨 TRF | 调出仓主管 | 调入仓主管 | — | 跨厂区调拨加计划经理 |
| 盘点差异调整 | 仓储主管 | 财务 | 总经理 | 差异金额 > ¥5,000 / > ¥50,000 |
| 报废 SCR | 技术鉴定 + 仓储主管 | 财务经理 | 总经理 | 账面价值 > ¥5,000 / > ¥50,000 |
| 销售订单 SO / 发货 DN | 销售经理 | 财务（信用/额度） | — | 已有 SO 审批预留逻辑对齐 §8 |

### 14.2 审批实例模型

**新建 `erp_approval_flows`（流程定义）、`erp_approval_instances`（实例）、`erp_approval_steps`（步骤）**：

| 表.字段 | 口径 |
|---|---|
| `erp_approval_flows.id/flow_code/doc_type/conditions_json(steps/amount_rules)/enabled/version` | 按单据类型与条件配置审批链，沿用 `services/approval_service.py` 的部门/经理查找逻辑扩展 |
| `erp_approval_instances.id/flow_id/doc_type/doc_id/doc_no/amount/initiator_id/current_step/status(result)/started_at/finished_at` | `status ∈ running / approved / rejected / cancelled` |
| `erp_approval_steps.id/instance_id/step_no/approver_role/approver_id/mode(single/any/all)/status(waiting/approved/rejected/skipped/transferred)/comment/acted_at/deadline_at` | 支持或签/会签/转办/加签 |

**业务规则**：
- **R-AP-01**：提交审批时按金额与风险生成完整步骤链；任一步骤驳回则实例终止，单据回 `rejected`，已生成的预留/冻结同步释放。
- **R-AP-02**：审批人不可审批自己发起的单据；逐级审批，禁止跳级；管理员可代审但强制留痕并标注 `delegate_from`。
- **R-AP-03**：审批中单据锁定编辑；支持撤回（仅发起人在首步未处理前）、转办、超时催办（默认 24h 提醒、72h 升级上级）。
- **R-AP-04**：审批通过动作与库存过账/状态变更在同一事务内完成，避免「已批未过账」或「过账未批」。
- **R-AP-05**：所有审批动作写 `audit_logs` 与 `erp_approval_steps`，审批意见不可删除。

### 14.3 角色职责 / 页面需求 / 接口需求

- **角色职责**：发起人提交并跟踪审批、可在首步未处理前撤回；审批人按 §14.1 矩阵逐级审批（不可自批），支持转办与加签；系统管理员维护流程定义与金额阈值，不参与业务终裁；超期由系统催办并升级上级。
- **页面需求**：新增 `/materials/approvals`（待我审批/我发起/已办/抄送四类视图、审批链可视化、批量通过/驳回、审批意见必填于驳回）、各业务单据详情页内嵌「审批进度与操作」组件。
- **接口需求**：`GET /api/materials/approvals/pending|initiated|done`、`POST /api/materials/approvals/{id}/approve|reject|transfer|withdraw`、`GET/POST/PUT /api/materials/approval-flows`；权限 `material:approve`、`material:scrap_approve`、`__admin__`（流程配置）。

---

## 15. 模块十二：角色权限与职责分离

### 15.1 权限码扩展（向后兼容）

保留现有 12 个码不动，在 `backend/models/permissions.py` 的 `PermissionCodes` 与目录（约 741 行）中新增：

| 权限码 | 名称 | 适用动作 |
|---|---|---|
| `material:quality_view` | 查看质检与不合格品 | IQC/NC/MRB 只读 |
| `material:quality_edit` | 录入检验与不合格登记 | IQC 检验录入、隔离操作 |
| `material:quality_approve` | 质量判定与 MRB 审批 | 合格/让步/退货/报废裁定 |
| `material:approve` | 物料单据审批 | PR/PO/MR/TRF/CHK/SCR 审批 |
| `material:scrap_approve` | 报废终审 | 高金额报废终审 |
| `material:alert_manage` | 预警规则配置 | 阈值与规则维护 |
| `material:trace_view` | 全链路追溯与召回分析 | 批次/SN 正反向追溯 |

同步更新 `backend/utils/permission_guard.py`、`scripts/seed_position_permissions.py`、`permission_templates` 与前端菜单 `meta.permission`。

### 15.2 角色职责矩阵（RACI）

> R=执行，A=最终负责/审批，C=咨询会签，I=知会

| 业务活动 | 研发/工艺 | 物料管理员 | 采购 | 仓管 | IQC/质量 | 计划 | 生产/项目 | 财务 | 部门/总经理 |
|---|---|---|---|---|---|---|---|---|---|
| 分类编码/参数模板 | C | R/A | I | I | C | I | I | I | — |
| 物料主数据新增/生效 | R | A | C | I | C | I | I | I | — |
| 版本/替代/BOM 变更 | R | A | C | I | C | C | C | I | — |
| 供应商准入/绩效 | C | I | R | I | A/C | I | I | C | A（黑名单） |
| PR / PO 审批 | C | I | R | I | C | C | R | C | A（超额） |
| 到货收货与 IQC | I | I | C | R | R/A | I | I | I | — |
| 不合格 MRB 处置 | C | I | C | R | A | C | C | C | A（报废/让步重大） |
| 领料/超领 | C | I | I | R | C | C | R/A | I | A（超领） |
| 退料/调拨 | I | I | I | R/A | C | C | R | I | A（跨厂区） |
| 盘点与差异调整 | I | I | I | R | I | C | I | C/A | A（大额） |
| 报废申请与核销 | C | I | C | R | C | C | R | C/A | A（大额） |
| 预警规则与处理 | I | C | R | R | C | R/A | I | C | I |
| 追溯与召回 | C | C | C | R | R/A | C | C | I | A |
| 报表与审计查阅 | I | I | I | I | I | C | I | R | A |

### 15.3 职责分离（SoD）刚性约束

| 禁止组合 | 说明 |
|---|---|
| 创建供应商 ∧ 审批 PO | 防止自采自批 |
| 录入 IQC 结果 ∧ MRB 终裁 | 检验与裁定分离 |
| 发起盘点 ∧ 审批盘点差异调整 | 盘点的独立复核 |
| 发起报废 ∧ 报废终审 ∧ 报废实物处置 | 报废三权分立 |
| 库存过账 ∧ 红字冲销审批 | 冲销需上级复核 |
| 物料编码创建 ∧ 物料生效审批 | 主数据双人复核 |

**数据范围**：沿用 `scope` 机制（`ALL / DEPT / PROJECT / SELF`）；新增行级规则：仓管仅可见/操作授权仓库，质检仅可见授权检验范围，跨仓调拨需双方仓库授权，非授权仓库数据接口返回空集或 403，不泄露明细。

### 15.4 页面需求与接口需求

- **页面需求**：各物料页面与按钮按权限码显隐（沿用 `vue-frontend/src/stores/user.js` 的 `canActOn`）；新增「仓库授权范围」「职责分离冲突检测」配置项于系统设置；越权访问统一展示 `403 PERMISSION_DENIED` 与所需权限码。
- **接口需求**：`GET /api/auth/permissions`、`GET /api/materials/permissions/matrix`、`GET/POST /api/users/user-permissions`（沿用现有用户权限接口扩展 7 个物料码）；All 物料接口经 `@materials_bp.before_request` 与 `require_material_perm()` 双重校验。

---

## 16. 模块十三：报表统计与看板

### 16.1 报表清单与口径

| 报表 | 现有/新增 | 核心字段 | 统计口径 | 权限 |
|---|---|---|---|---|
| 库存汇总 | 现有 `/reports/inventory-summary` | 物料、分类、仓库、数量、价值 | 按物料/仓库汇总 `inventories` | `material:view_reports` |
| 收发存台账 | 现有 `/reports/material-flow` | 日期、单据、类型、入库/出库/结存 | 按 `inventory_transactions` 期初 + 期间增减 = 期末 | 同上 |
| 库存预警报表 | 现有 `/reports/material-alerts` | 预警类型、级别、物料、当前值、阈值、状态 | 统一取自 `erp_inventory_alerts`（修复 D-01） | `material:inventory_view` |
| 库存价值/_TOP物料/周转率 | 现有 `/reports/inventory-value|top-materials|material-turnover` | 价值、TOP、周转天数 | 周转率 = 期间出库成本 / 平均库存金额；周转天数 = 期间天数 / 周转率 | `material:view_reports` |
| ERP 工作台 | 现有 `/erp/dashboard` | KPI、近 6 月采购销售趋势、TOP 物料、待办 | 沿用现有 KPI 并补充质检/预警指标 | `material:view` |
| 采购/销售/ABC/库龄 | 现有 `/erp/reports/{procurement,sales,abc,aging}` | 金额、ABC 分类、库龄分段 | 沿用现有算法（ABC 按累计价值 80/95/100） | `material:view_reports` |
| **齐套率报表** | 新增 | 工单/项目、应套数、齐套数、缺料明细、替代推荐 | 按 BOM 展开与可用量核算 | `material:view_reports` |
| **质检与不合格统计** | 新增 | IQC 批次数、合格率、直通率、缺陷 Top、让步率、MRB 处置分布 | 按 `erp_inspections`/`erp_nonconformities`；批次合格率 = 合格批次/送检批次 | `material:quality_view`/`view_reports` |
| **供应商绩效** | 新增 | 准时交付率、来料合格率、价格竞争力、退货率、综合评分 | 按供应商 × 期间，自动刷新 `erp_suppliers` 评分 | `material:view_reports` |
| **批次/序列号追溯台账** | 新增 | SN、批次、当前状态/位置、绑定对象、事件链 | 按 `erp_sn_events`/`erp_material_batches` | `material:trace_view` |
| **盘点差异分析** | 新增 | 盘点单、项数、差异项/量/金额、原因分布、闭环时长 | 按 `inventory_checks` + 调整单 | `material:view_reports` |
| **报废与损失统计** | 新增 | 报废单、原因、账面值、残值、净损失、责任部门 | 按 `erp_scrap_orders` | `material:view_reports` |
| **预警闭环率** | 新增 | 类型、产生/确认/消警数、平均响应时长 | 按 `erp_inventory_alerts` | `material:view_reports` |
| **呆滞与临期专项** | 新增 | 物料/批次、库龄/剩余效期、金额、处置建议 | 按 `erp_inventory_alerts` | `material:view_reports` |

### 16.2 统一报表口径约束

- 所有报表支持 `start_date/end_date`（北京自然日闭区间）、`warehouse_id`、`category_id`、`material_id`、`department/project_id` 过滤与分页 `clamp_pagination`。
- 金额一律 `Decimal(18,2)`、数量 `Decimal(18,3)`，导出 Excel 使用与 `/materials/export` 一致的样式与表头规范，文件名带导出时刻。
- 导出操作必须记审计日志 `export_material_report` 并记录筛选条件与行数。

### 16.3 角色职责 / 页面需求 / 接口需求

- **角色职责**：计划/采购/生产/仓储查看各自业务报表；财务查看库存价值、库龄、差异与报废损失；质量查看质检与供应商绩效；管理层通过看板查看 KPI 与趋势；敏感的成本与供应商报价报表仅 `material:view_reports` 授权可见，导出须审计。
- **页面需求**：升级 `/materials/dashboard` 与 `/materials/reports`（报表目录、维度筛选、图表/明细切换、导出），新增 `/materials/erp-reports` 页签覆盖齐套、质量、供应商绩效、追溯、盘点差异、报废与预警闭环；`/materials/report` 兼容原有入口。
- **接口需求**：清单见 §16.1 与 §19.1；分页与筛选沿用 `clamp_pagination`，统一返回 `rows/items + total`；权限 `material:view_reports`、`material:quality_view`、`material:trace_view`、`material:export`。

---

## 17. 模块十四：数据校验、异常处理与审计日志

### 17.1 统一数据校验规则

| 层级 | 规则示例 | 错误码 |
|---|---|---|
| 字段级 | 必填、长度、正则（编码/单号/SN）、数值精度、非负数、税率 `[0,100)`、枚举值、日期先后（`effective_from ≤ effective_to`） | `VALIDATION_ERROR` |
| 主数据级 | 编码唯一、分类末级、单位存在、模板必填参数齐备、停用前无在途、版本唯一生效、替代无环 | `MASTER_DATA_CONFLICT` |
| 单据级 | 明细至少一行、行 `quantity > 0`、`done_quantity ≤ quantity`、源/目标仓不同、库位归属仓库、状态允许流转、审批人非发起人 | `DOC_STATE_INVALID` |
| 库存级 | 可用量充足、批次余量充足、批次未过期/未冻结、`qc_status='released'`、SN 条数 = 数量且状态匹配、库位类型允许收发 | `INSUFFICIENT_STOCK` / `QC_BLOCKED` / `SN_MISMATCH` |
| 跨单据级 | 收货量 ≤ PO 未收量、领料量 ≤ 定额或走超领、退料量 ≤ 原发未退量、PR 转 PO 不超量、盘点差异审批后才过账 | `DOC_QTY_EXCEEDED` |
| 并发级 | 乐观锁 `version` 冲突、幂等键重复、仓库冻结、盘点冻结 | `CONCURRENCY_CONFLICT` / `SCOPE_FROZEN` |

统一响应格式：`{'error': '中文说明', 'code': 'ERROR_CODE', 'details': {...}}`，沿用现有 `PERMISSION_DENIED` 风格。

### 17.2 异常处理与冲销

| 异常场景 | 处理方式 |
|---|---|
| 库存不足 / 批次冻结 / SN 不匹配 | 事务整体回滚，返回具体物料、批次、可用量与建议替代料，不产生半张单据 |
| 单据保存时网络中断/重复提交 | `Idempotency-Key` 幂等返回原结果，不重复过账 |
| 已过账单据录入错误 | **红字冲销**：生成原单据的反向单据（`doc_type` 相同、数量为负、关联 `reversal_of`），经上级审批后过账；原单据与冲销单均不可删除；SN 按原路径逆向回退并写事件 |
| 采购到货数量/质量争议 | 走 IQC→NC→MRB，未裁决前库存冻结在 `quarantine`，不修改已生成 GR 的历史数量 |
| 调拨在途丢失/破损 | 调出/调入仓共同确认，走 `CHK` 或 `SCR` 调整，责任部门确认后审批 |
| 盘点差异 | 复盘 → 差异审批 → 调整单过账，禁止直接修改 `inventories.quantity` |
| 审批撤回/驳回 | 释放已生成的库存预留/冻结，单据回到可编辑态，保留审批轨迹 |
| 任务超时（质检/调拨/差异处理） | 预警引擎升级通知并抄送上级 |

### 17.3 审计日志

复用 `audit_logs(id, user_id, action, resource_type, resource_id, details, ip_address, user_agent, created_at)` 与 `api/audit.py:log_action()`；**所有物料写操作强制调用**，且 `details` 记录变更前/后关键字段快照（`before`/`after` JSON）。

**必须审计的事件清单**：

| 事件 `action` | `resource_type` | 触发点 |
|---|---|---|
| `create/update/disable_material`、`approve_material_version` | `material` / `material_version` | 主数据变更 |
| `create/update_substitute`、`create/update_bom` | `material_substitute` / `bom` | 技术与 BOM 变更 |
| `create/update_supplier`、`approve_qualification` | `supplier` | 供应商准入 |
| `submit/approve/reject/cancel_document` | `purchase_requisition` / `purchase_order` / `stock_document` / `scrap_order` | 审批动作 |
| `post_stock` / `reverse_stock` | `inventory_transaction` | 每一次库存过账与红字冲销（含 SN/批次） |
| `inspect_conclude` / `mrb_decision` | `inspection` / `nonconformity` | 质检判定与不合格处置 |
| `start_count` / `freeze_inventory` / `approve_check_variance` | `inventory_check` | 盘点冻结与差异调整 |
| `acknowledge_alert` / `resolve_alert` / `update_alert_rule` | `inventory_alert` | 预警处置 |
| `export_materials` / `export_material_report` / `import_materials` | `material_export` | 导入导出 |

**留存与合规**：审计日志与库存流水只增不改不删，保留 ≥ 3 年（可按合规要求延长）；`/api/audit/logs` 支持按 `action/resource_type/resource_id/user_id/时间` 检索，物料审计视图由 `material:view_reports` 或系统管理员授权访问。

### 17.4 角色职责 / 页面需求 / 接口需求

- **角色职责**：系统管理员维护校验规则与错误码字典；业务操作员按校验提示修正数据；仓储主管/财务审批红字冲销；审计员/系统管理员查阅 `audit_logs`，任何角色不得删除或修改审计记录与库存流水。
- **页面需求**：新增 `/materials/validation-rules`（规则启停与阈值配置，管理员）；单据提交失败时前端展示字段级错误定位与 `code/details`；`/audit/logs` 增加「物料审计」筛选视图与前后快照对比抽屉。
- **接口需求**：`GET /api/audit/logs`、`GET /api/audit/statistics`、`GET /api/materials/validation-rules`；错误响应统一为 `{'error': ..., 'code': ..., 'details': {...}}`；写操作由 `api/audit.py:log_action()` 统一落库。

---

## 18. 落地实施路线与改造清单

### 18.1 分阶段实施

| 阶段 | 范围 | 交付物与验收标准 |
|---|---|---|
| **P0 基线治理（1–2 周）** | 修复 D-01~D-09；统一 `post_stock()`；收敛两套过账；补唯一约束与乐观锁；建 `erp_stock_documents/items` 与审批/审计基础表；权限码与位数对齐 | 现有 28 张表可读可写；旧接口回归测试通过；库存可用量口径唯一；无物理删除流水 |
| **P1 业务闭环（3–5 周）** | 分类编码规范、主数据扩展、规格参数模板、版本/替代/BOM 版本；PR→PO→GR→IQC→IN；MR/OUT/RET/TRF；CHK 差异调整；SCR 报废；分级审批 | 端到端跑通「采购入库→领料→退料→调拨→盘点→报废」全链路；账实差异为 0；职责分离生效 |
| **P2 质量与追溯（3–4 周）** | IQC/OQC、NC/MRB、批次效期/MSL、SN 绑定与全链事件、正反向追溯与召回、预警规则与通知闭环 | IQC 不合格自动隔离并可闭环处置；任一 SN 可在 3 秒内查全链；12 类预警可自动触发与消警 |
| **P3 报表与优化（2–3 周）** | 14 类报表、看板、供应商绩效、齐套模拟、移动端扫码（PDA/小程序预留）、与 `mysql_migration_plan.md` 衔接完成 MySQL 切换 | 报表口径与库存台账对平；导出权限与审计齐全；性能测试通过 |

### 18.2 代码与数据库改造清单

| 层 | 文件/对象 | 改造内容 |
|---|---|---|
| 数据库 | `materials`、`material_categories`、`warehouses`、`locations`、`inventories`、`serial_numbers`、`erp_material_batches`、`erp_material_boms`/`_items`、`erp_suppliers`、`erp_supplier_materials`、`erp_purchase_orders`/`_items`、`inventory_checks`/`_details` | 按 §4–§12 增列、补唯一约束与索引；遵循 `mysql_migration_plan.md` 的 `utf8mb4` + InnoDB + `Decimal` 规范，不引入 SQLite 专有语法 |
| 数据库 | 新增 23 张 `erp_*` 表 | `erp_spec_templates`、`erp_spec_fields`、`erp_spec_values`、`erp_material_versions`、`erp_material_substitutes`、`erp_supplier_qualifications`、`erp_supplier_price_tiers`、`erp_purchase_order_changes`、`erp_stock_documents`、`erp_stock_document_items`、`erp_inspections`、`erp_inspection_items`、`erp_nonconformities`、`erp_mrb_decisions`、`erp_scrap_orders`、`erp_scrap_items`、`erp_sn_bindings`、`erp_sn_events`、`erp_alert_rules`、`erp_inventory_alerts`、`erp_approval_flows`、`erp_approval_instances`、`erp_approval_steps` |
| 模型 | `backend/models/materials_erp.py`、`backend/enhanced_app.py` | 扩展现有模型 + 新增 `backend/models/materials_quality.py`、`materials_flow.py`；在 `enhanced_app.py:3747` 的 `import models.materials_erp` 处一并导入以保证 `create_all()` 建表 |
| 服务 | 新增 `backend/services/stock_service.py`、`approval_material_service.py`、`alert_service.py` | 唯一过账服务、审批链、预警扫描（可接入定时任务） |
| 接口 | `backend/api/materials.py`、`materials_erp.py`、新增 `api/materials_flow.py`、`api/materials_quality.py` | 保留全部既有路由向后兼容；新增单据/质检/追溯/预警/审批接口；蓝图守卫与 `method_decorators` 补全新权限码 |
| 权限 | `backend/models/permissions.py`、`backend/utils/permission_guard.py`、`scripts/seed_position_permissions.py` | 新增 7 个权限码、职位矩阵与权限模板 |
| 前端 | `vue-frontend/src/router/index.js`、`services/materials.js`、`views/*` | 升级现有 21 个页面；新增参数模板、版本替代、领料/退料/调拨/报废、检验/不合格、预警规则、追溯召回、质量与供应商绩效页面；统一按钮权限与错误提示 |
| 测试 | `backend/tests/test_material_stock_regressions.py` 扩展 | 增加过账幂等、并发、超领、FEFO、SN 校验、盘点差异、MRB 处置、红字冲销、权限 SoD 回归用例 |

### 18.3 验收标准

1. **账实一致**：任意时点 `Σ(inventory_transactions 入库-出库) = Σ(inventories.quantity)`，盘点差异调整后为 0。
2. **口径唯一**：`available_qty = max(0, 合格现有量 - 有效预留 - 冻结)` 在库存页、领料、发货、齐套、预警、报表六处完全一致。
3. **流程闭环**：每类单据均可从创建→审批→执行→关闭/冲销完整走通，无「已审批未过账」「已过账无流水」「有差异无调整」。
4. **追溯完整**：任一 SN/批次可正向查到客户与工单、反向查到供应商与 IQC 记录。
5. **权责清晰**：12+7 个权限码与 SoD 约束经越权测试验证，跨仓库数据隔离有效。
6. **可审计**：所有写操作在 `audit_logs` 有前后快照，日志与流水不可物理删除。
7. **兼容性**：现有 `/api/materials/*` 路由与前端调用不破坏；MySQL 切换按既有迁移方案执行。

---

## 19. 附录：接口总表与状态字典

### 19.1 接口总表（统一前缀 `/api/materials`）

| 分组 | 方法与路径 | 权限码 | 说明 |
|---|---|---|---|
| 分类 | `GET/POST /categories`、`GET/PUT/DELETE /categories/{id}`、`GET /categories/{id}/next-code` | `material:category_manage` / `material:view` | 分类树与编码 |
| 规格参数 | `GET/POST/PUT /spec-templates`、`GET/PUT /materials/{id}/spec-values` | `material:category_manage` / `material:view` | 参数模板与值 |
| 物料 | `GET/POST /`、`GET/PUT/DELETE /{id}`、`POST /{id}/submit\|approve\|reject\|disable`、`GET/POST /export\|import` | `material:create/edit/delete/import/export/view` | 主数据生命周期 |
| 版本与替代 | `GET/POST /{id}/versions`、`POST /versions/{vid}/approve`、`GET/POST/PUT /substitutes` | `material:edit` / `material:view` | ECN 与替代 |
| BOM | `GET/POST /boms`、`GET/PUT/DELETE /boms/{id}`、`GET /boms/{id}/explode`、`GET /boms/kitting` | `material:category_manage`/`material:edit`/`material:view` | BOM 与齐套 |
| 供应商与采购 | `/units`、`/unit-conversions`、`/suppliers`、`/suppliers/{id}/qualifications`、`/supplier-materials`、`/requisitions`、`/purchase-orders`、`/purchase-orders/{id}/submit\|approve\|reject\|cancel\|receive\|change`、`/goods-receipts` | `material:view/create/edit/delete/inventory_edit/category_manage` | 沿用 ERP 路由并扩展 |
| 库存与单据 | `GET /inventory`、`GET /inventory/stats`、`GET/POST /transactions`、`GET/POST /stock-documents`、`GET/PUT /stock-documents/{id}`、`POST /stock-documents/{id}/submit\|approve\|post\|complete\|reverse` | `material:inventory_view/inventory_edit/approve` | 统一过账与冲销 |
| 盘点 | `GET/POST /inventory-checks`、`GET/PUT/DELETE /inventory-checks/{id}`、`POST /inventory-checks/{id}/freeze\|recheck\|approve-variance` | `material:inventory_view/inventory_edit/approve` | 盘点闭环 |
| 报废 | `GET/POST /scrap-orders`、`GET/PUT /scrap-orders/{id}`、`POST /scrap-orders/{id}/submit\|assess\|approve\|dispose` | `material:inventory_edit/approve/scrap_approve` | 报废处置 |
| 批次与 SN | `GET/POST /batches`、`GET/PUT/DELETE /batches/{id}`、`GET/POST/PUT/DELETE /serial-numbers`、`GET /serial-trace/{sn}`、`GET /batches/{batch_no}/trace`、`GET /recall-impact` | `material:serial_manage`/`material:trace_view`/`material:view` | 批次/SN/召回 |
| 质检与不合格 | `GET/POST /inspections`、`GET/PUT /inspections/{id}`、`POST /inspections/{id}/conclude`、`GET/POST /nonconformities`、`POST /nonconformities/{id}/mrb-decision` | `material:quality_view/quality_edit/quality_approve` | IQC/MRB |
| 预警 | `GET /alerts`、`GET/PUT /alert-rules`、`POST /alerts/{id}/acknowledge\|resolve\|ignore`、`GET /alerts/history` | `material:inventory_view/alert_manage` | 预警闭环 |
| 审批 | `GET /approvals/pending`、`POST /approvals/{id}/approve\|reject\|transfer` | `material:approve` | 通用审批 |
| 报表 | `/reports/inventory-summary\|material-flow\|material-alerts\|inventory-value\|top-materials\|material-turnover\|kitting\|quality\|supplier-performance\|trace\|check-variance\|scrap\|alert-closure`、`/erp/dashboard`、`/erp/reports/{type}` | `material:view_reports`/`material:trace_view`/`material:quality_view` | 14 类报表 |

### 19.2 状态字典（全系统收敛）

| 对象 | 枚举值 |
|---|---|
| 物料状态 | `draft / pending / active / inactive / discontinued / obsolete` |
| 通用单据状态 | `draft / pending / approved / partial / completed / rejected / cancelled / void`（调拨增 `in_transit`；盘点增 `counting / reviewing / pending_approval`；报废增 `pending_tech / disposed / scrapped`） |
| 库存行质检状态 | `released / pending / blocked / nonconforming` |
| 批次状态 | `active / expired / blocked / scrapped / recalled`（`lock_status: none / quality_hold / recall / expiry_hold`） |
| 序列号状态 | `in_stock / reserved / in_use / shipped / rma / repair / quarantined / scrapped`（旧值 `available → in_stock` 迁移） |
| 检验状态 | `pending / inspecting / qualified / unqualified / concession / pending_mrb` |
| 不合格品状态 | `open / quarantined / mrb_pending / decision_made / disposed / closed` |
| 预警状态 | `active / acknowledged / resolved / ignored` |
| 审批实例/步骤 | 实例 `running / approved / rejected / cancelled`；步骤 `waiting / approved / rejected / skipped / transferred` |
| 供应商状态 | `draft / pending / qualified / active / suspended / blacklisted` |

---

> **实施声明**：本方案以现有 28 张物料表、12 个权限码与 `/api/materials` 路由为基线，凡「新增」对象均沿用 `erp_` 前缀与既有精度/时间/编号/权限体系；凡「扩展」对象均保证向后兼容并配套迁移脚本。所有新增表须符合 `docs/mysql_migration_plan.md` 的 MySQL 8.0 规范，避免引入 SQLite 专有语法，确保方案与既有架构一致、可直接落地。
