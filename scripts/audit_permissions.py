# -*- coding: utf-8 -*-
"""权限现状审计（只读）。

生成 docs/permission_audit_YYYY-MM-DD.md，包含：
  1. 路由覆盖：总端点 / 公开 / 仅 JWT / 有权限判定
  2. 数据范围（scope）：哪些模块真正按行过滤
  3. 职位配置健康度：is_admin、scope、授权条数
  4. 用户配置异常：超大 allowed、无职位、模块未配置
  5. 权限码空转：定义了但接口层没引用
  6. 遗留身份判断：role / position 字符串比较

用法：python scripts/audit_permissions.py [--out docs/xxx.md]
"""

import argparse
import collections
import datetime
import glob
import inspect
import json
import os
import re
import sqlite3
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE, 'backend'))

DB = os.path.join(BASE, 'backend', 'instance', 'topo_system.db')

PUBLIC_HINTS = (
    'login', 'register', 'health', 'time.', 'refresh', 'captcha', 'public',
    'share', 'docs', 'static', 'index', 'verify_email', 'forgot', 'reset_password',
    'serve_frontend', 'serve_upload',
)

GUARD_TOKENS = (
    'check_permission', 'require_', '_is_system_admin', 'can_access',
    'apply_project_scope', 'can_access_record', 'effective_scope',
    'is_system_admin', 'jwt_required',
)
PERM_TOKENS = (
    'check_permission', 'require_', '_is_system_admin', 'can_access',
    'apply_project_scope', 'can_access_record', 'effective_scope', 'is_system_admin',
    'check_project_permission', 'check_project_access', 'ensure_project_access',
)
SCOPE_TOKENS = ('apply_project_scope', 'can_access_record', 'can_access_project')


def _view_source(view, methods):
    """取视图源码；类视图（MethodView/Resource）按方法逐个取。"""
    parts = []
    try:
        parts.append(inspect.getsource(view))
    except Exception:
        pass
    view_class = getattr(view, 'view_class', None)
    if view_class:
        try:
            parts.append(inspect.getsource(view_class))   # 含 method_decorators
        except Exception:
            pass
        for m in methods:
            fn = getattr(view_class, m.lower(), None)
            if fn is None:
                continue
            try:
                parts.append(inspect.getsource(fn))
            except Exception:
                pass
    return '\n'.join(parts)


def endpoint_kind(endpoint, view, methods):
    name = endpoint.lower()
    if any(h in name for h in PUBLIC_HINTS):
        return 'public'
    src = _view_source(view, methods)
    if any(t in src for t in SCOPE_TOKENS):
        return 'scoped'
    if any(t in src for t in PERM_TOKENS):
        return 'perm'
    if 'jwt_required' in src or 'verify_jwt_in_request' in src:
        return 'jwt_only'
    return 'unknown'


def audit_routes(app):
    guarded_bps = {
        bp for bp, funcs in app.before_request_funcs.items()
        if bp and any(getattr(f, '__name__', '').startswith('_guard') for f in funcs)
    }
    # app 层资源守卫（Flask-RESTful 资源无独立蓝图对象）
    app_guard_resources = set()
    if any(getattr(f, '__name__', '').startswith('_guard')
           for f in app.before_request_funcs.get(None, [])):
        try:
            from utils.permission_guard import RESOURCE_GUARDS
            app_guard_resources = set(RESOURCE_GUARDS)
        except ImportError:
            pass
    rows = []
    for rule in app.url_map.iter_rules():
        if rule.endpoint.endswith('static'):
            continue
        view = app.view_functions.get(rule.endpoint)
        if view is None:
            continue
        methods = sorted(m for m in rule.methods if m not in ('HEAD', 'OPTIONS'))
        kind = endpoint_kind(rule.endpoint, view, methods)
        bp = rule.endpoint.rsplit('.', 1)[0]
        short = rule.endpoint.rsplit('.', 1)[-1]
        if kind in ('jwt_only', 'unknown') and (
            bp in guarded_bps or short in app_guard_resources
        ):
            kind = 'scoped'   # 蓝图级或 app 层资源守卫
        rows.append((rule.endpoint, rule.rule, ','.join(methods), kind))
    return rows


def audit_scope_files():
    hits = collections.defaultdict(list)
    for f in glob.glob(os.path.join(BASE, 'backend', 'api', '*.py')):
        src = open(f, encoding='utf-8', errors='ignore').read()
        for token in SCOPE_TOKENS + ('filter_query_by_perm',):
            n = src.count(token)
            if n:
                hits[os.path.basename(f)].append((token, n))
    return hits


def audit_positions(conn):
    cur = conn.cursor()
    cur.execute("SELECT name, scope, is_admin, is_manager, permissions FROM positions ORDER BY id")
    rows = []
    for name, scope, is_admin, is_manager, perms in cur.fetchall():
        try:
            parsed = json.loads(perms) if perms else []
            if isinstance(parsed, str):
                parsed = json.loads(parsed)
            count = len(parsed) if isinstance(parsed, list) else 0
            fmt = 'ok'
        except Exception:
            count, fmt = 0, f'脏数据({str(perms)[:20]})'
        rows.append((name, scope, is_admin, is_manager, count, fmt))
    return rows


def audit_users(conn):
    cur = conn.cursor()
    cur.execute("SELECT username, position, is_admin, is_super_admin, accessible_modules, custom_permissions FROM users")
    rows = []
    for username, position, is_admin, is_super, modules, custom in cur.fetchall():
        try:
            cp = json.loads(custom) if custom else {}
        except Exception:
            cp = {}
        rows.append({
            'username': username,
            'position': position or '',
            'is_admin': bool(is_admin),
            'is_super': bool(is_super),
            'allowed': len(cp.get('allowed') or []),
            'denied': len(cp.get('denied') or []),
            'modules_null': modules is None,
        })
    return rows


def audit_codes():
    from models.permissions import PermissionCodes
    codes = {v for k, v in vars(PermissionCodes).items() if not k.startswith('_') and isinstance(v, str)}
    used = set()
    for f in glob.glob(os.path.join(BASE, 'backend', 'api', '*.py')) + \
            glob.glob(os.path.join(BASE, 'backend', 'utils', '*.py')):
        src = open(f, encoding='utf-8', errors='ignore').read()
        used |= set(re.findall(r"['\"]([a-z_]+:[a-z_]+)['\"]", src))
        for name in re.findall(r'PermissionCodes\.([A-Z_0-9]+)', src):
            if name in vars(PermissionCodes):
                used.add(vars(PermissionCodes)[name])
    return sorted(codes), sorted(codes - used)


def count_legacy_checks():
    backend = 0
    for f in glob.glob(os.path.join(BASE, 'backend', 'api', '*.py')):
        src = open(f, encoding='utf-8', errors='ignore').read()
        backend += len(re.findall(r"role\s*(?:==|!=|in\s*\[)", src))
        backend += len(re.findall(r"position\.(?:includes|in\s+)|'经理' in", src))
    frontend = 0
    for f in glob.glob(os.path.join(BASE, 'vue-frontend', 'src', '**', '*.*'), recursive=True):
        if not f.endswith(('.vue', '.js')):
            continue
        src = open(f, encoding='utf-8', errors='ignore').read()
        frontend += len(re.findall(r"role\s*(?:===|!==|==|!=)", src))
        frontend += len(re.findall(r"position\??\.(?:includes|indexOf)|position\s*===", src))
    return backend, frontend


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', default=os.path.join(
        BASE, 'docs', f"permission_audit_{datetime.date.today().isoformat()}.md"))
    args = parser.parse_args()

    from enhanced_app import app, register_api_blueprints
    register_api_blueprints()

    routes = audit_routes(app)
    kinds = collections.Counter(r[3] for r in routes)
    bp_stats = collections.Counter(r[0].rsplit('.', 1)[0].split('.')[-1] for r in routes)
    bp_jwt = collections.Counter(
        r[0].rsplit('.', 1)[0].split('.')[-1] for r in routes if r[3] == 'jwt_only'
    )

    scope_files = audit_scope_files()

    conn = sqlite3.connect(DB)
    positions = audit_positions(conn)
    users = audit_users(conn)
    conn.close()

    codes, unused = audit_codes()
    legacy_backend, legacy_frontend = count_legacy_checks()

    lines = []
    lines.append(f"# 权限审计报告（{datetime.date.today().isoformat()}）\n")
    lines.append("> 由 `scripts/audit_permissions.py` 自动生成，基于 `app.url_map` 与实例数据库，非静态 grep。\n")

    lines.append("## 一、路由覆盖\n")
    lines.append(f"- 端点总数：**{len(routes)}**")
    for kind in ('public', 'perm', 'scoped', 'jwt_only', 'unknown'):
        lines.append(f"- {kind}: **{kinds.get(kind, 0)}** "
                     f"({kinds.get(kind, 0) * 100 // max(len(routes), 1)}%)")
    lines.append("")
    lines.append("说明：`perm` = 有权限码/管理员判定；`scoped` = 额外做了行级范围过滤；"
                 "`jwt_only` = 任何登录用户可调用（本轮改造重点）。\n")

    worst = [(bp, n) for bp, n in bp_stats.most_common() if n >= 3][:12]
    lines.append("按蓝图统计端点数量（括号内为端点数）：")
    lines.append("")
    lines.append("| 蓝图 | 端点数 | 其中仅 JWT |")
    lines.append("|---|---|---|")
    for bp, n in worst:
        lines.append(f"| {bp} | {n} | {bp_jwt.get(bp, 0)} |")
    lines.append("")

    lines.append("## 二、数据范围（scope）执行点\n")
    lines.append("| 文件 | 命中 |")
    lines.append("|---|---|")
    for f, hits in sorted(scope_files.items()):
        lines.append(f"| {f} | {', '.join(f'{t}×{n}' for t, n in hits)} |")
    lines.append("")
    lines.append("> `filter_query_by_perm` 若仅出现在定义处、调用为 0，说明统一行级过滤仍未启用。\n")

    lines.append("## 三、职位配置\n")
    lines.append(f"- 职位总数：**{len(positions)}**")
    admins = [p[0] for p in positions if p[2]]
    lines.append(f"- `is_admin=1`：**{admins}**")
    lines.append("")
    lines.append("| 职位 | scope | is_admin | is_manager | 授权条数 | 格式 |")
    lines.append("|---|---|---|---|---|---|")
    for name, scope, ia, im, count, fmt in positions:
        lines.append(f"| {name} | {scope} | {ia} | {im} | {count} | {fmt} |")
    lines.append("")

    lines.append("## 四、用户配置异常\n")
    no_pos = [u['username'] for u in users if not u['position'] and not u['is_super']]
    bloat = [(u['username'], u['allowed']) for u in users if u['allowed'] > 60]
    modnull = [u['username'] for u in users if u['modules_null']]
    lines.append(f"- 无职位用户：**{len(no_pos)}**（应显式下发最小模块，不能留 NULL）")
    lines.append(f"- allowed 超过 60 条：**{len(bloat)}** {bloat[:5]}")
    lines.append(f"- `accessible_modules` 为 NULL：**{len(modnull)}**（走默认 12 模块）")
    lines.append("")

    lines.append("## 五、权限码使用\n")
    lines.append(f"- 定义：**{len(codes)}**")
    lines.append(f"- 接口层未引用：**{len(unused)}**")
    groups = collections.defaultdict(list)
    for code in unused:
        groups[code.split(':')[0]].append(code.split(':')[1])
    for domain, acts in sorted(groups.items(), key=lambda x: -len(x[1])):
        lines.append(f"  - `{domain}` ({len(acts)}): {', '.join(sorted(acts))}")
    lines.append("")

    lines.append("## 六、遗留身份判断\n")
    lines.append(f"- 后端 `role` / `position` 字符串比较：**{legacy_backend}** 处")
    lines.append(f"- 前端 `role ===` / `position.includes`：**{legacy_frontend}** 处")
    lines.append("")

    lines.append("## 七、结论与待办\n")
    gaps = []
    if kinds.get('jwt_only', 0) > 100:
        gaps.append(f"{kinds['jwt_only']} 个端点仅 JWT，需按写操作优先补权限码")
    if len(bloat) or no_pos:
        gaps.append("用户级 allowed 膨胀 / 无职位账号需要统一归口")
    if legacy_backend or legacy_frontend:
        gaps.append("role/position 字符串判断仍在生效，与 scope 口径并存")
    for g in gaps:
        lines.append(f"- [ ] {g}")

    out = '\n'.join(lines) + '\n'
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, 'w', encoding='utf-8') as fh:
        fh.write(out)

    print(f"报告已写入: {args.out}")
    print(f"端点 {len(routes)} | " + ' '.join(f"{k}={kinds.get(k,0)}" for k in ('public', 'perm', 'scoped', 'jwt_only', 'unknown')))
    print(f"职位 {len(positions)} | is_admin=1: {admins} | 未引用权限码 {len(unused)}")


if __name__ == '__main__':
    main()
