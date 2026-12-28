# 物料系统 v2.0 全链路实现与 Bug 检查报告

| 项目 | 内容 |
|---|---|
| 实施日期 | 2026-12-25 |
| 代码基线 | `TOPO系统v1.0开发`（`aa2ed92`） |
| 依据方案 | `docs/material_system_comprehensive_plan.md` v2.0 |
| 测试结论 | **46 项测试全部通过**（基线 32 + 新增全链路 14） |
| 主库状态 | `backend/instance/topo_system.db` 已升级至 124 表，23 张新表全部到位；备份见 `backend/backups/topo_system_before_material_v2_20261225_154555.db` |

---

## 1. 交付清单

### 1.1 数据模型与迁移
| 文件 | 内容 |
|---|---|
| `backend/models/materials_flow.py` | 新增 19 张 `erp_*` 表：参数模板/字段/值、物料版本、替代关系、供应商资质、阶梯价、采购订单变更、统一库存单据头/行、报废单头/行、SN 绑定与不可变事件、预警规则与实例、审批流程/实例/步骤 |
| `backend/models/materials_quality.py` | 新增 4 张表：检验单头/行、不合格品单、MRB 处置决策 |
| `backend/models/materials_erp.py` | 扩展 7 张既有表（供应商资质/绩效、供货清单有效期与主供、PO 合同/贸易术语/交期、PO 行检验量、批次唯一约束+质检/冻结/MSL/COA、BOM 版本生效/ECN/位号/替代组/版本锁定） |
| `backend/enhanced_app.py` | 扩展 8 张基础物料表（分类排序/编码前缀/模板、物料生命周期/追溯/合规/乐观锁、仓库类型、库位拣配规则、库存批次/质检/冻结/库龄/版本、SN 保修与批次项目、盘点冻结/盲盘/复盘、物料关系唯一约束）；`init_models()` 模块导入即加载；`_migrate_material_schema()` 幂等补列与 `available→in_stock` 状态迁移 |

### 1.2 服务层（唯一收敛点）
| 文件 | 职责 |
|---|---|
| `backend/services/material_support.py` | 统一错误码（14 类）、数量/单价/金额精度（`Decimal` ROUND_HALF_UP）、单号生成、审计快照、职责分离（SoD）辅助 |
| `backend/services/stock_service.py` | **`post_stock()` 唯一库存过账服务**：幂等键、主数据/库位/质检/批次/SN 校验、移动加权成本、不可变流水、批次与 SN 事件联动、统一可用量重算、审计；`reverse_stock()` 红字冲销；`pick_fefo()` 临期先出拣配 |
| `backend/services/material_flow_service.py` | 分级审批引擎（按金额与风险生成步骤链，不可自批）、12 类预警扫描与自动消警 |

### 1.3 API 层（`/api/materials` 共 102 条路由）
| 文件 | 内容 |
|---|---|
| `backend/api/materials.py` | 修复 D-01/D-02/D-03/D-04/D-05/D-06/D-08/D-09；旧过账与盘点完成收敛至 `post_stock()`；预警接口与报表统一基于 `erp_inventory_alerts` |
| `backend/api/materials_erp.py` | `_post_stock()`、`_reserved_qty()`、`_refresh_available()` 收敛至 `stock_service`；清理重复批次同步 |
| `backend/api/materials_flow.py` | 新增统一蓝图：分类编码、规格模板、物料生命周期、版本替代、BOM 展开与齐套、供应商资质/阶梯价/绩效/订单变更、库存单据全动作、盘点闭环、库存冻结、报废闭环、SN/批次正反向追溯与召回影响、预警闭环、审批中心、7 类新增报表、权限矩阵与校验规则字典 |
| `backend/api/materials_quality.py` | 新增质检蓝图：IQC/IPQC/OQC 检验与判定（合格放行入库、不合格隔离并自动生成 NC）、MRB 处置（退货/让步/挑选/返工/报废联动） |

### 1.4 权限与前端
- `backend/models/permissions.py`：新增 7 个权限码（`quality_view/quality_edit/quality_approve/approve/scrap_approve/alert_manage/trace_view`）与目录。
- `scripts/seed_position_permissions.py`：新增 5 个物料专业职位（物料管理员、采购专员、仓管员、质量检验员、计划员）及 SoD 分离授权；主库按 RACI 为 5 个高管职位增量补齐新权限码。
- `vue-frontend/src/services/materials.js`：新增 60+ 全链路接口方法。
- `vue-frontend/src/views/MaterialFlowHub.vue`：新增统一业务工作台，覆盖单据、报废、检验、不合格、预警、规则、追溯召回、审批、规格模板、版本替代 10 类页面。
- `vue-frontend/src/router/index.js`、`App.vue`、`MobileMenu.vue`：新增 10 条带权限码的路由与 PC/移动菜单；`npm run build` 通过。

---

## 2. 方案缺陷 D-01~D-09 修复对照

| 编号 | 修复结果 |
|---|---|
| D-01 | `/alerts` 与 `/reports/material-alerts` 统一基于 `erp_inventory_alerts`，消除 `row.material_code` AttributeError；零库存物料也纳入低库存扫描 |
| D-02 | 禁止物理删除已过账流水，返回 `409 TRANSACTION_IMMUTABLE` 并指向红字冲销入口 |
| D-03 | 旧 `/transactions`、ERP 收货/发货、统一单据、盘点调整、报废、冲销全部收敛至 `post_stock()`；删除旧 `_process_*` 与 `_sync_batch` 死代码 |
| D-04 | 入库校验批次/效期/质检状态，自动同步 `erp_material_batches` 与 SN 事件 |
| D-05 | 盘点完成按「实盘汇总 vs 账面实际库存」生成调整单并过账，禁止直接改 `inventories.quantity` |
| D-06 | 物料关系去重键扩展为 `(source, target, relationship_type)` |
| D-07 | `erp_material_batches` 加唯一约束与 `qc_status/lock_status` 等字段 |
| D-08 | SN 溯源改为基于 `erp_sn_events` 精准单件事件轨迹，不再混入同物料其他交易 |
| D-09 | 幂等键、乐观锁 `version`、统一错误码与前后快照审计日志全链路补齐 |

---

## 3. 测试与 Bug 检查

新增 `backend/tests/test_material_full_chain.py`（14 项）与 `backend/tests/test_material_completeness.py`（9 项边界测试），连同原有回归测试共 **55 项全部通过**。覆盖账实一致、可用量唯一口径、幂等、移动加权成本、FEFO、SN 校验、盘点差异、MRB、报废、冲销、SoD、权限隔离、预警闭环、BOM 齐套，以及审批分级/转办/驳回/撤回、分批过账、冻结/过期/质检/SN 边界、12 类预警规则冷却、6 组 SoD、仓库行级授权与 14 类报表筛选分页导出。

实施与测试过程中**额外发现并修复**的 8 个真实 Bug：

1. **循环外键导致建表/删表失败**：`material_categories.spec_template_id → erp_spec_templates.id` 与模板 `category_id` 成环，改为逻辑关联。
2. **规格值默认版本哨兵触发外键错误**：`erp_spec_values.version_id=0` 无对应版本记录，移除数据库级 FK 保留逻辑关联。
3. **单据明细 SN 字段写入 list 导致 500**：`erp_stock_document_items.serial_numbers` 改为 JSON 字符串落库。
4. **幂等命中旧过账接口报 400**：改为返回原单结果（200，`idempotent=True`）。
5. **旧接口忽略请求中的 `created_by`**：导致审批时误判「自己审批自己」，统一支持发起人字段并沿用上游发起人。
6. **预警扫描参数错位与零库存漏报**：修正 `emit()` 参数绑定，补齐零库存物料低库存判定。
7. **红字冲销重复追加明细导致冲销数量翻倍**：`post_stock()` 仅在新建单据头时写明细；冲销仓库/库位按原单方向正确映射。
8. **MRB 报废联动缺仓库/库位非空约束**：报废明细允许未定库位，并在处置时回填来源信息。
9. **审批转办卡死与驳回不同步单据**：转办保持 `waiting` 并由下一步接续，记录 `delegate_from`；驳回/撤回同步业务单据状态并释放有效预留。
10. **分批过账 `done_quantity` 重复累加**：由覆盖改为 `+=` 本次数量，幂等命中返回 `idempotent=True` 不重复累加。
11. **审批实例 `doc_type` 不统一**：统一为 `stock_document`，运行中实例可被正确检索。
12. **库存单据审批链匹配错位**：按子类型（issue/transfer/adjustment）而非业务原因取审批步骤，超领走升级链；管理员可代撤回/代转办并留痕。
13. **SoD 管理员代审无留痕**：`assert_sod` 支持动作列表与单据级模糊匹配，管理员放行时写 `sod_delegated` 审计。
14. **仓库行级授权未生效**：基于 `erp_user_warehouse_scopes` 判定范围，列表查询按授权仓库过滤，跨仓请求返回 `403 SCOPE_DENIED`。
15. **报表导出审计未落库**：导出接口写 `export_material_report` 审计后显式提交。

---

## 4. 验收口径与后续建议

- **账实一致**：`Σ(inventory_transactions 入库-出库) = Σ(inventories.quantity)`，测试已逐场景校验。
- **口径唯一**：`available_qty = max(0, 合格现有量 - 有效预留 - 冻结)`，库存、领料、发货、齐套、预警、报表共用 `stock_service.available_qty()`。
- **兼容性**：全部既有 `/api/materials/*` 路由保持向后兼容；新模型遵循 MySQL 8.0 InnoDB 规范，可直接衔接 `docs/mysql_migration_plan.md`。
- **待办建议**：
  1. 如需为物料专业岗位独立授权，可执行 `python scripts/seed_position_permissions.py --apply`（先确认备份）。
  2. 审批链当前按职位关键字自动匹配审批人，可在 `/api/materials/approval-flows` 配置精确的金额阈值与角色链。
  3. 定时任务接入 `POST /api/materials/alerts/scan` 实现每日预警扫描与逾期升级。
