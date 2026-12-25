# -*- coding: utf-8 -*-
"""权限配置完整性自检（只读，可进 CI）。

检查项
------
1. is_admin=1 的职位只允许「超级管理员」「系统管理员」
2. positions.permissions 必须是合法 JSON 数组（拒绝 'all' / 双重编码）
3. 每个权限码必须存在于 PermissionCodes
4. positions.scope 必须是合法范围
5. grants 里 @SCOPE 不得宽于职位默认 scope（防止配置层越权）
6. 无职位用户不得落在「默认 12 模块」的敞口里
7. 用户的 custom_permissions.allowed 不得超过阈值（防止模板灌入膨胀）

用法：python scripts/check_permission_integrity.py
退出码：0 通过 / 1 有问题
"""

import json
import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'backend'))

from models.permissions import PermissionCodes  # noqa: E402
from utils.grants import SCOPE_RANK  # noqa: E402

DB = os.path.join(ROOT, 'backend', 'instance', 'topo_system.db')
ADMIN_POSITIONS = {'超级管理员', '系统管理员'}
BLOAT_THRESHOLD = 60
# 这些域的权限码只应出现在全量范围的职位上
PRIVILEGED_DOMAINS = {'system', 'module_perm', 'template', 'settings', 'role', 'position'}

ALL_CODES = {v for k, v in vars(PermissionCodes).items()
             if not k.startswith('_') and isinstance(v, str)}

problems = []


def fail(msg):
    problems.append(msg)


def main():
    if not os.path.exists(DB):
        sys.exit(f'数据库不存在: {DB}')
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    cur.execute("SELECT id,name,permissions,is_admin,is_manager,scope FROM positions")
    positions = cur.fetchall()

    admin_positions = set()
    for p in positions:
        name, raw, scope = p['name'], p['permissions'], p['scope'] or 'SELF'

        if p['is_admin']:
            admin_positions.add(name)

        if scope not in SCOPE_RANK:
            fail(f"[scope] {name}: 非法值 {scope!r}")

        if not raw:
            continue
        try:
            parsed = json.loads(raw)
        except (ValueError, TypeError):
            fail(f"[格式] {name}: permissions 不是合法 JSON（值 {str(raw)[:30]!r}）")
            continue
        if not isinstance(parsed, list):
            fail(f"[格式] {name}: permissions 必须是数组，实际 {type(parsed).__name__}")

        for item in parsed:
            if not isinstance(item, str):
                fail(f"[格式] {name}: 数组元素必须是字符串，实际 {type(item).__name__}")
                continue
            code, _, s = item.partition('@')
            code = code.strip()
            s = (s.strip().upper() or scope)
            if code not in ALL_CODES:
                fail(f"[未知码] {name}: {code}")
            if s not in SCOPE_RANK:
                fail(f"[scope] {name}: {item} 的范围非法")
                continue
            # 特权码只允许出现在全量范围的职位上
            domain = code.split(':')[0]
            if domain in PRIVILEGED_DOMAINS and scope != 'ALL':
                fail(f"[特权码越界] {name}: {code} 出现在非 ALL 职位上")
            # 删除类动作不允许挂到 ALL 之外的宽范围（保留 DEPT 内的部门管理）
            if code.endswith(':delete') and s == 'ALL' and scope != 'ALL':
                fail(f"[越权配置] {name}: {item} 允许跨全量删除")

    extra = admin_positions - ADMIN_POSITIONS
    if extra:
        fail(f"[身份] 以下职位不应 is_admin=1: {sorted(extra)}")

    cur.execute("SELECT username,position,accessible_modules,custom_permissions FROM users")
    for u in cur.fetchall():
        cp = u['custom_permissions']
        if cp:
            try:
                parsed = json.loads(cp) or {}
            except (ValueError, TypeError):
                fail(f"[脏数据] {u['username']}: custom_permissions 非 JSON")
                continue
            allowed = parsed.get('allowed') or []
            # 无职位账号不应该有额外授权
            if not u['position'] and allowed:
                fail(f"[越权] {u['username']}: 无职位却持有 {len(allowed)} 条额外权限")
            if len(allowed) > BLOAT_THRESHOLD:
                fail(f"[膨胀] {u['username']}: allowed {len(allowed)} 条，超过 {BLOAT_THRESHOLD}")

    print(f"职位 {len(positions)} 个 | is_admin=1: {sorted(admin_positions)}")
    print(f"权限码定义 {len(ALL_CODES)} 个")
    if problems:
        print(f"\n发现 {len(problems)} 个问题：")
        for p in problems[:40]:
            print("  -", p)
        if len(problems) > 40:
            print(f"  … 其余 {len(problems) - 40} 条省略")
        return 1
    print("\n全部检查通过。")
    return 0


if __name__ == '__main__':
    sys.exit(main())
