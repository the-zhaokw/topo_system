#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
前后端 API 契约巡检
==================

以 Flask 真实注册的 url_map 为基准，扫描 Vue 前端中所有 axios/fetch 调用，
找出：
  1. 前端在调用、但后端不存在的接口（会导致 404/500，是回归高发点）
  2. 后端已实现、但前端未引用的接口（可选，用于发现文档/前端缺口）

用法：
    python scripts/check_api_contract.py
    python scripts/check_api_contract.py --include-unused
    python scripts/check_api_contract.py --json
    python scripts/check_api_contract.py --warn-only   # 只告警，不返回非 0

退出码：存在“前端调用但后端缺失”时返回 1（--warn-only 时始终返回 0）。
"""

import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND_DIR = os.path.join(ROOT, 'backend')
FRONTEND_SRC = os.path.join(ROOT, 'vue-frontend', 'src')

# 这些路径由 Flask/静态资源提供，不参与契约比对
IGNORED_PREFIXES = ('/uploads/', '/static/', '/favicon')

# 前端调用：api.get('/x') / axios.post("/x") / fetch('/api/x')
_CALL_RE = re.compile(
    r"""(?:\bapi|\baxios)\s*\.\s*(?P<method>get|post|put|delete|patch)\s*\(\s*
        (?P<quote>['"`])(?P<path>.*?)(?P=quote)""",
    re.VERBOSE | re.DOTALL,
)
# api.request({ url: '/x', method: 'post' })
_REQUEST_RE = re.compile(
    r"""url\s*:\s*(?P<quote>['"`])(?P<path>.*?)(?P=quote)\s*,\s*
        method\s*:\s*(?P<quote2>['"`])(?P<method>get|post|put|delete|patch)(?P=quote2)""",
    re.VERBOSE | re.DOTALL,
)
_FETCH_RE = re.compile(
    r"""fetch\s*\(\s*(?P<quote>['"`])(?P<path>.*?)(?P=quote)""",
    re.VERBOSE | re.DOTALL,
)

_DYNAMIC_RE = re.compile(r'\$\{[^}]+\}')
_FLASK_CONVERTER_RE = re.compile(r'<[^>]+>')


def normalize_path(path, is_backend=False):
    """把 URL 归一化为可比较的形式。

    - 去掉 query / hash / 域名
    - 模板变量 ${id} 与 Flask 转换器 <int:id> 统一成 {}
    - 去掉 /api 前缀和末尾斜杠
    """
    if not path:
        return ''
    path = path.strip()
    path = re.split(r'[?#]', path, maxsplit=1)[0]
    # 外部地址不参与比对
    if re.match(r'^https?://', path):
        return ''
    path = _DYNAMIC_RE.sub('{}', path)
    path = _FLASK_CONVERTER_RE.sub('{}', path)
    path = re.sub(r'/+', '/', path)
    if not path.startswith('/'):
        path = '/' + path
    if path == '/api':
        path = '/'
    elif path.startswith('/api/'):
        path = path[len('/api'):]
    if len(path) > 1 and path.endswith('/'):
        path = path[:-1]
    # 前端用变量拼接 baseURL 的写法（如 `${base}/api/...`、`${a}${b}`），
    # 无法静态还原，直接忽略，避免制造噪声。
    if path.startswith('/{}/api/') or path == '/{}{}':
        return ''
    return path


def load_backend_routes():
    """导入 Flask 应用并注册蓝图，返回 {(METHOD, 路径)}。"""
    if BACKEND_DIR not in sys.path:
        sys.path.insert(0, BACKEND_DIR)
    # 避免脚本在 CI 环境误用生产数据库：导入阶段不会真正建立连接
    os.environ.setdefault('FLASK_ENV', 'testing')

    import enhanced_app  # noqa: E402  (需要在 sys.path 调整后导入)
    enhanced_app.register_api_blueprints()

    routes = set()
    for rule in enhanced_app.app.url_map.iter_rules():
        if rule.endpoint == 'static':
            continue
        path = normalize_path(rule.rule, is_backend=True)
        if not path or path.startswith(IGNORED_PREFIXES):
            continue
        for method in rule.methods or ():
            if method in ('HEAD', 'OPTIONS'):
                continue
            routes.add((method.upper(), path))
    return routes


def load_frontend_calls():
    """扫描前端源码，返回 {(METHOD, 路径): [出现位置, ...]}。"""
    calls = {}
    if not os.path.isdir(FRONTEND_SRC):
        return calls

    for dirpath, _, filenames in os.walk(FRONTEND_SRC):
        if 'node_modules' in dirpath:
            continue
        for filename in filenames:
            if not filename.endswith(('.js', '.vue', '.ts')):
                continue
            file_path = os.path.join(dirpath, filename)
            rel_path = os.path.relpath(file_path, ROOT)
            try:
                with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
                    content = f.read()
            except OSError:
                continue

            found = []
            for match in _CALL_RE.finditer(content):
                found.append((match.group('method'), match.group('path'), match.start('path')))
            for match in _REQUEST_RE.finditer(content):
                found.append((match.group('method'), match.group('path'), match.start('path')))
            for match in _FETCH_RE.finditer(content):
                path = match.group('path')
                # fetch 可能显式指定 method，未指定时按 GET 处理
                window = content[match.end():match.end() + 400]
                method_match = re.search(r"""method\s*:\s*['"`](get|post|put|delete|patch)['"`]""", window, re.I)
                method = method_match.group(1).lower() if method_match else 'get'
                found.append((method, path, match.start('path')))

            for method, path, pos in found:
                normalized = normalize_path(path)
                if not normalized or normalized.startswith(IGNORED_PREFIXES):
                    continue
                line_no = content[:pos].count('\n') + 1
                key = (method.upper(), normalized)
                calls.setdefault(key, []).append(f'{rel_path}:{line_no}')
    return calls


def route_patterns(backend_routes):
    return [(method, re.compile('^' + re.escape(path).replace(r'\{\}', '[^/]+') + '$'))
            for method, path in backend_routes]


def match_route(method, path, patterns):
    for route_method, pattern in patterns:
        if route_method == method and pattern.match(path):
            return True
    return False


def main():
    parser = argparse.ArgumentParser(description='前后端 API 契约巡检')
    parser.add_argument('--include-unused', action='store_true',
                        help='同时列出后端已实现但前端未引用的接口')
    parser.add_argument('--json', action='store_true', help='以 JSON 输出')
    parser.add_argument('--warn-only', action='store_true',
                        help='存在缺失接口时仍返回 0')
    parser.add_argument('--baseline', metavar='PATH',
                        help='基线文件：已知缺失接口不计入失败，只拦截新增缺失')
    parser.add_argument('--update-baseline', metavar='PATH',
                        help='把当前缺失接口写入基线文件后退出')
    args = parser.parse_args()

    backend_routes = load_backend_routes()
    frontend_calls = load_frontend_calls()
    patterns = route_patterns(backend_routes)

    missing = []
    for (method, path), locations in sorted(frontend_calls.items()):
        if not match_route(method, path, patterns):
            missing.append({
                'method': method,
                'path': path,
                'locations': sorted(set(locations))[:5],
            })

    if args.update_baseline:
        payload = {
            'description': '已知的前端调用但后端缺失接口基线；修复后请重新生成',
            'missing': [{'method': m['method'], 'path': m['path']} for m in missing],
        }
        with open(args.update_baseline, 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        print(f'已写入基线文件: {args.update_baseline}（{len(missing)} 条）')
        return 0

    known_keys = set()
    if args.baseline and os.path.exists(args.baseline):
        try:
            with open(args.baseline, 'r', encoding='utf-8') as f:
                baseline = json.load(f)
            known_keys = {(item['method'], item['path'])
                          for item in baseline.get('missing', [])}
        except (OSError, ValueError, KeyError):
            print(f'[WARN] 无法读取基线文件: {args.baseline}')

    known_missing = [m for m in missing if (m['method'], m['path']) in known_keys]
    new_missing = [m for m in missing if (m['method'], m['path']) not in known_keys]

    unused = []
    if args.include_unused:
        used = set()
        for (method, path) in frontend_calls:
            for route_method, route_path in backend_routes:
                if route_method == method and re.match(
                        '^' + re.escape(route_path).replace(r'\{\}', '[^/]+') + '$', path):
                    used.add((route_method, route_path))
                    break
        unused = [
            {'method': m, 'path': p}
            for (m, p) in sorted(backend_routes - used)
            if p.startswith(('/bugs', '/projects', '/materials', '/requirements',
                             '/test-management', '/rd-kanban', '/contracts',
                             '/attendance', '/knowledge', '/risks', '/users'))
        ]

    result = {
        'backend_route_count': len(backend_routes),
        'frontend_call_count': len(frontend_calls),
        'missing_count': len(missing),
        'missing': missing,
        'known_missing_count': len(known_missing),
        'new_missing_count': len(new_missing),
        'new_missing': new_missing,
        'unused_count': len(unused),
        'unused': unused,
    }

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print('=' * 64)
        print('前后端 API 契约巡检')
        print('=' * 64)
        print(f'后端路由: {len(backend_routes)}    前端调用: {len(frontend_calls)}')
        print('-' * 64)
        if new_missing:
            print(f'[FAIL] 新增的“前端调用但后端缺失”: {len(new_missing)} 个')
            for item in new_missing:
                print(f"  {item['method']:<6} {item['path']}")
                for loc in item['locations']:
                    print(f'         <- {loc}')
        elif missing:
            print(f'[PASS] 无新增缺失接口；基线内已知缺失 {len(known_missing)} 个')
        else:
            print('[PASS] 前端调用的接口均能在后端找到')
        if known_missing and args.include_unused:
            print(f'[INFO] 基线内已知缺失: {len(known_missing)} 个')
        if args.include_unused:
            print('-' * 64)
            print(f'[INFO] 后端实现但前端未引用: {len(unused)} 个')
            for item in unused[:40]:
                print(f"  {item['method']:<6} {item['path']}")
            if len(unused) > 40:
                print(f'  ... 其余 {len(unused) - 40} 个省略')
        print('=' * 64)

    if new_missing and not args.warn_only:
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
