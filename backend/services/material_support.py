# -*- coding: utf-8 -*-
"""
物料系统公共支撑：统一错误码、精度口径、编号、时间、审计与职责分离。
====================================================================
对应 docs/material_system_comprehensive_plan.md v2.0 §2.2、§15.3、§17。
"""

import json
from datetime import datetime, date
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation

from flask import request, has_request_context
from flask_jwt_extended import get_jwt_identity
from sqlalchemy import func

from config.extensions import db
from utils.time_utils import naive_now


# ---------------------------------------------------------------------------
# 统一错误码与异常
# ---------------------------------------------------------------------------
ERROR_CODES = {
    'VALIDATION_ERROR': 400,
    'MASTER_DATA_CONFLICT': 409,
    'DOC_STATE_INVALID': 409,
    'INSUFFICIENT_STOCK': 409,
    'QC_BLOCKED': 409,
    'SN_MISMATCH': 409,
    'DOC_QTY_EXCEEDED': 409,
    'CONCURRENCY_CONFLICT': 409,
    'SCOPE_FROZEN': 409,
    'CATEGORY_IN_USE': 409,
    'MATERIAL_IN_USE': 409,
    'PERMISSION_DENIED': 403,
    'SOD_VIOLATION': 403,
    'IDEMPOTENCY_CONFLICT': 409,
    'NOT_FOUND': 404,
}


class MaterialError(Exception):
    """物料业务异常：统一返回 {'error', 'code', 'details'}。"""

    def __init__(self, message, code='VALIDATION_ERROR', details=None, status=None):
        super().__init__(message)
        self.message = message
        self.code = code
        self.details = details or {}
        self.status = status or ERROR_CODES.get(code, 400)

    def to_response(self):
        return {'error': self.message, 'code': self.code, 'details': self.details}, self.status


def fail(message, code='VALIDATION_ERROR', details=None, status=None):
    raise MaterialError(message, code, details, status)


# ---------------------------------------------------------------------------
# 数值与日期口径
# ---------------------------------------------------------------------------
def _dec(value, default=0):
    if value is None or value == '':
        return Decimal(str(default))
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        fail(f'数值格式非法: {value}', 'VALIDATION_ERROR')


def qty(value, default=0):
    """数量：Decimal(18,3)，ROUND_HALF_UP。"""
    return float(_dec(value, default).quantize(Decimal('0.001'), rounding=ROUND_HALF_UP))


def price(value, default=0):
    """单价：Decimal(18,4)。"""
    return float(_dec(value, default).quantize(Decimal('0.0001'), rounding=ROUND_HALF_UP))


def money(value, default=0):
    """金额：Decimal(18,2)。"""
    return float(_dec(value, default).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


def num(value, default=0):
    return float(_dec(value, default))


def as_bool(value, default=False):
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ('1', 'true', 'yes', 'y', 'on')


def parse_dt(value, field='date', required=False):
    """解析北京日历 naive DATETIME / DATE 字符串。"""
    if value is None or value == '':
        if required:
            fail(f'字段 {field} 必填')
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    text = str(value).strip().replace('Z', '')
    for fmt in ('%Y-%m-%dT%H:%M:%S.%f', '%Y-%m-%dT%H:%M:%S',
                '%Y-%m-%d %H:%M:%S', '%Y-%m-%d'):
        try:
            return datetime.strptime(text[:26], fmt)
        except ValueError:
            continue
    fail(f'字段 {field} 日期格式非法: {value}')


def json_dumps(value):
    return json.dumps(value, ensure_ascii=False) if value is not None else None


def json_loads(value):
    if value is None or value == '':
        return None
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return None


def next_doc_no(model, column, prefix):
    """生成 {PREFIX}-{YYYYMMDD}-{0000} 单号；删除单据不复用。"""
    day = naive_now().strftime('%Y%m%d')
    head = f'{prefix}-{day}-'
    value = db.session.query(func.max(column)).filter(column.like(head + '%')).scalar()
    seq = 1
    if value:
        try:
            seq = int(str(value).rsplit('-', 1)[-1]) + 1
        except ValueError:
            seq = 1
    return f'{head}{seq:04d}'


def current_user_id():
    try:
        value = get_jwt_identity()
        return int(value) if value is not None else None
    except Exception:
        return None


def client_meta():
    if not has_request_context():
        return None, None
    return (request.remote_addr, request.headers.get('User-Agent'))


def audit_log(action, resource_type, resource_id=None, before=None, after=None,
              details=None, user_id=None):
    """写审计日志（只 add 不 commit，由调用方在事务内统一提交）。"""
    from enhanced_app import AuditLog

    payload = dict(details or {})
    if before is not None:
        payload['before'] = before
    if after is not None:
        payload['after'] = after
    ip, ua = client_meta()
    uid = user_id if user_id is not None else current_user_id()
    entry = AuditLog(
        user_id=uid, action=action, resource_type=resource_type,
        resource_id=resource_id, details=json_dumps(payload) if payload else None,
        ip_address=ip, user_agent=ua, created_at=naive_now(),
    )
    db.session.add(entry)
    return entry


def snapshot(obj, fields=None):
    """模型变更前后快照。"""
    if obj is None:
        return None
    if fields is None:
        fields = [c.name for c in obj.__table__.columns]
    result = {}
    for name in fields:
        if not hasattr(obj, name):
            continue
        value = getattr(obj, name)
        if isinstance(value, datetime):
            value = value.isoformat(sep=' ')
        elif isinstance(value, Decimal):
            value = float(value)
        result[name] = value
    return result


# ---------------------------------------------------------------------------
# 职责分离（SoD）约束 §15.3
# ---------------------------------------------------------------------------
SOD_RULES = {
    'SOD-PUR-01': ('创建供应商 ∧ 审批 PO', ['create_supplier', 'update_supplier'], 'approve_purchase_order'),
    'SOD-QC-01': ('录入 IQC 结果 ∧ MRB 终裁', ['inspect_conclude'], 'mrb_decision'),
    'SOD-CHK-01': ('发起盘点 ∧ 审批盘点差异调整', ['freeze_inventory', 'recheck_inventory'], 'approve_check_variance'),
    'SOD-SCR-01': ('发起报废 ∧ 报废终审 ∧ 报废实物处置', ['create_scrap_order'], 'approve_scrap_order'),
    'SOD-SCR-02': ('报废终审 ∧ 报废实物处置', ['approve_scrap_order'], 'dispose_scrap_order'),
    'SOD-INV-01': ('库存过账 ∧ 红字冲销审批', ['post_stock'], 'reverse_stock'),
    'SOD-MAT-01': ('物料编码创建 ∧ 物料生效审批', ['create_material'], 'approve_material'),
}


def assert_sod(rule, user_id, forbidden_role_or_action, message,
               doc_no=None, resource_id=None, allow_admin_delegate=True):
    """检查用户是否触犯职责分离约束（§15.3）；违反返回 403 SOD_VIOLATION。

    管理员代审时强制写 `sod_delegated` 审计留痕，不参与业务终裁冲突拦截。
    doc_no / resource_id 存在时按同单据范围精确判定，避免全局一刀切。
    """
    if user_id is None:
        return
    from enhanced_app import AuditLog, User
    from sqlalchemy import or_

    actions = ([forbidden_role_or_action] if isinstance(forbidden_role_or_action, str)
               else list(forbidden_role_or_action))
    query = db.session.query(AuditLog.id).filter(
        AuditLog.user_id == user_id,
        AuditLog.action.in_(actions),
    )
    if doc_no and resource_id is not None:
        query = query.filter(or_(
            AuditLog.details.like(f'%"doc_no": "{doc_no}"%'),
            AuditLog.resource_id == resource_id,
        ))
    elif doc_no:
        query = query.filter(AuditLog.details.like(f'%"doc_no": "{doc_no}"%'))
    elif resource_id is not None:
        query = query.filter(AuditLog.resource_id == resource_id)
    done = query.first()
    if not done:
        return
    operator = db.session.get(User, user_id)
    if allow_admin_delegate and operator and (operator.is_super_admin or operator.is_admin):
        audit_log('sod_delegated', 'approval_instance', resource_id,
                  details={'rule': rule, 'conflict_action': actions,
                           'doc_no': doc_no, 'delegated_admin_id': user_id},
                  user_id=user_id)
        return
    fail(message, 'SOD_VIOLATION',
         {'rule': rule, 'conflict_action': actions, 'doc_no': doc_no})


def assert_not_self_approve(initiator_id, approver_id=None):
    approver_id = approver_id if approver_id is not None else current_user_id()
    if initiator_id is not None and approver_id is not None and int(initiator_id) == int(approver_id):
        fail('审批人不可审批自己发起的单据', 'DOC_STATE_INVALID',
             {'rule': 'R-AP-02', 'initiator_id': initiator_id})
