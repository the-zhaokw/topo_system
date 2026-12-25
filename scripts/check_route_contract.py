#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Flask 路由契约巡检
================

基于真实 app.url_map 检查结构性缺陷（不依赖静态 grep）：
  1. 路径参数与视图方法签名不匹配（Flask-RESTful Resource 按 HTTP 方法逐个检查）
     —— 此类缺陷会让对应接口必现 500 TypeError。
  2. 同一 URL + HTTP 方法被多个端点重复注册
     —— Flask 静默采用先注册者，后注册的接口永远不可达。

用法：
    python scripts/check_route_contract.py
    python scripts/check_route_contract.py --json
"""
import argparse
import inspect
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND_DIR = os.path.join(ROOT, 'backend')
METHODS = {'GET', 'POST', 'PUT', 'DELETE', 'PATCH'}


def load_app():
    if BACKEND_DIR not in sys.path:
        sys.path.insert(0, BACKEND_DIR)
    os.environ.setdefault('FLASK_ENV', 'testing')
    import enhanced_app  # noqa: E402
    enhanced_app.register_api_blueprints()
    return enhanced_app.app


def check(app):
    signature_bad = []
    seen = {}
    duplicate_bad = []
    total = 0

    for rule in app.url_map.iter_rules():
        methods = rule.methods & METHODS
        for method in methods:
            total += 1
            key = (rule.rule, method)
            if key in seen and seen[key] != rule.endpoint:
                duplicate_bad.append({
                    'rule': rule.rule, 'method': method,
                    'endpoints': [seen[key], rule.endpoint],
                })
            seen[key] = rule.endpoint

        args = set(rule.arguments)
        if not args:
            continue
        fn = app.view_functions.get(rule.endpoint)
        if not fn:
            continue
        view_class = getattr(fn, 'view_class', None)
        for method in methods:
            target = fn
            if view_class is not None:
                meth = getattr(view_class, method.lower(), None)
                if meth is None:
                    continue
                target = meth
            try:
                sig = inspect.signature(target)
            except (TypeError, ValueError):
                continue
            if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()):
                continue
            missing = args - set(sig.parameters)
            if missing:
                signature_bad.append({
                    'rule': rule.rule, 'method': method,
                    'endpoint': rule.endpoint,
                    'missing': sorted(missing),
                })
    return {
        'checked': total,
        'signature_mismatches': signature_bad,
        'duplicate_routes': duplicate_bad,
    }


def main():
    parser = argparse.ArgumentParser(description='Flask 路由契约巡检')
    parser.add_argument('--json', action='store_true', help='以 JSON 输出')
    args = parser.parse_args()

    report = check(load_app())
    ok = not report['signature_mismatches'] and not report['duplicate_routes']

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print('=' * 64)
        print('Flask 路由契约巡检')
        print('=' * 64)
        print(f"检查路由方法组合: {report['checked']}")
        print(f"签名不匹配: {len(report['signature_mismatches'])}")
        for item in report['signature_mismatches']:
            print(f"  {item['method']:6} {item['rule']} 端点={item['endpoint']} 缺少={item['missing']}")
        print(f"重复注册: {len(report['duplicate_routes'])}")
        for item in report['duplicate_routes']:
            print(f"  {item['method']:6} {item['rule']} 端点={item['endpoints']}")
        print('通过' if ok else '未通过')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
