# -*- coding: utf-8 -*-
"""按「权限码 + 数据范围」重建 positions 表配置。

核心原则
--------
1. 职位只承载「权限码 + 数据范围(scope)」，只有 超级管理员 / 系统管理员 两个职位允许 is_admin=1。
2. 其余全部职位 is_admin=0，经理类职位 is_manager=1（仅用于「不得修改同级或更高职位的人」这一条）。
3. permissions 存 JSON 数组，元素两种写法：
      "bug:view"              使用职位默认 scope
      "bug:edit@ASSIGNED"     显式覆盖该条权限的数据范围
   scope 取值：ALL / DEPT / PROJECT / ASSIGNED / SELF
4. 同时修复历史脏数据：'all'、双重编码字符串、[] 空数组。

用法
----
    python scripts/seed_position_permissions.py            # dry-run，只打印差异
    python scripts/seed_position_permissions.py --apply     # 写库（先备份）
"""

import argparse
import json
import os
import shutil
import sqlite3
import sys
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       'backend', 'instance', 'topo_system.db')

# ---------------------------------------------------------------------------
# 模块集合
# ---------------------------------------------------------------------------
M_DEFAULT12 = ["module:dashboard", "module:todo", "module:plan", "module:attendance",
               "module:project", "module:bug", "module:requirement", "module:test",
               "module:risk", "module:department", "module:activity", "module:knowledge"]
M_ALL17 = M_DEFAULT12 + ["module:material", "module:contract",
                         "module:user", "module:settings", "module:monitoring"]
M_BASE8 = ["module:dashboard", "module:todo", "module:plan", "module:attendance",
           "module:project", "module:bug", "module:knowledge", "module:activity"]

# ---------------------------------------------------------------------------
# 共用权限片段（均为真实存在的权限码，已对照 models/permissions.py 校验）
# ---------------------------------------------------------------------------
SELF_SERVICE = [
    "todo:view@SELF", "todo:handle@SELF", "plan:view@SELF", "plan:task_create@SELF",
    "plan:task_edit@SELF", "plan:task_delete@SELF",
    "attendance:view@SELF", "attendance:clock_in@SELF", "attendance:clock_out@SELF",
    "attendance:leave_apply@SELF", "attendance:overtime_apply@SELF",
    "knowledge:view@ALL", "knowledge:article_create@SELF", "knowledge:comment@SELF",
    "activity:view@ALL", "activity:create@SELF",
]

READ_CROSS = [
    "department:view", "department:member_view", "statistics:view", "worklog:view",
]

# 项目内工程师的通用读/写面
def engineer_grants(extra=None):
    g = [
        "project:view@PROJECT",
        "requirement:view@PROJECT", "requirement:item_create@PROJECT",
        "requirement:item_edit@SELF", "requirement:doc_create@PROJECT",
        "requirement:doc_edit@SELF", "requirement:comment@PROJECT",
        "bug:view@PROJECT", "bug:create@PROJECT", "bug:edit@ASSIGNED",
        "bug:resolve@ASSIGNED", "bug:comment@PROJECT",
        "bug:upload_attachment@PROJECT", "bug:download_attachment@PROJECT",
        "risk:view@PROJECT",
        "task:view@PROJECT", "task:update_status@ASSIGNED",
        "worklog:create@SELF", "worklog:view@SELF", "worklog:edit@SELF",
        "test:view@PROJECT",
    ]
    return g + list(extra or [])

# 部门经理通用面
def dept_manager_grants(domain=None, extra=None):
    g = [
        "project:view@DEPT", "project:create@DEPT", "project:edit@DEPT",
        "project:view_statistics@DEPT", "project:export@DEPT", "project:assign_member@DEPT",
        "task:view@DEPT", "task:create@DEPT", "task:assign@DEPT", "task:update_status@DEPT",
        "worklog:view@DEPT", "worklog:review@DEPT",
        "attendance:view@DEPT", "attendance:leave_approve@DEPT",
        "attendance:overtime_approve@DEPT", "attendance:report@DEPT",
        "knowledge:view@DEPT", "knowledge:article_review@DEPT",
        "contract:view@DEPT", "contract:view_statistics@DEPT",
        "risk:view@DEPT", "risk:create@DEPT", "risk:edit@DEPT", "risk:view_matrix@DEPT",
    ]
    g += domain or []
    return g + list(extra or [])

SOFTWARE_DOMAIN = [
    "requirement:view@DEPT", "requirement:doc_create@DEPT", "requirement:doc_edit@DEPT",
    "requirement:doc_review@DEPT", "requirement:item_create@DEPT",
    "requirement:item_edit@DEPT", "requirement:comment@DEPT",
    "requirement:view_matrix@DEPT", "requirement:export@DEPT",
    "bug:view@DEPT", "bug:create@DEPT", "bug:edit@DEPT", "bug:assign@DEPT",
    "bug:resolve@DEPT", "bug:close@DEPT", "bug:reopen@DEPT", "bug:comment@DEPT",
    "bug:view_statistics@DEPT", "bug:export@DEPT",
    "test:view@DEPT", "test:suite_create@DEPT", "test:suite_edit@DEPT",
    "test:case_create@DEPT", "test:case_edit@DEPT", "test:view_report@DEPT",
]

TEST_DOMAIN = [
    "test:view@DEPT", "test:suite_create@DEPT", "test:suite_edit@DEPT",
    "test:case_create@DEPT", "test:case_edit@DEPT", "test:case_review@DEPT",
    "test:execution_create@DEPT", "test:execution_edit@DEPT",
    "test:result_submit@DEPT", "test:view_report@DEPT", "test:export@DEPT",
    "bug:view@DEPT", "bug:create@DEPT", "bug:edit@DEPT", "bug:assign@DEPT",
    "bug:resolve@DEPT", "bug:close@DEPT", "bug:reopen@DEPT", "bug:comment@DEPT",
    "bug:view_statistics@DEPT", "bug:export@DEPT",
    "requirement:view@DEPT", "requirement:doc_review@DEPT",
]

HR_DOMAIN = [
    "user:view@DEPT", "user:create@DEPT", "user:edit@DEPT", "user:disable@DEPT",
    "user:reset_password@DEPT", "user:export@DEPT",
    "attendance:view@DEPT", "attendance:manage@DEPT", "attendance:shift_manage@DEPT",
    "attendance:user_shift_assign@DEPT", "attendance:exception_handle@DEPT",
    "attendance:exception_approve@DEPT", "attendance:leave_approve@DEPT",
    "attendance:overtime_approve@DEPT", "attendance:report@DEPT", "attendance:export@DEPT",
]

MARKET_DOMAIN = [
    "contract:view@DEPT", "contract:create@SELF", "contract:edit@SELF",
    "contract:export@SELF", "contract:view_statistics@DEPT",
    "material:view@ALL", "material:inventory_view@ALL",
]

# 高管只读面（scope=ALL，无 :delete / :edit）
EXEC_READ = [
    "project:view@ALL", "project:view_statistics@ALL", "project:export@ALL",
    "requirement:view@ALL", "requirement:view_matrix@ALL", "requirement:export@ALL",
    "bug:view@ALL", "bug:view_statistics@ALL", "bug:export@ALL",
    "test:view@ALL", "test:view_report@ALL", "test:export@ALL",
    "risk:view@ALL", "risk:view_matrix@ALL", "risk:view_statistics@ALL",
    "contract:view@ALL", "contract:view_finance@ALL", "contract:view_statistics@ALL",
    "material:view@ALL", "material:inventory_view@ALL", "material:view_reports@ALL",
    "material:quality_view@ALL", "material:trace_view@ALL",
    "attendance:view@ALL", "attendance:report@ALL",
    "department:view@ALL", "department:member_view@ALL",
    "statistics:view@ALL", "data:export@ALL", "audit:view@ALL", "audit:export@ALL",
    "worklog:view@ALL", "worklog:review@ALL",
    "knowledge:view@ALL", "activity:view@ALL",
]
EXEC_APPROVE = [
    "contract:approve@ALL", "attendance:leave_approve@ALL",
    "attendance:overtime_approve@ALL", "attendance:exception_approve@ALL",
    "worklog:review@ALL",
    "material:approve@ALL", "material:scrap_approve@ALL", "material:quality_approve@ALL",
]

# 物料专业职位权限片段（SoD：制单/质检/审批/终审分离）
MAT_BASE_READ = [
    "material:view@ALL", "material:inventory_view@ALL", "material:view_reports@ALL",
    "material:quality_view@ALL", "material:trace_view@ALL",
]
MAT_MASTER = MAT_BASE_READ + [
    "material:category_manage@ALL", "material:create@ALL", "material:edit@ALL",
    "material:delete@ALL", "material:alert_manage@ALL", "material:export@ALL",
    "material:approve@ALL",
]
MAT_PURCHASE = MAT_BASE_READ + [
    "material:create@ALL", "material:edit@ALL", "material:export@ALL",
    "material:alert_manage@ALL",
]
MAT_WAREHOUSE = MAT_BASE_READ + [
    "material:warehouse_manage@ALL", "material:inventory_edit@ALL",
    "material:serial_manage@ALL", "material:create@ALL", "material:edit@ALL",
    "material:import@ALL", "material:export@ALL",
]
MAT_QUALITY = MAT_BASE_READ + [
    "material:quality_edit@ALL", "material:quality_approve@ALL",
    "material:serial_manage@ALL", "material:export@ALL",
]
MAT_PLAN = MAT_BASE_READ + [
    "material:alert_manage@ALL", "material:export@ALL", "material:approve@ALL",
]

# ---------------------------------------------------------------------------
# 19 个职位的配置（「经理」重复条目已删除，统一由「部门经理」承载）
# ---------------------------------------------------------------------------
POSITION_PLANS = {
    # ---- L0 / L1：唯一允许 is_admin=1 的两个职位 ----
    "超级管理员": dict(tier="L0", is_admin=1, is_manager=0, scope="ALL",
                    modules=M_ALL17, grants=[],
                    note="最高权限。真正的豁免靠 users.is_super_admin；permissions 置空由 is_platform_admin 短路。"),
    "系统管理员": dict(tier="L1", is_admin=1, is_manager=0, scope="ALL",
                    modules=M_ALL17, grants=[],
                    note="系统运维专属：配置、用户、审计、监控。不再自动获得业务数据修改权。"),

    # ---- L1 高管：全量只读，不含 delete / edit ----
    "董事长": dict(tier="L1", is_admin=0, is_manager=1, scope="ALL",
                 modules=M_ALL17, grants=EXEC_READ,
                 note="仅看全局，不参与审批与修改。"),
    "总经理": dict(tier="L1", is_admin=0, is_manager=1, scope="ALL",
                 modules=M_ALL17, grants=EXEC_READ + EXEC_APPROVE,
                 note="全局只读 + 合同/考勤/工时审批。"),
    "副总经理": dict(tier="L1", is_admin=0, is_manager=1, scope="ALL",
                  modules=M_ALL17, grants=EXEC_READ + EXEC_APPROVE,
                  note="同总经理；如需缩小到分管部门，把 @ALL 改为 @DEPT。"),

    # ---- L2 中层管理：DEPT ----
    "软件部经理": dict(tier="L2", is_admin=0, is_manager=1, scope="DEPT",
                   modules=M_DEFAULT12, grants=dept_manager_grants(SOFTWARE_DOMAIN),
                   note="本部门业务全流程；不含 user:* / system:* / project:delete / bug:delete。"),
    "测试部经理": dict(tier="L2", is_admin=0, is_manager=1, scope="DEPT",
                   modules=M_DEFAULT12, grants=dept_manager_grants(TEST_DOMAIN),
                   note="测试域全流程 + 缺陷读改。"),
    "FPGA经理": dict(tier="L2", is_admin=0, is_manager=1, scope="DEPT",
                  modules=M_DEFAULT12, grants=dept_manager_grants(SOFTWARE_DOMAIN + ["code:submit@DEPT"]),
                  note="同软件部经理，附加代码提交。"),
    "人事经理": dict(tier="L2", is_admin=0, is_manager=1, scope="DEPT",
                  modules=["module:dashboard", "module:todo", "module:plan", "module:attendance",
                           "module:project", "module:department", "module:user",
                           "module:knowledge", "module:activity"],
                  grants=HR_DOMAIN + ["department:view@ALL", "department:member_view@ALL",
                                      "project:view@ALL", "statistics:view@ALL",
                                      "data:export@DEPT", "worklog:view@DEPT"],
                  note="人事域全流程 + 部门/项目只读。"),
    "部门经理": dict(tier="L2", is_admin=0, is_manager=1, scope="DEPT",
                  modules=M_DEFAULT12, grants=dept_manager_grants(),
                  note="通用部门管理，不绑定具体业务域。"),
    # 注：「经理」职位已删除（与「部门经理」重复），不再作为可配置职位存在。

    # ---- L3 项目经理：PROJECT ----
    "项目经理": dict(tier="L3", is_admin=0, is_manager=1, scope="PROJECT",
                 modules=M_DEFAULT12,
                 grants=[
                     "project:create@SELF", "project:view@PROJECT", "project:edit@PROJECT",
                     "project:assign_member@PROJECT", "project:remove_member@PROJECT",
                     "project:manage_settings@PROJECT", "project:view_statistics@PROJECT",
                     "project:export@PROJECT",
                     "requirement:view@PROJECT", "requirement:doc_create@PROJECT",
                     "requirement:doc_edit@PROJECT", "requirement:doc_review@PROJECT",
                     "requirement:doc_version@PROJECT", "requirement:item_create@PROJECT",
                     "requirement:item_edit@PROJECT", "requirement:item_delete@PROJECT",
                     "requirement:comment@PROJECT", "requirement:link@PROJECT",
                     "requirement:view_matrix@PROJECT", "requirement:export@PROJECT",
                     "bug:view@PROJECT", "bug:create@PROJECT", "bug:edit@PROJECT",
                     "bug:assign@PROJECT", "bug:resolve@PROJECT", "bug:close@PROJECT",
                     "bug:reopen@PROJECT", "bug:comment@PROJECT",
                     "bug:view_statistics@PROJECT", "bug:export@PROJECT",
                     "test:view@PROJECT", "test:suite_create@PROJECT", "test:suite_edit@PROJECT",
                     "test:case_create@PROJECT", "test:case_edit@PROJECT",
                     "test:execution_create@PROJECT", "test:result_submit@PROJECT",
                     "test:view_report@PROJECT",
                     "risk:view@PROJECT", "risk:create@PROJECT", "risk:edit@PROJECT",
                     "risk:view_matrix@PROJECT", "risk:view_statistics@PROJECT",
                     "task:view@PROJECT", "task:create@PROJECT", "task:edit@PROJECT",
                     "task:assign@PROJECT", "task:update_status@PROJECT",
                     "worklog:view@PROJECT", "worklog:review@PROJECT",
                     "attendance:view@PROJECT", "attendance:leave_approve@PROJECT",
                     "knowledge:view@PROJECT", "knowledge:article_create@PROJECT",
                     "knowledge:article_edit@SELF",
                 ] + SELF_SERVICE,
                 note="仅 owner/manager/成员所在项目；不含 project:delete、user:*、system:*。"),

    # ---- L4a 高级工程师：PROJECT ----
    "高级软件工程师": dict(tier="L4a", is_admin=0, is_manager=0, scope="PROJECT",
                     modules=M_DEFAULT12,
                     grants=engineer_grants([
                         "bug:close@PROJECT", "bug:reopen@PROJECT",
                         "test:execution_create@PROJECT", "test:result_submit@ASSIGNED",
                         "code:submit@PROJECT",
                         "requirement:doc_review@PROJECT", "knowledge:article_edit@SELF",
                     ]) + SELF_SERVICE,
                     note="项目内缺陷处理与代码提交；不能删除缺陷。"),
    "高级测试工程师": dict(tier="L4a", is_admin=0, is_manager=0, scope="PROJECT",
                     modules=M_DEFAULT12,
                     grants=[
                         "project:view@PROJECT", "requirement:view@PROJECT",
                         "bug:view@PROJECT", "bug:create@PROJECT", "bug:comment@PROJECT",
                         "bug:reopen@PROJECT", "bug:view_statistics@PROJECT",
                         "test:view@PROJECT", "test:suite_create@PROJECT", "test:suite_edit@PROJECT",
                         "test:case_create@PROJECT", "test:case_edit@PROJECT",
                         "test:case_review@PROJECT", "test:execution_create@PROJECT",
                         "test:execution_edit@PROJECT", "test:result_submit@PROJECT",
                         "test:view_report@PROJECT", "test:export@PROJECT",
                         "task:view@PROJECT", "task:update_status@ASSIGNED",
                         "risk:view@PROJECT", "worklog:create@SELF", "worklog:view@SELF",
                         "knowledge:article_edit@SELF",
                     ] + SELF_SERVICE,
                     note="测试用例/套件/执行全流程；缺陷只提单不改他人。"),

    # ---- L4b 基层工程师：SELF（读 PROJECT） ----
    "软件工程师": dict(tier="L4b", is_admin=0, is_manager=0, scope="SELF",
                   modules=M_BASE8 + ["module:requirement", "module:test", "module:risk"],
                   grants=engineer_grants() + SELF_SERVICE,
                   note="读项目内数据，写仅限本人/指派；无 bug:delete。"),
    "测试工程师": dict(tier="L4b", is_admin=0, is_manager=0, scope="SELF",
                   modules=M_BASE8 + ["module:requirement", "module:test", "module:risk"],
                   grants=[
                       "project:view@PROJECT", "requirement:view@PROJECT",
                       "bug:view@PROJECT", "bug:create@PROJECT", "bug:comment@PROJECT",
                       "bug:upload_attachment@PROJECT", "bug:download_attachment@PROJECT",
                       "test:view@PROJECT", "test:case_create@PROJECT", "test:case_edit@SELF",
                       "test:suite_create@PROJECT", "test:execution_create@PROJECT",
                       "test:execution_edit@SELF", "test:result_submit@ASSIGNED",
                       "task:view@PROJECT", "task:update_status@ASSIGNED",
                       "risk:view@PROJECT", "worklog:create@SELF", "worklog:view@SELF",
                   ] + SELF_SERVICE,
                   note="执行测试、提交结果；用例编辑限本人创建。"),
    "FPGA工程师": dict(tier="L4b", is_admin=0, is_manager=0, scope="SELF",
                   modules=M_BASE8 + ["module:requirement", "module:test", "module:risk"],
                   grants=engineer_grants(["code:submit@PROJECT"]) + SELF_SERVICE,
                   note="同软件工程师，附加代码提交。"),

    # ---- L4b 职能专员 ----
    "人事专员": dict(tier="L4b", is_admin=0, is_manager=0, scope="DEPT",
                  modules=["module:dashboard", "module:todo", "module:plan", "module:attendance",
                           "module:department", "module:user", "module:knowledge", "module:activity"],
                  grants=[
                      "user:view@DEPT", "user:create@DEPT", "user:edit@DEPT",
                      "user:reset_password@DEPT",
                      "attendance:view@DEPT", "attendance:manage@DEPT",
                      "attendance:leave_approve@DEPT", "attendance:overtime_approve@DEPT",
                      "attendance:exception_handle@DEPT", "attendance:report@DEPT",
                      "attendance:shift_manage@DEPT",
                      "department:view@ALL", "statistics:view@ALL", "data:export@DEPT",
                  ] + SELF_SERVICE,
                  note="考勤与员工信息维护；不含 user:delete / system:*。"),
    "市场专员": dict(tier="L4b", is_admin=0, is_manager=0, scope="SELF",
                  modules=["module:dashboard", "module:todo", "module:plan", "module:attendance",
                           "module:project", "module:contract", "module:material",
                           "module:knowledge", "module:activity"],
                  grants=MARKET_DOMAIN + SELF_SERVICE + ["project:view@PROJECT",
                                                         "department:view@ALL"],
                  note="合同自建自改，物料只读。"),

    # ---- L4c 兜底 ----
    "普通用户": dict(tier="L4c", is_admin=0, is_manager=0, scope="SELF",
                 modules=M_BASE8,
                 grants=[
                     "project:view@PROJECT", "bug:view@PROJECT", "bug:create@PROJECT",
                     "bug:comment@PROJECT", "task:view@PROJECT",
                     "attendance:clock_in@SELF", "attendance:clock_out@SELF",
                     "attendance:leave_apply@SELF", "attendance:overtime_apply@SELF",
                     "todo:view@SELF", "todo:handle@SELF", "plan:view@SELF",
                     "knowledge:view@ALL", "activity:view@ALL", "department:view@ALL",
                 ],
                 note="最小可用集；也是「无职位用户」的兜底口径。"),

    # ---- 物料专业职位（v2.0，职责分离 SoD） ----
    "物料管理员": dict(tier="L3", is_admin=0, is_manager=0, scope="ALL",
                  modules=M_DEFAULT12 + ["module:material"],
                  grants=MAT_MASTER + SELF_SERVICE,
                  note="分类编码、规格模板、版本/替代/BOM 发布与物料生效审批；不负责实物收发。"),
    "采购专员": dict(tier="L4a", is_admin=0, is_manager=0, scope="ALL",
                 modules=M_DEFAULT12 + ["module:material"],
                 grants=MAT_PURCHASE + SELF_SERVICE,
                 note="PR/PO/供应商资料维护与跟单；无 PO 终审权（SoD）。"),
    "仓管员": dict(tier="L4a", is_admin=0, is_manager=0, scope="ALL",
                modules=M_DEFAULT12 + ["module:material"],
                grants=MAT_WAREHOUSE + SELF_SERVICE,
                note="仓库/库位、收发、退料、调拨、盘点执行；无审批权（SoD）。"),
    "质量检验员": dict(tier="L4a", is_admin=0, is_manager=0, scope="ALL",
                  modules=M_DEFAULT12 + ["module:material"],
                  grants=MAT_QUALITY + SELF_SERVICE,
                  note="IQC/IPQC/OQC 检验与质量裁定；不参与实物收发。"),
    "计划员": dict(tier="L4a", is_admin=0, is_manager=0, scope="ALL",
                modules=M_DEFAULT12 + ["module:material"],
                grants=MAT_PLAN + SELF_SERVICE,
                note="预警规则、齐套与采购计划、盘点差异复核。"),
}

# 允许 is_admin=1 的职位白名单
ADMIN_POSITIONS = {"超级管理员", "系统管理员"}


def normalize(raw):
    """把历史脏数据统一成 (list, 问题描述)。"""
    if raw is None:
        return [], "NULL"
    if isinstance(raw, list):
        return raw, None
    s = str(raw).strip()
    if s in ("", "[]"):
        return [], None
    if s == "all":
        return [], "值为 'all'（json 解析会抛异常 → 实际权限为空）"
    try:
        v = json.loads(s)
    except Exception:
        return [], f"非 JSON：{s[:40]}"
    if isinstance(v, str):
        # 双重编码，如 '"[\\"user:view\\"]"'
        try:
            v2 = json.loads(v)
            if isinstance(v2, list):
                return v2, f"双重编码字符串（解析后成 str，子串匹配会误命中）：修好还原 {len(v2)} 条"
        except Exception:
            pass
        return [], "双重编码且无法还原"
    if isinstance(v, list):
        return v, None
    return [], f"未知类型 {type(v).__name__}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true', help='写入数据库（默认 dry-run）')
    ap.add_argument('--db', default=DB_PATH)
    args = ap.parse_args()

    if not os.path.exists(args.db):
        sys.exit(f'数据库不存在: {args.db}')

    conn = sqlite3.connect(args.db)
    cur = conn.cursor()
    cur.execute("SELECT id,name,permissions,is_admin,is_manager FROM positions ORDER BY id")
    rows = {r[1]: dict(id=r[0], name=r[1], permissions=r[2], is_admin=r[3], is_manager=r[4])
            for r in cur.fetchall()}

    unknown = sorted(set(rows) - set(POSITION_PLANS))
    missing = sorted(set(POSITION_PLANS) - set(rows))

    print("=" * 78)
    print(f"数据库: {args.db}")
    print(f"positions 表 {len(rows)} 个职位 / 方案覆盖 {len(POSITION_PLANS)} 个")
    if unknown:
        print(f"[!] 方案未覆盖（保持原样，需人工确认）: {unknown}")
    if missing:
        print(f"[!] 方案中存在但库中没有: {missing}")
    print("=" * 78)

    changes = []
    print(f"{'职位':<16}{'梯队':<5}{'scope':<9}{'is_admin':<10}{'权限条数':<9}脏数据/备注")
    print("-" * 78)
    for name, plan in POSITION_PLANS.items():
        if name not in rows:
            continue
        old = rows[name]
        old_list, issue = normalize(old['permissions'])
        new_json = json.dumps(plan['grants'], ensure_ascii=False)
        adm = f"{old['is_admin']} -> {plan['is_admin']}"
        if old['is_admin'] == plan['is_admin']:
            adm = str(plan['is_admin'])
        print(f"{name:<16}{plan['tier']:<5}{plan['scope']:<9}{adm:<10}"
              f"{len(old_list)} -> {len(plan['grants']):<5}"
              f"{issue or plan['note']}")
        changes.append((old['id'], name, plan, new_json))

    print("-" * 78)
    cur.execute("SELECT name,is_admin FROM positions WHERE is_admin=1")
    bad = [n for n, a in cur.fetchall() if a and n not in ADMIN_POSITIONS]
    print(f"is_admin=1 的职位共 {len(bad) + len(ADMIN_POSITIONS & set(rows))} 个；"
          f"其中应降级为非管理员: {bad}")
    print(f"降级后仍为 is_admin=1: {sorted(ADMIN_POSITIONS & set(rows))}")

    # 模块可见性检查：accessible_modules 为 NULL 的用户数量
    cur.execute("SELECT count(*) FROM users WHERE accessible_modules IS NULL AND (position IS NULL OR position='')")
    print(f"\n无职位且未配置 accessible_modules 的用户: {cur.fetchone()[0]} 个 "
          f"（会走默认 12 模块，建议归入「普通用户」口径并显式下发最小模块）")

    if not args.apply:
        print("\n[dry-run] 未写入。加 --apply 生效。")
        return

    backup = f"{args.db}.bak-{datetime.now():%Y%m%d%H%M%S}"
    shutil.copy2(args.db, backup)
    print(f"\n已备份 -> {backup}")

    has_scope = _has_scope(cur)
    for pid, name, plan, new_json in changes:
        if has_scope:
            cur.execute(
                "UPDATE positions SET permissions=?, is_admin=?, is_manager=?, scope=? WHERE id=?",
                (new_json, plan['is_admin'], plan['is_manager'], plan['scope'], pid))
        else:
            cur.execute(
                "UPDATE positions SET permissions=?, is_admin=?, is_manager=? WHERE id=?",
                (new_json, plan['is_admin'], plan['is_manager'], pid))
    conn.commit()

    cur.execute("SELECT name,is_admin,is_manager,length(permissions),scope FROM positions ORDER BY id"
                if _has_scope(cur) else
                "SELECT name,is_admin,is_manager,length(permissions) FROM positions ORDER BY id")
    print("写入完成：")
    for r in cur.fetchall():
        print(" ", r)
    conn.close()


def _has_scope(cur):
    cur.execute("PRAGMA table_info(positions)")
    return any(c[1] == 'scope' for c in cur.fetchall())


if __name__ == '__main__':
    main()
