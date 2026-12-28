# -*- coding: utf-8 -*-
"""
物料审批流引擎与预警扫描服务
===========================
对应 docs/material_system_comprehensive_plan.md v2.0 §13、§14、§15.3。
"""

from datetime import timedelta
import json

from sqlalchemy import func, or_

from config.extensions import db
from services.material_support import (
    fail, num as _num, json_dumps, json_loads, next_doc_no,
    current_user_id, audit_log, snapshot, assert_not_self_approve,
    assert_sod,
)
from utils.time_utils import naive_now

# 审批矩阵默认阈值（可由 erp_approval_flows.conditions_json 覆盖）
DEFAULT_THRESHOLDS = {
    'purchase_requisition': [10000, 50000],
    'purchase_order': [20000, 100000],
    'inventory_check': [5000, 50000],
    'scrap_order': [5000, 50000],
}

DEFAULT_STEPS = {
    'material': ['物料管理员', '研发主管', '质量主管'],
    'material_version': ['研发主管', '质量主管'],
    'material_substitute': ['研发主管', '质量主管'],
    'bom': ['研发主管', '质量主管'],
    'supplier': ['采购经理', '质量经理'],
    'purchase_requisition': ['部门经理', '采购经理', '财务经理'],
    'purchase_order': ['采购经理', '财务经理', '总经理'],
    'stock_document:issue': ['部门主管'],
    'stock_document:over_issue': ['生产经理', '质量经理', '分管副总'],
    'stock_document:transfer': ['调出仓主管', '调入仓主管'],
    'stock_document:adjustment': ['仓储主管', '财务经理', '总经理'],
    'inventory_check': ['仓储主管', '财务经理', '总经理'],
    'scrap_order': ['仓储主管', '财务经理', '总经理'],
    'inspection:concession': ['质量工程师', '研发主管', '采购经理'],
    'stock_document': ['部门主管', '仓储主管'],
}


def _get_models():
    from enhanced_app import (
        Material, Warehouse, Location, Inventory, InventoryTransaction,
        InventoryCheck, InventoryCheckDetail, User,
    )
    from models.materials_erp import (
        Supplier, SupplierMaterial, PurchaseOrder,
        PurchaseOrderItem, MaterialBatch, StockReservation,
    )
    from models.materials_flow import (
        StockDocument, ApprovalFlow, ApprovalInstance, ApprovalStep,
        AlertRule, InventoryAlert, SnEvent, SupplierQualification,
    )
    return locals()


def _find_approver(role_name, exclude_ids=()):
    """按角色/职位名称查找审批人；排除发起人，兜底系统管理员。"""
    from enhanced_app import User
    exclude = set(exclude_ids or ())
    if not role_name:
        return None
    # 优先按职位精确匹配
    user = db.session.query(User).filter(
        User.is_active.isnot(False),
        User.position.like(f'%{role_name}%'),
        ~User.id.in_(exclude) if exclude else True,
    ).order_by(User.id).first()
    if user:
        return user.id
    # 退回按角色匹配
    user = db.session.query(User).filter(
        User.is_active.isnot(False),
        User.role.like(f'%{role_name}%'),
        ~User.id.in_(exclude) if exclude else True,
    ).order_by(User.id).first()
    if user:
        return user.id
    return None


def _step_roles(doc_type, amount, flow=None, biz_type=None):
    """根据流程定义、单据类型、金额与业务子类型确定审批链。"""
    roles = None
    if flow and flow.conditions_json:
        cfg = json_loads(flow.conditions_json) or {}
        rules = cfg.get('amount_rules') or []
        thresholds = [r for r in rules if _num(r.get('min_amount')) <= _num(amount)]
        if thresholds:
            roles = thresholds[-1].get('steps')
        roles = roles or cfg.get('steps')
    if not roles:
        key = f'{doc_type}:{biz_type}' if biz_type else doc_type
        roles = DEFAULT_STEPS.get(key) or DEFAULT_STEPS.get(doc_type) or ['部门主管']
    # 按金额分级扩展步骤：金额越大审批级数越多（§14.1）
    thresholds = DEFAULT_THRESHOLDS.get(doc_type)
    if thresholds and not (flow and flow.conditions_json):
        level = 2 if _num(amount) > thresholds[1] else (1 if _num(amount) > thresholds[0] else 0)
        if level == 0:
            roles = roles[:1]
        elif level == 1:
            roles = roles[:2]
    return roles or ['部门主管']


def start_approval(doc_type, doc_id, doc_no, amount=0, initiator_id=None,
                   biz_type=None, auto_approve_admin=True):
    """创建审批实例与步骤链。返回实例对象（已 add 未 commit）。"""
    m = _get_models()
    initiator_id = initiator_id if initiator_id is not None else current_user_id()
    flow = db.session.query(m['ApprovalFlow']).filter_by(
        doc_type=doc_type, enabled=True).order_by(m['ApprovalFlow'].version.desc()).first()
    roles = _step_roles(doc_type, amount, flow, biz_type)
    instance = m['ApprovalInstance'](
        flow_id=flow.id if flow else None,
        doc_type=doc_type, doc_id=doc_id, doc_no=doc_no,
        amount=amount, initiator_id=initiator_id,
        current_step=1, status='running', started_at=naive_now(),
    )
    db.session.add(instance)
    db.session.flush()
    for idx, role in enumerate(roles, start=1):
        approver_id = _find_approver(role, exclude_ids=[initiator_id] if auto_approve_admin else ())
        db.session.add(m['ApprovalStep'](
            instance_id=instance.id, step_no=idx, approver_role=role,
            approver_id=approver_id, mode='single', status='waiting',
            deadline_at=naive_now() + timedelta(hours=72),
        ))
    if not roles:
        instance.status = 'approved'
        instance.finished_at = naive_now()
    return instance


def _release_doc_reservations(doc_no):
    """审批驳回/撤回时释放该单据关联的库存预留（R-AP-01）。"""
    from models.materials_erp import StockReservation
    from services.stock_service import refresh_available

    if not doc_no:
        return 0
    rows = db.session.query(StockReservation).filter_by(
        reference_no=doc_no, status='active').all()
    affected = set()
    for row in rows:
        row.status = 'released'
        affected.add((row.material_id, row.warehouse_id))
    for material_id, warehouse_id in affected:
        refresh_available(material_id, warehouse_id)
    return len(rows)


def _sync_business_doc_on_approval(instance, action, user_id=None):
    """审批结果同步业务单据状态，驳回/撤回释放预留并留痕（R-AP-01/R-AP-04）。"""
    from enhanced_app import Material, InventoryCheck
    from models.materials_erp import (
        PurchaseRequisition, PurchaseOrder, Supplier, MaterialBom,
    )
    from models.materials_flow import (
        StockDocument, ScrapOrder, MaterialVersion, MaterialSubstitute,
    )

    doc_type = instance.doc_type
    doc_id = instance.doc_id
    model = {
        'stock_document': StockDocument, 'scrap_order': ScrapOrder,
        'purchase_requisition': PurchaseRequisition, 'purchase_order': PurchaseOrder,
        'inventory_check': InventoryCheck, 'material': Material,
        'material_version': MaterialVersion, 'material_substitute': MaterialSubstitute,
        'bom': MaterialBom, 'supplier': Supplier,
    }.get(doc_type)
    if not model:
        return None
    doc = db.session.get(model, doc_id)
    if not doc:
        return None
    before = snapshot(doc)
    released = 0
    if action == 'reject':
        target = 'draft' if doc_type in ('material', 'inventory_check') else (
            'cancelled' if doc_type in ('material_version', 'material_substitute') else 'rejected')
        if hasattr(doc, 'status'):
            doc.status = target
        released = _release_doc_reservations(instance.doc_no)
    elif action == 'withdraw':
        if hasattr(doc, 'status') and doc.status in ('pending', 'pending_tech', 'pending_approval'):
            doc.status = 'draft'
        released = _release_doc_reservations(instance.doc_no)
    elif action == 'approve' and instance.status == 'approved':
        if hasattr(doc, 'status') and doc.status in ('pending', 'pending_approval'):
            doc.status = 'approved'
            if hasattr(doc, 'approved_by') and doc.approved_by is None:
                doc.approved_by = user_id
            if hasattr(doc, 'approved_at') and doc.approved_at is None:
                doc.approved_at = naive_now()
    if released or before != snapshot(doc):
        audit_log(f'approval_{action}_sync_doc', doc_type, doc_id,
                  before=before, after=snapshot(doc),
                  details={'doc_no': instance.doc_no, 'released_reservations': released},
                  user_id=user_id)
    return doc


def act_approval(instance_id, action, comment=None, user_id=None,
                 delegate_from=None, target_user_id=None):
    """审批动作：approve / reject / transfer / withdraw。

    审批通过与业务状态变更在同一事务内完成；调用方负责 commit。
    """
    m = _get_models()
    user_id = user_id if user_id is not None else current_user_id()
    instance = db.session.get(m['ApprovalInstance'], instance_id)
    if not instance:
        fail('审批实例不存在', 'NOT_FOUND')
    if instance.status != 'running':
        fail(f'审批实例已结束（{instance.status}）', 'DOC_STATE_INVALID')

    if action == 'withdraw':
        if instance.initiator_id != user_id:
            from enhanced_app import User
            operator = db.session.get(User, user_id)
            if not (operator and (operator.is_super_admin or operator.is_admin)):
                fail('仅发起人可撤回审批', 'PERMISSION_DENIED')
        first = db.session.query(m['ApprovalStep']).filter_by(
            instance_id=instance.id, step_no=1).first()
        if first and first.status != 'waiting':
            fail('首步已处理，不可撤回', 'DOC_STATE_INVALID')
        instance.status = 'cancelled'
        instance.finished_at = naive_now()
        for step in db.session.query(m['ApprovalStep']).filter_by(instance_id=instance.id).all():
            if step.status == 'waiting':
                step.status = 'skipped'
        _sync_business_doc_on_approval(instance, 'withdraw', user_id)
        audit_log('withdraw_approval', 'approval_instance', instance.id,
                  details={'doc_no': instance.doc_no}, user_id=user_id)
        return {'status': instance.status, 'doc_no': instance.doc_no}

    step = db.session.query(m['ApprovalStep']).filter_by(
        instance_id=instance.id, step_no=instance.current_step, status='waiting').first()
    if not step:
        fail('当前无待处理审批步骤', 'DOC_STATE_INVALID')

    if action == 'transfer':
        if not target_user_id:
            fail('转办必须指定目标审批人', 'VALIDATION_ERROR')
        if step.approver_id and step.approver_id != user_id:
            from enhanced_app import User
            operator = db.session.get(User, user_id)
            if not (operator and (operator.is_super_admin or operator.is_admin)):
                fail('仅本步骤审批人或管理员可转办', 'PERMISSION_DENIED')
        step.delegate_from = step.approver_id or user_id
        step.approver_id = target_user_id
        # 保持 waiting：转办不等于审批完成，否则审批链会卡死
        step.comment = (step.comment or '') + f' [转办至 {target_user_id}]'
        audit_log('transfer_approval', 'approval_instance', instance.id,
                  before={'approver_id': step.delegate_from, 'status': step.status},
                  after={'approver_id': target_user_id, 'status': 'waiting'},
                  details={'to_user_id': target_user_id, 'doc_no': instance.doc_no},
                  user_id=user_id)
        return {'status': 'running', 'step_no': step.step_no, 'approver_id': target_user_id}

    assert_not_self_approve(instance.initiator_id, user_id)
    if step.approver_id and step.approver_id != user_id:
        # 管理员可代审，但强制留痕
        from enhanced_app import User
        operator = db.session.get(User, user_id)
        if not (operator and (operator.is_super_admin or operator.is_admin)):
            fail('当前用户不是本步骤指定审批人', 'PERMISSION_DENIED',
                 {'required_approver_id': step.approver_id})

    if action == 'reject':
        if not comment:
            fail('驳回必须填写审批意见', 'VALIDATION_ERROR')
        step.status = 'rejected'
        step.comment = comment
        step.acted_at = naive_now()
        instance.status = 'rejected'
        instance.finished_at = naive_now()
        _sync_business_doc_on_approval(instance, 'reject', user_id)
        audit_log('reject_approval', 'approval_instance', instance.id,
                  details={'doc_no': instance.doc_no, 'comment': comment}, user_id=user_id)
        return {'status': instance.status, 'doc_no': instance.doc_no}

    if action != 'approve':
        fail(f'不支持的审批动作: {action}')

    # 职责分离：按单据类型执行 §15.3 刚性约束
    if instance.doc_type in ('purchase_order', 'supplier'):
        assert_sod('SOD-PUR-01', user_id, ['create_supplier', 'update_supplier'],
                   '创建供应商者不可审批采购订单', doc_no=instance.doc_no,
                   resource_id=instance.doc_id)
    elif instance.doc_type == 'material':
        assert_sod('SOD-MAT-01', user_id, 'create_material',
                   '物料编码创建人不可审批物料生效', doc_no=instance.doc_no,
                   resource_id=instance.doc_id)
    elif instance.doc_type == 'stock_document' and instance.doc_no.startswith('REV'):
        assert_sod('SOD-INV-01', user_id, 'post_stock',
                   '库存过账人不可审批红字冲销', doc_no=instance.doc_no,
                   resource_id=instance.doc_id)
    step.status = 'approved'
    step.comment = comment
    step.acted_at = naive_now()
    step.delegate_from = delegate_from
    next_step = db.session.query(m['ApprovalStep']).filter_by(
        instance_id=instance.id, step_no=instance.current_step + 1).first()
    if next_step:
        instance.current_step = next_step.step_no
        status = 'running'
    else:
        instance.status = 'approved'
        instance.finished_at = naive_now()
        status = 'approved'
    _sync_business_doc_on_approval(instance, 'approve', user_id)
    audit_log('approve_approval', 'approval_instance', instance.id,
              details={'doc_no': instance.doc_no, 'step_no': step.step_no,
                       'comment': comment}, user_id=user_id)
    return {'status': status, 'doc_no': instance.doc_no, 'current_step': instance.current_step}


# ---------------------------------------------------------------------------
# 预警引擎（12 类，§13.1）
# ---------------------------------------------------------------------------
ALERT_DEFS = {
    'low_stock': '低库存', 'reorder_point': '低于再订货点', 'over_stock': '超储',
    'stagnant': '呆滞料', 'expiry': '临期/过期', 'qc_timeout': '质检超期',
    'po_overdue': '采购逾期', 'transfer_timeout': '调拨在途超时',
    'check_variance': '盘点差异未闭环', 'cert_expiry': '资质到期',
    'return_overdue': '退料逾期', 'sn_anomaly': '序列号异常',
}

ALERT_NOTIFY_ROLES = {
    'low_stock': ['计划员', '采购员'],
    'reorder_point': ['采购员'],
    'over_stock': ['计划员', '财务经理'],
    'stagnant': ['计划员', '物料管理员', '财务经理'],
    'expiry': ['仓管员', '质量工程师', '计划员'],
    'qc_timeout': ['质量主管'],
    'po_overdue': ['采购员', '采购经理'],
    'transfer_timeout': ['仓管员', '仓储主管'],
    'check_variance': ['仓储主管', '财务经理'],
    'cert_expiry': ['采购员', '质量工程师'],
    'return_overdue': ['生产主管', '仓管员'],
    'sn_anomaly': ['质量主管', '仓储主管'],
}


def _load_alert_rules():
    """读取全部预警规则，按具体度排序（material > warehouse > category > global）。"""
    from models.materials_flow import AlertRule
    rows = db.session.query(AlertRule).all()
    priority = {'material': 4, 'warehouse': 3, 'category': 2, 'global': 1}
    return sorted(rows, key=lambda r: priority.get(r.scope_type, 0), reverse=True)


def _match_rule(rules, rule_code, material=None, warehouse_id=None, include_disabled=False):
    category_id = getattr(material, 'category_id', None) if material else None
    for rule in rules:
        if rule.rule_code != rule_code:
            continue
        if not include_disabled and rule.enabled is False:
            continue
        scope = rule.scope_type or 'global'
        sid = int(rule.scope_id or 0)
        if scope == 'global':
            return rule
        if scope == 'material' and material and sid == material.id:
            return rule
        if scope == 'warehouse' and warehouse_id and sid == warehouse_id:
            return rule
        if scope == 'category' and category_id and sid == category_id:
            return rule
    return None


def _rule_threshold(rule, key, default):
    if not rule:
        return default
    cfg = json_loads(rule.threshold_json) or {}
    value = cfg.get(key, cfg.get('threshold'))
    return _num(value) if value is not None else default


def _in_cooldown(rule, alert_type, material_id, warehouse_id, location_id, batch_no, now):
    """冷却期内已消警/忽略的同类预警不重复推送。"""
    if not rule or not rule.cooldown_hours:
        return False
    from models.materials_flow import InventoryAlert
    since = now - timedelta(hours=int(rule.cooldown_hours))
    row = db.session.query(InventoryAlert).filter(
        InventoryAlert.rule_code == (rule.rule_code or alert_type),
        InventoryAlert.status.in_(('resolved', 'ignored')),
        or_(InventoryAlert.resolved_at >= since, InventoryAlert.last_triggered_at >= since),
        InventoryAlert.material_id == material_id,
        InventoryAlert.warehouse_id == warehouse_id,
        InventoryAlert.location_id == location_id,
        InventoryAlert.batch_no == (batch_no or ''),
    ).first()
    return row is not None


def _notify_alert(alert, rule=None):
    """按规则 notify_roles 或默认角色推送站内通知（去重）。"""
    from enhanced_app import Notification
    from models.materials_flow import InventoryAlert

    roles = []
    if rule and rule.notify_roles:
        roles = json_loads(rule.notify_roles) or []
    if not roles:
        roles = ALERT_NOTIFY_ROLES.get(alert.alert_type, [])
    sent = 0
    seen = set()
    for role in roles:
        uid = _find_approver(role)
        if not uid or uid in seen:
            continue
        seen.add(uid)
        exists = db.session.query(Notification.id).filter_by(
            user_id=uid, type='material_alert', link=f'/materials/alerts?id={alert.id}').first()
        if exists:
            continue
        db.session.add(Notification(
            user_id=uid, type='material_alert',
            title=f"[{alert.severity}] {alert.title or ALERT_DEFS.get(alert.alert_type)}",
            content=alert.message or alert.title or ALERT_DEFS.get(alert.alert_type, ''),
            link=f'/materials/alerts?id={alert.id}',
        ))
        sent += 1
    return sent


def scan_approval_timeouts(commit=True):
    """审批超时催办（24h 提醒、72h 升级上级；R-AP-03）。"""
    from enhanced_app import Notification
    from models.materials_flow import ApprovalInstance, ApprovalStep

    now = naive_now()
    reminded = 0
    steps = db.session.query(ApprovalStep).join(
        ApprovalInstance, ApprovalStep.instance_id == ApprovalInstance.id
    ).filter(
        ApprovalInstance.status == 'running',
        ApprovalStep.status == 'waiting',
        ApprovalStep.deadline_at.isnot(None),
    ).all()
    for step in steps:
        elapsed_h = (now - step.deadline_at).total_seconds() / 3600.0
        if elapsed_h < 24:
            continue
        target = step.approver_id
        if elapsed_h >= 72 and step.approver_role:
            escalated = _find_approver(step.approver_role, exclude_ids=[target] if target else ())
            if escalated:
                target = escalated
        if not target:
            continue
        key = f'approval-timeout:{step.id}:{int(elapsed_h // 24)}'
        exists = db.session.query(Notification.id).filter_by(
            user_id=target, type='approval_timeout', link=key).first()
        if exists:
            continue
        db.session.add(Notification(
            user_id=target, type='approval_timeout',
            title='审批超时催办' if elapsed_h < 72 else '审批超时升级',
            content=f'单据 {step.instance.doc_no} 第 {step.step_no} 步审批已超时，请及时处理',
            link=key,
        ))
        audit_log('approval_timeout', 'approval_instance', step.instance_id,
                  details={'step_id': step.id, 'elapsed_hours': round(elapsed_h, 1),
                           'escalated': elapsed_h >= 72}, user_id=target)
        reminded += 1
    if commit:
        db.session.commit()
    return {'reminded': reminded, 'checked_at': now}


def _upsert_alert(m, rule_code, alert_type, severity, current_value, threshold_value,
                  material_id=None, warehouse_id=None, location_id=None,
                  batch_no=None, title=None, message=None, doc_no=None):
    query = db.session.query(m['InventoryAlert']).filter_by(
        rule_code=rule_code, alert_type=alert_type, status='active',
        material_id=material_id, warehouse_id=warehouse_id,
        location_id=location_id, batch_no=batch_no or '',
    )
    alert = query.first()
    now = naive_now()
    if alert:
        alert.current_value = current_value
        alert.threshold_value = threshold_value
        alert.severity = severity
        alert.last_triggered_at = now
        if title:
            alert.title = title
        if message:
            alert.message = message
        if doc_no:
            alert.doc_no = doc_no
        return alert, False
    alert = m['InventoryAlert'](
        rule_code=rule_code, alert_type=alert_type, severity=severity,
        material_id=material_id, warehouse_id=warehouse_id,
        location_id=location_id, batch_no=batch_no or '',
        current_value=current_value, threshold_value=threshold_value,
        status='active', title=title or ALERT_DEFS.get(alert_type, alert_type),
        message=message, first_triggered_at=now, last_triggered_at=now,
        doc_no=doc_no,
    )
    db.session.add(alert)
    return alert, True


def _resolve_stale(m, alert_type, active_keys):
    """条件恢复后自动消警。"""
    stale = db.session.query(m['InventoryAlert']).filter(
        m['InventoryAlert'].alert_type == alert_type,
        m['InventoryAlert'].status == 'active',
    ).all()
    for row in stale:
        key = (row.material_id, row.warehouse_id, row.location_id, row.batch_no or '')
        if key not in active_keys:
            row.status = 'resolved'
            row.resolved_at = naive_now()
            row.resolve_note = '条件恢复，系统自动消警'


def scan_alerts(rule_types=None, commit=True, notify=True):
    """扫描全部（或指定）预警规则，支持规则覆盖/冷却期/站内通知，返回新增预警数量。"""
    from services.stock_service import available_qty, on_hand_qty, reserved_qty

    m = _get_models()
    now = naive_now()
    created = 0
    notified = 0
    targets = set(rule_types or ALERT_DEFS.keys())
    all_rules = _load_alert_rules()
    rules = [r for r in all_rules if r.enabled is not False]

    def emit(alert_type, key, rule_code, severity, current_value, threshold_value, **kwargs):
        nonlocal created, notified
        material = db.session.get(m['Material'], kwargs.get('material_id')) if kwargs.get('material_id') else None
        if _match_rule(all_rules, rule_code, material, kwargs.get('warehouse_id'),
                       include_disabled=True) and not _match_rule(
                           rules, rule_code, material, kwargs.get('warehouse_id')):
            return
        rule = _match_rule(rules, rule_code, material, kwargs.get('warehouse_id'))
        if _in_cooldown(rule, alert_type, kwargs.get('material_id'), kwargs.get('warehouse_id'),
                        kwargs.get('location_id'), kwargs.get('batch_no'), now):
            return
        alert, is_new = _upsert_alert(m, rule_code, alert_type, severity,
                                      current_value, threshold_value, **kwargs)
        if is_new:
            created += 1
            if notify:
                notified += _notify_alert(alert, rule)
        active_keys[alert_type].add(tuple(key))

    active_keys = {t: set() for t in targets}

    # 1/2/3: 低库存 / 再订货点 / 超储（按物料+仓库）
    if targets & {'low_stock', 'reorder_point', 'over_stock'}:
        inv_rows = db.session.query(
            m['Inventory'].material_id, m['Inventory'].warehouse_id,
        ).distinct().all()
        scope = {(material_id, warehouse_id) for material_id, warehouse_id in inv_rows}
        # 零库存物料同样需要预警（按默认仓库或物料级）
        for mat in db.session.query(m['Material']).filter(
                m['Material'].status == 'active').all():
            scope.add((mat.id, mat.default_warehouse_id))
        for material_id, warehouse_id in scope:
            material = db.session.get(m['Material'], material_id)
            if not material or material.status != 'active':
                continue
            avail = available_qty(material_id, warehouse_id)
            hand = on_hand_qty(material_id, warehouse_id)
            r_low = _match_rule(rules, 'low_stock', material, warehouse_id)
            r_reorder = _match_rule(rules, 'reorder_point', material, warehouse_id)
            r_over = _match_rule(rules, 'over_stock', material, warehouse_id)
            safety = _rule_threshold(r_low, 'safety_stock', _num(material.safety_stock))
            reorder = _rule_threshold(
                r_reorder, 'reorder_point',
                _num(material.reorder_point) if material.reorder_point else safety * 1.2)
            max_stock = _rule_threshold(
                r_over, 'max_stock',
                _num(material.max_stock) if material.max_stock else safety * 3)
            if 'low_stock' in targets and safety > 0 and avail < safety:
                emit('low_stock', (material_id, warehouse_id, None, ''), 'low_stock',
                     'critical' if avail <= 0 else 'warning', avail, safety,
                     material_id=material_id, warehouse_id=warehouse_id,
                     title=f'低库存：{material.code}',
                     message=f'{material.name} 可用量 {avail:g} < 安全库存 {safety:g}')
            if 'reorder_point' in targets and reorder > 0 and avail < reorder:
                emit('reorder_point', (material_id, warehouse_id, None, ''), 'reorder_point',
                     'warning', avail, reorder,
                     material_id=material_id, warehouse_id=warehouse_id,
                     title=f'低于再订货点：{material.code}',
                     message=f'{material.name} 可用量 {avail:g} < 再订货点 {reorder:g}')
            if 'over_stock' in targets and max_stock > 0 and hand > max_stock:
                emit('over_stock', (material_id, warehouse_id, None, ''), 'over_stock',
                     'warning', hand, max_stock,
                     material_id=material_id, warehouse_id=warehouse_id,
                     title=f'超储：{material.code}',
                     message=f'{material.name} 现有量 {hand:g} > 最高库存 {max_stock:g}')

    # 4: 呆滞料（最近出库/领用 >= 90 天，入库不计入）
    if 'stagnant' in targets:
        rows = db.session.query(
            m['Inventory'].material_id, m['Inventory'].warehouse_id,
            func.max(m['Inventory'].last_out_date),
            func.sum(m['Inventory'].quantity),
        ).filter(m['Inventory'].quantity > 0).group_by(
            m['Inventory'].material_id, m['Inventory'].warehouse_id).all()
        for material_id, warehouse_id, last_out, total in rows:
            if last_out is None:
                last_out = db.session.query(func.max(m['InventoryTransaction'].created_at)).filter(
                    m['InventoryTransaction'].material_id == material_id,
                    m['InventoryTransaction'].warehouse_id == warehouse_id,
                    m['InventoryTransaction'].transaction_type.in_(('out', 'transfer')),
                ).scalar()
            days = (now - last_out).days if last_out else 365
            rule = _match_rule(rules, 'stagnant', db.session.get(m['Material'], material_id),
                               warehouse_id)
            threshold = _rule_threshold(rule, 'days', 90)
            if days >= threshold:
                emit('stagnant', (material_id, warehouse_id, None, ''), 'stagnant',
                     'warning', days, threshold, material_id=material_id,
                     warehouse_id=warehouse_id,
                     title='呆滞料预警', message=f'最近出库距今 {days} 天，库存 {_num(total):g}')

    # 5: 临期/过期
    if 'expiry' in targets:
        batches = db.session.query(m['MaterialBatch']).filter(
            m['MaterialBatch'].quantity > 0,
            m['MaterialBatch'].expiry_date.isnot(None),
        ).all()
        for b in batches:
            days = (b.expiry_date - now).days
            rule = _match_rule(rules, 'expiry', db.session.get(m['Material'], b.material_id),
                               b.warehouse_id)
            threshold = _rule_threshold(rule, 'days', 90)
            if days <= threshold:
                emit('expiry', (b.material_id, b.warehouse_id, b.location_id, b.batch_no),
                     'expiry', 'critical' if days <= 0 else 'warning', days,
                     min(30, threshold),
                     material_id=b.material_id, warehouse_id=b.warehouse_id,
                     location_id=b.location_id, batch_no=b.batch_no,
                     title=f'批次临期/过期：{b.batch_no}',
                     message=f'剩余效期 {days} 天')

    # 6: 质检超期（待检库位停留 > 3 工作日）
    if 'qc_timeout' in targets:
        qc_rows = db.session.query(m['Inventory']).filter(
            (m['Inventory'].qc_status == 'pending') |
            (m['Inventory'].qc_status == 'blocked'),
        ).all()
        for row in qc_rows:
            elapsed = (now - (row.created_at or now)).days
            rule = _match_rule(rules, 'qc_timeout', db.session.get(m['Material'], row.material_id),
                               row.warehouse_id)
            threshold = _rule_threshold(rule, 'days', 3)
            if elapsed > threshold:
                emit('qc_timeout', (row.material_id, row.warehouse_id, row.location_id, ''),
                     'qc_timeout', 'warning', elapsed, threshold,
                     material_id=row.material_id, warehouse_id=row.warehouse_id,
                     location_id=row.location_id, title='质检超期',
                     message=f'待检/冻结已停留 {elapsed} 天')

    # 7: 采购逾期
    if 'po_overdue' in targets:
        orders = db.session.query(m['PurchaseOrder']).filter(
            m['PurchaseOrder'].status.in_(('approved', 'partial')),
            or_(m['PurchaseOrder'].confirmed_date < now,
                m['PurchaseOrder'].expected_date < now),
        ).all()
        for order in orders:
            emit('po_overdue', (None, None, None, order.po_no), 'po_overdue', 'warning',
                 1, 0, doc_no=order.po_no, title=f'采购逾期：{order.po_no}',
                 message='订单交期已过且未收齐')

    # 8: 调拨在途超时
    if 'transfer_timeout' in targets:
        trfs = db.session.query(m['StockDocument']).filter(
            m['StockDocument'].doc_type == 'transfer',
            m['StockDocument'].status == 'in_transit',
            m['StockDocument'].updated_at < now - timedelta(days=3),
        ).all()
        for doc in trfs:
            emit('transfer_timeout', (None, doc.to_warehouse_id, None, doc.doc_no),
                 'transfer_timeout', 'warning', 3, 3,
                 warehouse_id=doc.to_warehouse_id, doc_no=doc.doc_no,
                 title=f'调拨在途超时：{doc.doc_no}', message='调出超过 3 天未签收')

    # 9: 盘点差异未闭环
    if 'check_variance' in targets:
        checks = db.session.query(m['InventoryCheck']).filter(
            m['InventoryCheck'].status.in_(('reviewing', 'pending_approval')),
            m['InventoryCheck'].updated_at < now - timedelta(days=2),
        ).all()
        for chk in checks:
            emit('check_variance', (None, chk.warehouse_id, None, chk.check_no),
                 'check_variance', 'warning', 2, 2,
                 warehouse_id=chk.warehouse_id, doc_no=chk.check_no,
                 title=f'盘点差异未闭环：{chk.check_no}', message='差异复核/审批超过 2 天')

    # 10: 资质到期
    if 'cert_expiry' in targets:
        certs = db.session.query(m['SupplierQualification']).filter(
            m['SupplierQualification'].expiry_at.isnot(None),
            m['SupplierQualification'].expiry_at <= now + timedelta(days=30),
            m['SupplierQualification'].status == 'valid',
        ).all()
        for cert in certs:
            days = (cert.expiry_at - now).days
            emit('cert_expiry', (None, None, None, f'{cert.supplier_id}:{cert.cert_type}'),
                 'cert_expiry', 'warning', days, 30,
                 title=f'供应商资质到期：{cert.cert_type}', message=f'剩余 {days} 天')

    # 11: 退料逾期（工单完工超 3 天仍有未退余料）
    if 'return_overdue' in targets:
        from models.materials_flow import StockDocumentItem
        rule = _match_rule(rules, 'return_overdue')
        days = int(_rule_threshold(rule, 'days', 3))
        issues = db.session.query(m['StockDocument']).filter(
            m['StockDocument'].doc_type == 'issue',
            m['StockDocument'].work_order_no.isnot(None),
            m['StockDocument'].status.in_(('completed', 'partial')),
            m['StockDocument'].completed_at <= now - timedelta(days=days),
        ).all()
        for issue in issues:
            issued = sum(_num(i.quantity) for i in db.session.query(StockDocumentItem).filter_by(
                document_id=issue.id).all())
            returned = db.session.query(func.coalesce(func.sum(StockDocumentItem.quantity), 0)).join(
                m['StockDocument'], StockDocumentItem.document_id == m['StockDocument'].id
            ).filter(
                m['StockDocument'].doc_type == 'return',
                m['StockDocument'].source_no == issue.doc_no,
                m['StockDocument'].status == 'completed',
            ).scalar()
            if issued - _num(returned) > 1e-6:
                emit('return_overdue', (None, issue.from_warehouse_id, None, issue.doc_no),
                     'return_overdue', 'info', days, days,
                     warehouse_id=issue.from_warehouse_id, doc_no=issue.doc_no,
                     title=f'退料逾期：{issue.doc_no}',
                     message=f'工单 {issue.work_order_no} 完工超 {days} 天仍有未退余料 '
                             f'{_qty(issued - _num(returned)):g}')

    # 12: 序列号异常（状态与库位不符 / 已发运未绑定客户 / 同单据重复入库事件）
    if 'sn_anomaly' in targets:
        from enhanced_app import SerialNumber
        from models.materials_flow import SnBinding
        invalid_types = {'inspection', 'quarantine', 'nonconforming', 'scrap'}
        for sn in db.session.query(SerialNumber).all():
            loc = db.session.get(m['Location'], sn.location_id) if sn.location_id else None
            reason = None
            if sn.status in ('in_stock', 'reserved', 'available') and loc and (loc.type or '') in invalid_types:
                reason = f'状态 {sn.status} 与库位类型 {loc.type} 不符'
            elif sn.status == 'shipped' and not db.session.query(SnBinding.id).filter_by(
                    serial_number=sn.serial_number, binding_type='customer', status='active').first():
                reason = '已发运但未绑定客户'
            if reason:
                emit('sn_anomaly', (sn.material_id, sn.warehouse_id, sn.location_id, sn.serial_number),
                     'sn_anomaly', 'critical', 1, 0,
                     material_id=sn.material_id, warehouse_id=sn.warehouse_id,
                     location_id=sn.location_id, doc_no=sn.serial_number,
                     title=f'序列号异常：{sn.serial_number}', message=reason)
        dups = db.session.query(m['SnEvent'].serial_number, m['SnEvent'].doc_no,
                                func.count(m['SnEvent'].id)).filter(
            m['SnEvent'].event_type == 'inbound').group_by(
            m['SnEvent'].serial_number, m['SnEvent'].doc_no).having(
            func.count(m['SnEvent'].id) > 1).all()
        for serial_number, doc_no, cnt in dups:
            emit('sn_anomaly', (None, None, None, f'dup:{serial_number}:{doc_no}'),
                 'sn_anomaly', 'critical', cnt, 1, doc_no=doc_no,
                 title=f'序列号异常：{serial_number}',
                 message=f'同一单据 {doc_no} 重复入库 {cnt} 次')

    for alert_type in targets:
        _resolve_stale(m, alert_type, active_keys[alert_type])

    if commit:
        db.session.commit()
    return {'created': created, 'notified': notified,
            'types': sorted(targets), 'scanned_at': now}
