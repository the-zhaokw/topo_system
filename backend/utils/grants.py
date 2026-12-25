# -*- coding: utf-8 -*-
"""职位授权（grants）解析。

positions.permissions 存 JSON 数组，元素两种写法：

    "bug:view"              使用职位默认 scope
    "bug:edit@ASSIGNED"     显式覆盖该条授权的数据范围

历史脏数据兼容：
    'all'                   旧值，json 解析会抛异常 → 视为空
    '"[\\"user:view\\"]"'   双重编码，json.loads 返回 str → 再解一层

scope 顺序（越小越窄）：SELF < ASSIGNED < PROJECT < DEPT < ALL
"""

import json

SCOPES = ('ALL', 'DEPT', 'PROJECT', 'ASSIGNED', 'SELF')
SCOPE_RANK = {'SELF': 0, 'ASSIGNED': 1, 'PROJECT': 2, 'DEPT': 3, 'ALL': 4}

DEFAULT_SCOPE = 'SELF'


def _load_raw(raw):
    """把 positions.permissions 归一化成 list（失败返回空列表）。"""
    if not raw:
        return []
    if isinstance(raw, list):
        return raw
    s = str(raw).strip()
    if not s or s in ('[]', 'all'):
        return []
    try:
        v = json.loads(s)
    except (ValueError, TypeError):
        return []
    if isinstance(v, str):
        # 双重编码：再解一层
        try:
            v2 = json.loads(v)
            if isinstance(v2, list):
                return v2
        except (ValueError, TypeError):
            pass
        return []
    return v if isinstance(v, list) else []


def parse_grants(raw, default_scope=DEFAULT_SCOPE):
    """返回 [(code, scope), ...]，去重且保持首次出现顺序。"""
    default_scope = (default_scope or DEFAULT_SCOPE).upper()
    if default_scope not in SCOPE_RANK:
        default_scope = DEFAULT_SCOPE

    out, seen = [], set()
    for item in _load_raw(raw):
        if not isinstance(item, str):
            continue
        item = item.strip()
        if not item:
            continue
        code, _, scope = item.partition('@')
        code = code.strip()
        scope = (scope.strip().upper() or default_scope)
        if scope not in SCOPE_RANK:
            scope = default_scope
        if not code or code in seen:
            continue
        seen.add(code)
        out.append((code, scope))
    return out


def grant_codes(raw, default_scope=DEFAULT_SCOPE):
    """只要权限码集合，供 check_permission 使用。"""
    return {code for code, _ in parse_grants(raw, default_scope)}


def resolve_scope(grants, code, route_cap=None):
    """取某权限码的有效范围：职位授权范围与路由上限取窄者。

    route_cap 为 None 表示路由未声明上限（过渡期），直接用授权范围。
    """
    granted = None
    for c, s in grants:
        if c == code:
            granted = s
            break
    if granted is None:
        return None
    if route_cap and route_cap in SCOPE_RANK:
        if SCOPE_RANK[route_cap] < SCOPE_RANK[granted]:
            return route_cap
    return granted
