# -*- coding: utf-8 -*-
"""
仓库行级授权范围（§15.3）
=========================
仅当用户存在 erp_user_warehouse_scopes 记录时启用行级限制：
- 管理员 / 超管不受限；
- 无授权记录的用户保持向后兼容（不启用行级限制）；
- 启用后：列表查询仅返回授权仓库数据，跨仓写操作要求源仓与目标仓均授权，
  非授权仓库返回 403 SCOPE_DENIED，不泄露明细。
"""

from flask import g, jsonify, request

from services.material_support import current_user_id


def authorized_warehouse_ids(user_id=None):
    """返回授权仓库 ID 集合；None 表示不启用行级限制。"""
    from enhanced_app import User
    from models.materials_flow import UserWarehouseScope
    from config.extensions import db

    uid = user_id if user_id is not None else current_user_id()
    if uid is None:
        return None
    user = db.session.get(User, uid)
    if user and (user.is_super_admin or user.is_admin):
        return None
    rows = db.session.query(UserWarehouseScope.warehouse_id).filter_by(user_id=uid).all()
    if not rows:
        return None
    return {int(r[0]) for r in rows}


def _scan_warehouse_ids(obj, found):
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key in ('warehouse_id', 'from_warehouse_id', 'to_warehouse_id') and value not in (None, ''):
                try:
                    found.add(int(value))
                except (TypeError, ValueError):
                    found.add(-1)
            else:
                _scan_warehouse_ids(value, found)
    elif isinstance(obj, list):
        for item in obj:
            _scan_warehouse_ids(item, found)


def enforce_warehouse_scope():
    """蓝图 before_request 守卫：拦截显式指定非授权仓库的请求。"""
    if request.method == 'OPTIONS':
        return None
    allowed = authorized_warehouse_ids()
    g.warehouse_scope = allowed
    if allowed is None:
        return None
    requested = set()
    _scan_warehouse_ids(request.args.to_dict(), requested)
    if request.is_json:
        _scan_warehouse_ids(request.get_json(silent=True), requested)
    # 写操作明确创建/修改授权记录本身由管理员完成，不在此拦截
    denied = requested - allowed
    if denied:
        return jsonify({
            'error': f'无权访问仓库 {sorted(denied)}',
            'code': 'SCOPE_DENIED',
            'allowed_warehouse_ids': sorted(allowed),
        }), 403
    return None


def apply_warehouse_scope(query, model):
    """对带 warehouse_id 列的列表查询应用行级过滤。"""
    allowed = getattr(g, 'warehouse_scope', None)
    if allowed is None:
        return query
    if not allowed:
        return query.filter(model.warehouse_id.in_([-1]))
    return query.filter(model.warehouse_id.in_(allowed))


def apply_document_warehouse_scope(query, model):
    """对含 from_warehouse_id / to_warehouse_id 的单据查询应用行级过滤。"""
    allowed = getattr(g, 'warehouse_scope', None)
    if allowed is None:
        return query
    from sqlalchemy import or_
    if not allowed:
        return query.filter(model.from_warehouse_id.in_([-1]),
                            model.to_warehouse_id.in_([-1]))
    return query.filter(or_(
        model.from_warehouse_id.in_(allowed),
        model.to_warehouse_id.in_(allowed),
    ))
