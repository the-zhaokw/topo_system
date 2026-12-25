# -*- coding: utf-8 -*-
"""裁剪「大而全」的 custom_permissions.allowed。

背景
----
权限模板批量灌入时，zhangsan / lisi 的 allowed 各 187 条（≈ 几乎全部细分权限），
导致职位配置形同虚设：check_permission 里 allowed 命中即通过，
于是「软件部经理」仍然拥有 bug:delete / project:delete / module_perm:edit。

策略
----
1. denied 一律保留（它是「限制权限」的唯一有效载体）。
2. allowed 只保留「职位 grants 里没有、但确实属于该职位业务域」的码 —— 默认不保留，
   即清空 allowed，让权限完全由 positions.permissions 决定。
3. 提供 --keep 白名单参数，指定的码会被保留（用于过渡期特例）。

用法
----
    python scripts/trim_custom_permissions.py                  # dry-run
    python scripts/trim_custom_permissions.py --apply           # 执行（自动备份）
    python scripts/trim_custom_permissions.py --keep bug:export --apply
"""

import argparse
import json
import os
import shutil
import sqlite3
import sys
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'backend'))
from utils.grants import grant_codes  # noqa: E402

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       'backend', 'instance', 'topo_system.db')

# 超过这个条数视为「模板灌入的膨胀授权」，需要裁剪
BLOAT_THRESHOLD = 60


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--keep', nargs='*', default=[], help='额外保留的权限码')
    ap.add_argument('--db', default=DB_PATH)
    args = ap.parse_args()

    conn = sqlite3.connect(args.db)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    cur.execute("SELECT name,permissions,scope FROM positions")
    pos = {r['name']: (r['permissions'], r['scope'] or 'SELF') for r in cur.fetchall()}

    cur.execute("SELECT id,username,position,custom_permissions FROM users "
                "WHERE custom_permissions IS NOT NULL AND custom_permissions != ''")
    rows = cur.fetchall()

    print(f"{'用户':<16}{'职位':<14}{'allowed':<9}{'denied':<8}{'职位码':<8}处置")
    print("-" * 78)

    plan = []
    for r in rows:
        try:
            cp = json.loads(r['custom_permissions']) or {}
        except (ValueError, TypeError):
            cp = {}
        if not isinstance(cp, dict):
            continue
        allowed = cp.get('allowed') or []
        denied = cp.get('denied') or []
        pinfo = pos.get(r['position'])
        pcodes = grant_codes(pinfo[0], pinfo[1]) if pinfo else set()

        if len(allowed) < BLOAT_THRESHOLD:
            print(f"{r['username']:<16}{(r['position'] or '-'):<14}{len(allowed):<9}"
                  f"{len(denied):<8}{len(pcodes):<8}保留（未超阈值）")
            continue

        kept = [c for c in allowed if c in args.keep]
        removed = [c for c in allowed if c not in args.keep]
        risky = [c for c in removed if c.split(':')[0] in
                 ('system', 'module_perm', 'template', 'settings', 'user', 'role', 'position')
                 or c.endswith(':delete')]
        print(f"{r['username']:<16}{(r['position'] or '-'):<14}{len(allowed)} -> {len(kept):<3}"
              f"{len(denied):<8}{len(pcodes):<8}裁剪 {len(removed)} 条"
              f"（其中越权敏感 {len(risky)} 条）")
        if risky:
            print(f"{'':<16}敏感码: {sorted(risky)[:10]}{' …' if len(risky) > 10 else ''}")
        plan.append((r['id'], r['username'], {'allowed': kept, 'denied': denied}))

    if not plan:
        print("\n没有需要裁剪的用户。")
        return

    if not args.apply:
        print(f"\n[dry-run] 将处理 {len(plan)} 个用户。加 --apply 生效。")
        return

    backup = f"{args.db}.bak-{datetime.now():%Y%m%d%H%M%S}"
    shutil.copy2(args.db, backup)
    print(f"\n已备份 -> {backup}")

    for uid, name, cp in plan:
        cur.execute("UPDATE users SET custom_permissions=? WHERE id=?",
                    (json.dumps(cp, ensure_ascii=False), uid))
    conn.commit()
    print(f"已裁剪 {len(plan)} 个用户：{', '.join(p[1] for p in plan)}")
    conn.close()


if __name__ == '__main__':
    main()
