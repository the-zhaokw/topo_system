# -*- coding: utf-8 -*-
"""
物料全链路扩展 API（v2.0）
==========================
对应 docs/material_system_comprehensive_plan.md v2.0 §4–§11、§13–§17、§19.1。

挂载在 /api/materials 下，与既有 materials / materials_erp 蓝图并存，
所有新增路由均经 before_request 权限守卫（fail-closed）与统一错误码。
"""

import json
from datetime import timedelta
from functools import wraps

from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required
from sqlalchemy import func, or_

from config.extensions import db
from services.material_support import (
    MaterialError, fail, qty as _qty, price as _price, money as _money,
    num as _num, as_bool, parse_dt, json_dumps, json_loads, next_doc_no,
    current_user_id, audit_log, snapshot, assert_not_self_approve, assert_sod,
)
from services.stock_service import (
    post_stock, reverse_stock, available_qty, on_hand_qty, reserved_qty,
    frozen_qty, pick_fefo, refresh_available,
)
from services.material_flow_service import (
    start_approval, act_approval, scan_alerts, scan_approval_timeouts, ALERT_DEFS,
)
from utils.time_utils import naive_now, to_utc_iso
from models.materials_flow import (
    SpecTemplate, SpecField, SpecValue, MaterialVersion, MaterialSubstitute,
    SupplierQualification, SupplierPriceTier, PurchaseOrderChange,
    StockDocument, StockDocumentItem, ScrapOrder, ScrapItem,
    SnBinding, SnEvent, AlertRule, InventoryAlert,
    ApprovalFlow, ApprovalInstance, ApprovalStep,
)

materials_flow_bp = Blueprint('materials_flow', __name__, url_prefix='/materials')

READ = 'material:view'
MASTER = 'material:category_manage'
CREATE = 'material:create'
EDIT = 'material:edit'
DELETE = 'material:delete'
INV_VIEW = 'material:inventory_view'
INV_EDIT = 'material:inventory_edit'
WAREHOUSE = 'material:warehouse_manage'
SERIAL = 'material:serial_manage'
REPORT = 'material:view_reports'
QUALITY_VIEW = 'material:quality_view'
QUALITY_EDIT = 'material:quality_edit'
QUALITY_APPROVE = 'material:quality_approve'
APPROVE = 'material:approve'
SCRAP_APPROVE = 'material:scrap_approve'
ALERT_MANAGE = 'material:alert_manage'
TRACE_VIEW = 'material:trace_view'


def _guard():
    """集中权限守卫：按路径与方法映射权限码，未映射端点默认拒绝（fail-closed）。"""
    if request.method == 'OPTIONS':
        return None
    path = request.path or ''
    method = request.method
    from flask_jwt_extended import verify_jwt_in_request, get_jwt_identity
    from utils.permission_unified import check_perm
    from enhanced_app import User

    try:
        verify_jwt_in_request()
    except Exception:
        return jsonify({'error': '未登录或登录已过期', 'code': 'UNAUTHORIZED'}), 401

    code = None
    if path.endswith('/permissions/matrix') or path.endswith('/validation-rules'):
        code = READ
    elif '/spec-templates' in path or '/next-code' in path:
        code = MASTER if method != 'GET' else READ
    elif '/spec-values' in path:
        code = MASTER if method != 'GET' else READ
    elif '/versions' in path or '/substitutes' in path:
        code = EDIT if method != 'GET' else READ
    elif '/boms/' in path and ('/explode' in path or '/kitting' in path):
        code = REPORT if method == 'GET' else EDIT
    elif '/qualifications' in path or '/price-tiers' in path or '/suppliers/performance' in path:
        code = EDIT if method != 'GET' else REPORT
    elif '/purchase-orders/' in path and path.endswith('/changes'):
        code = EDIT if method != 'GET' else READ
    elif '/stock-documents' in path:
        if method == 'GET':
            code = INV_VIEW
        elif path.endswith('/approve') or path.endswith('/reverse'):
            code = APPROVE
        else:
            code = INV_EDIT
    elif '/inventory-checks' in path:
        if method == 'GET':
            code = INV_VIEW
        elif path.endswith('/approve-variance'):
            code = APPROVE
        else:
            code = INV_EDIT
    elif '/scrap-orders' in path:
        if method == 'GET':
            code = INV_VIEW
        elif path.endswith('/approve'):
            code = SCRAP_APPROVE
        else:
            code = INV_EDIT
    elif '/freeze' in path:
        code = INV_EDIT
    elif '/recall-impact' in path or '/trace' in path or '/sn-bindings' in path or '/serial-trace/' in path:
        code = TRACE_VIEW if method == 'GET' else SERIAL
    elif '/batches' in path or '/serial-numbers' in path:
        code = SERIAL if method != 'GET' else READ
    elif '/alert-rules' in path:
        code = ALERT_MANAGE if method != 'GET' else INV_VIEW
    elif '/alerts' in path:
        code = INV_VIEW if method == 'GET' else INV_EDIT
    elif '/approvals' in path:
        code = APPROVE
    elif '/approval-flows' in path:
        code = '__admin__'
    elif '/reports/' in path:
        if path.endswith('/export'):
            code = 'material:export'
        elif 'quality' in path:
            code = QUALITY_VIEW
        elif 'trace' in path:
            code = TRACE_VIEW
        else:
            code = REPORT
    elif '/dashboard' in path:
        code = READ
    else:
        code = {'GET': READ, 'POST': CREATE, 'PUT': EDIT, 'DELETE': DELETE}.get(method)

    user = db.session.get(User, get_jwt_identity())
    if not user:
        return jsonify({'error': '用户不存在', 'code': 'UNAUTHORIZED'}), 401
    if code == '__admin__':
        from utils.permission_unified import is_system_admin
        if not is_system_admin(user):
            return jsonify({'error': '需要管理员权限', 'code': 'ADMIN_REQUIRED'}), 403
    elif code and not check_perm(user, code):
        return jsonify({'error': f'缺少权限：{code}', 'code': 'PERMISSION_DENIED',
                        'required_permission': code}), 403
    from services.warehouse_scope import enforce_warehouse_scope
    return enforce_warehouse_scope()


materials_flow_bp.before_request(_guard)


def _json():
    return request.get_json(silent=True) or {}


def _handle(fn):
    """统一捕获 MaterialError，保证返回 {'error','code','details'}。"""
    @wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except MaterialError as e:
            db.session.rollback()
            body, status = e.to_response()
            return jsonify(body), status
    return wrapper


def _models():
    from enhanced_app import (
        MaterialCategory, Material, Warehouse, Location, Inventory,
        SerialNumber, InventoryTransaction, InventoryCheck, InventoryCheckDetail,
        AuditLog,
    )
    from models.materials_erp import (
        Supplier, SupplierMaterial, MaterialBatch, PurchaseOrder, PurchaseOrderItem,
        MaterialBom, MaterialBomItem, StockReservation,
    )
    return locals()


def _serialize(obj):
    if obj is None:
        return None
    if hasattr(obj, 'to_dict'):
        return obj.to_dict()
    return {c.name: getattr(obj, c.name) for c in obj.__table__.columns}


def _paginate(query, serializer=None):
    page = max(1, int(request.args.get('page', 1) or 1))
    per_page = min(200, max(1, int(request.args.get('per_page', 50) or 50)))
    total = query.count()
    rows = query.offset((page - 1) * per_page).limit(per_page).all()
    data = [serializer(r) if serializer else _serialize(r) for r in rows]
    return {'items': data, 'rows': data, 'total': total, 'page': page, 'per_page': per_page}


# ===========================================================================
# 模块一：分类编码与参数模板
# ===========================================================================
@materials_flow_bp.route('/categories/<int:category_id>/next-code', methods=['GET'])
@_handle
def category_next_code(category_id):
    m = _models()
    cat = db.session.get(m['MaterialCategory'], category_id)
    if not cat:
        fail('分类不存在', 'NOT_FOUND')
    prefix = cat.code_prefix
    if not prefix:
        fail('分类未配置 code_prefix，无法生成物料编码', 'VALIDATION_ERROR',
             {'category_id': category_id})
    seg = cat.code.split('-') if cat.code else []
    mid = seg[1] if len(seg) > 1 else '00'
    head = f'{prefix}-{mid}-'
    value = db.session.query(func.max(m['Material'].code)).filter(
        m['Material'].code.like(head + '%')).scalar()
    seq = 1
    if value:
        try:
            seq = int(str(value).rsplit('-', 1)[-1]) + 1
        except ValueError:
            seq = 1
    return {'category_id': category_id, 'code_prefix': prefix,
            'next_code': f'{head}{seq:06d}'}


@materials_flow_bp.route('/spec-templates', methods=['GET', 'POST'])
@_handle
def spec_templates():
    if request.method == 'GET':
        q = db.session.query(SpecTemplate)
        if request.args.get('category_id'):
            q = q.filter(SpecTemplate.category_id == request.args['category_id'])
        return _paginate(q.order_by(SpecTemplate.id))
    data = _json()
    if not data.get('code') or not data.get('name'):
        fail('模板编码与名称必填')
    if db.session.query(SpecTemplate).filter_by(code=data['code']).first():
        fail('模板编码已存在', 'MASTER_DATA_CONFLICT')
    tpl = SpecTemplate(code=data['code'], name=data['name'],
                       category_id=data.get('category_id'),
                       status='active', description=data.get('description'))
    db.session.add(tpl)
    db.session.flush()
    for f in data.get('fields') or []:
        if not f.get('field_code') or not f.get('field_name'):
            fail('参数字段缺少 field_code 或 field_name')
        db.session.add(SpecField(
            template_id=tpl.id, field_code=f['field_code'], field_name=f['field_name'],
            data_type=f.get('data_type', 'string'), unit=f.get('unit'),
            tolerance=f.get('tolerance'), required=as_bool(f.get('required')),
            is_key=as_bool(f.get('is_key')), check_method=f.get('check_method'),
            enum_options=json_dumps(f.get('enum_options')),
            sort_order=int(f.get('sort_order') or 0),
        ))
    audit_log('create_spec_template', 'spec_template', tpl.id, after=tpl.to_dict())
    db.session.commit()
    return jsonify(tpl.to_dict()), 201


@materials_flow_bp.route('/spec-templates/<int:template_id>', methods=['GET', 'PUT'])
@_handle
def spec_template_detail(template_id):
    tpl = db.session.get(SpecTemplate, template_id)
    if not tpl:
        fail('参数模板不存在', 'NOT_FOUND')
    if request.method == 'GET':
        d = tpl.to_dict()
        d['fields'] = [f.to_dict() for f in db.session.query(SpecField).filter_by(
            template_id=tpl.id).order_by(SpecField.sort_order, SpecField.id).all()]
        return d
    data = _json()
    before = snapshot(tpl)
    for key in ('name', 'status', 'description', 'category_id'):
        if key in data:
            setattr(tpl, key, data[key])
    audit_log('update_spec_template', 'spec_template', tpl.id, before=before, after=snapshot(tpl))
    db.session.commit()
    return tpl.to_dict()


@materials_flow_bp.route('/spec-templates/<int:template_id>/fields', methods=['POST', 'PUT'])
@_handle
def spec_template_fields(template_id):
    tpl = db.session.get(SpecTemplate, template_id)
    if not tpl:
        fail('参数模板不存在', 'NOT_FOUND')
    data = _json()
    rows = data.get('fields') if isinstance(data, dict) else data
    if not isinstance(rows, list) or not rows:
        fail('fields 必须为非空数组')
    created = []
    for f in rows:
        field_id = f.get('id')
        if field_id:
            field = db.session.get(SpecField, field_id)
            if not field or field.template_id != template_id:
                fail(f'参数字段 {field_id} 不存在', 'NOT_FOUND')
        else:
            if not f.get('field_code') or not f.get('field_name'):
                fail('参数字段缺少 field_code 或 field_name')
            field = SpecField(template_id=template_id, field_code=f['field_code'])
            db.session.add(field)
        for key in ('field_name', 'data_type', 'unit', 'tolerance', 'required',
                    'is_key', 'check_method', 'enum_options', 'sort_order', 'status'):
            if key in f:
                value = json_dumps(f[key]) if key == 'enum_options' and isinstance(f[key], (list, dict)) else f[key]
                setattr(field, key, value)
        created.append(field)
    db.session.flush()
    audit_log('update_spec_fields', 'spec_template', template_id,
              details={'field_ids': [f.id for f in created]})
    db.session.commit()
    return {'items': [f.to_dict() for f in created]}


@materials_flow_bp.route('/materials/<int:material_id>/spec-values', methods=['GET', 'PUT'])
@_handle
def material_spec_values(material_id):
    m = _models()
    material = db.session.get(m['Material'], material_id)
    if not material:
        fail('物料不存在', 'NOT_FOUND')
    if request.method == 'GET':
        q = db.session.query(SpecValue).filter(SpecValue.material_id == material_id)
        if request.args.get('version_id'):
            q = q.filter(SpecValue.version_id == request.args['version_id'])
        return _paginate(q)
    data = _json()
    rows = data.get('values') if isinstance(data, dict) else data
    if not isinstance(rows, list):
        fail('values 必须为数组')
    version_id = int((data.get('version_id') if isinstance(data, dict) else None) or 0)
    before = [v.to_dict() for v in db.session.query(SpecValue).filter_by(
        material_id=material_id, version_id=version_id).all()]
    for row in rows:
        field_id = row.get('field_id')
        field = db.session.get(SpecField, field_id)
        if not field:
            fail(f'参数字段 {field_id} 不存在', 'NOT_FOUND')
        val = db.session.query(SpecValue).filter_by(
            material_id=material_id, field_id=field_id, version_id=version_id).first()
        if not val:
            val = SpecValue(material_id=material_id, field_id=field_id, version_id=version_id)
            db.session.add(val)
        for key in ('value_text', 'value_num', 'value_min', 'value_max', 'unit', 'effective_from'):
            if key in row:
                setattr(val, key, parse_dt(row[key]) if key == 'effective_from' else row[key])
        # 关键参数必填与公差校验（R-MAT-01 / R-QC-06）
        if field.is_key and val.value_text is None and val.value_num is None:
            fail(f'关键参数 {field.field_name} 必填', 'VALIDATION_ERROR',
                 {'field_code': field.field_code})
    audit_log('update_spec_values', 'material', material_id, before=before,
              after=[v.to_dict() for v in db.session.query(SpecValue).filter_by(
                  material_id=material_id, version_id=version_id).all()])
    db.session.commit()
    return {'items': [v.to_dict() for v in db.session.query(SpecValue).filter_by(
        material_id=material_id, version_id=version_id).all()]}


# ===========================================================================
# 模块二：物料主数据生命周期
# ===========================================================================
@materials_flow_bp.route('/materials/<int:material_id>/<action>', methods=['POST'])
@_handle
def material_lifecycle(material_id, action):
    if action not in ('submit', 'approve', 'reject', 'disable'):
        fail(f'不支持的物料动作: {action}', 'NOT_FOUND')
    m = _models()
    material = db.session.get(m['Material'], material_id)
    if not material:
        fail('物料不存在', 'NOT_FOUND')
    before = snapshot(material)
    current = material.status or 'active'
    transitions = {
        'submit': ('draft', 'pending'),
        'approve': ('pending', 'active'),
        'reject': ('pending', 'draft'),
        'disable': ('active', 'inactive'),
    }
    src, dst = transitions[action]
    if current != src:
        fail(f'物料状态为 {current}，不允许执行 {action}（需要 {src}）', 'DOC_STATE_INVALID',
             {'current': current, 'expected': src})
    if action == 'disable':
        inv = db.session.query(func.coalesce(func.sum(m['Inventory'].quantity), 0)).filter(
            m['Inventory'].material_id == material_id).scalar()
        active_res = db.session.query(m['StockReservation']).filter_by(
            material_id=material_id, status='active').first()
        if _num(inv) > 0 or active_res:
            fail('物料仍有库存或有效预留，禁止停用', 'MATERIAL_IN_USE',
                 {'on_hand': _num(inv), 'has_reservation': bool(active_res)})
    if action == 'approve':
        # R-MAT-01：生效前校验分类、单位、追溯策略、默认仓库
        cat = db.session.get(m['MaterialCategory'], material.category_id) if material.category_id else None
        if not cat:
            fail('物料分类未配置', 'MASTER_DATA_CONFLICT')
        if not material.default_warehouse_id:
            fail('物料生效前必须配置默认仓库', 'MASTER_DATA_CONFLICT')
        assert_not_self_approve(material.created_by)
        assert_sod('SOD-MAT-01', current_user_id(), 'create_material',
                   '物料编码创建人不可同时审批该物料生效', resource_id=material_id)
    material.status = dst
    audit_log(f'{action}_material', 'material', material_id, before=before, after=snapshot(material))
    db.session.commit()
    return {'id': material_id, 'status': material.status, 'message': '操作成功'}


# ===========================================================================
# 模块三：版本与替代关系
# ===========================================================================
@materials_flow_bp.route('/materials/<int:material_id>/versions', methods=['GET', 'POST'])
@_handle
def material_versions(material_id):
    m = _models()
    material = db.session.get(m['Material'], material_id)
    if not material:
        fail('物料不存在', 'NOT_FOUND')
    if request.method == 'GET':
        q = db.session.query(MaterialVersion).filter(MaterialVersion.material_id == material_id)
        return _paginate(q.order_by(MaterialVersion.effective_from.desc()))
    data = _json()
    if not data.get('version_no'):
        fail('version_no 必填')
    if db.session.query(MaterialVersion).filter_by(
            material_id=material_id, version_no=data['version_no']).first():
        fail('同一物料版本代号已存在', 'MASTER_DATA_CONFLICT')
    effective_from = parse_dt(data.get('effective_from'), 'effective_from', required=True)
    ver = MaterialVersion(
        material_id=material_id, version_no=data['version_no'],
        ecn_no=data.get('ecn_no') or next_doc_no(MaterialVersion, MaterialVersion.ecn_no, 'ECN'),
        change_reason=data.get('change_reason'),
        spec_snapshot=json_dumps(data.get('spec_snapshot')),
        effective_from=effective_from, effective_to=parse_dt(data.get('effective_to')),
        status='draft', created_by=data.get('created_by') or current_user_id(),
    )
    db.session.add(ver)
    db.session.flush()
    audit_log('create_material_version', 'material_version', ver.id, after=ver.to_dict())
    db.session.commit()
    return jsonify(ver.to_dict()), 201


@materials_flow_bp.route('/versions/<int:version_id>/approve', methods=['POST'])
@_handle
def approve_material_version(version_id):
    m = _models()
    ver = db.session.get(MaterialVersion, version_id)
    if not ver:
        fail('物料版本不存在', 'NOT_FOUND')
    if ver.status != 'draft':
        fail('仅草稿版本可审批生效', 'DOC_STATE_INVALID', {'status': ver.status})
    assert_not_self_approve(ver.created_by)
    # R-VER-01：同物料同一时点仅一个 active 版本
    others = db.session.query(MaterialVersion).filter(
        MaterialVersion.material_id == ver.material_id,
        MaterialVersion.status == 'active',
    ).all()
    before = snapshot(ver)
    for old in others:
        old.status = 'superseded'
        old.effective_to = ver.effective_from
    ver.status = 'active'
    ver.approved_by = current_user_id()
    ver.approved_at = naive_now()
    material = db.session.get(m['Material'], ver.material_id)
    if material:
        material.revision = ver.version_no
        material.effective_from = ver.effective_from
    audit_log('approve_material_version', 'material_version', ver.id,
              before=before, after=snapshot(ver))
    db.session.commit()
    return {'id': ver.id, 'status': ver.status, 'version_no': ver.version_no}


@materials_flow_bp.route('/substitutes', methods=['GET', 'POST', 'PUT'])
@_handle
def substitutes():
    if request.method == 'GET':
        q = db.session.query(MaterialSubstitute)
        if request.args.get('source_material_id'):
            q = q.filter(MaterialSubstitute.source_material_id == request.args['source_material_id'])
        return _paginate(q)
    data = _json()
    if request.method == 'PUT':
        sub = db.session.get(MaterialSubstitute, data.get('id'))
        if not sub:
            fail('替代关系不存在', 'NOT_FOUND')
        before = snapshot(sub)
        for key in ('substitute_type', 'replace_ratio', 'priority', 'condition_desc',
                    'effective_from', 'effective_to', 'status'):
            if key in data:
                setattr(sub, key, parse_dt(data[key]) if key.endswith('_from') or key.endswith('_to') else data[key])
        audit_log('update_substitute', 'material_substitute', sub.id, before=before, after=snapshot(sub))
        db.session.commit()
        return sub.to_dict()
    source = data.get('source_material_id')
    target = data.get('target_material_id')
    if not source or not target:
        fail('source_material_id 与 target_material_id 必填')
    if int(source) == int(target):
        fail('禁止自替代', 'MASTER_DATA_CONFLICT', {'rule': 'R-SUB-04'})
    effective_from = parse_dt(data.get('effective_from'), 'effective_from', required=True)
    exists = db.session.query(MaterialSubstitute).filter_by(
        source_material_id=source, target_material_id=target,
        source_version_id=data.get('source_version_id'),
        effective_from=effective_from,
    ).first()
    if exists:
        fail('替代关系已存在', 'MASTER_DATA_CONFLICT')
    sub = MaterialSubstitute(
        source_material_id=source, target_material_id=target,
        source_version_id=data.get('source_version_id'),
        target_version_id=data.get('target_version_id'),
        substitute_type=data.get('substitute_type', 'full'),
        replace_ratio=data.get('replace_ratio', 1),
        priority=int(data.get('priority') or 1),
        condition_desc=data.get('condition_desc'),
        effective_from=effective_from,
        effective_to=parse_dt(data.get('effective_to')),
        status='draft', created_by=current_user_id(),
    )
    db.session.add(sub)
    db.session.flush()
    audit_log('create_substitute', 'material_substitute', sub.id, after=sub.to_dict())
    db.session.commit()
    return jsonify(sub.to_dict()), 201


@materials_flow_bp.route('/materials/<int:material_id>/substitutes', methods=['GET'])
@_handle
def material_substitutes(material_id):
    q = db.session.query(MaterialSubstitute).filter(
        MaterialSubstitute.source_material_id == material_id,
        MaterialSubstitute.status == 'active',
    )
    now = naive_now()
    q = q.filter((MaterialSubstitute.effective_from <= now) |
                 (MaterialSubstitute.effective_from.is_(None)))
    q = q.filter((MaterialSubstitute.effective_to.is_(None)) |
                 (MaterialSubstitute.effective_to >= now))
    rows = q.order_by(MaterialSubstitute.priority, MaterialSubstitute.id).all()
    items = []
    for row in rows:
        d = row.to_dict()
        d['available_qty'] = available_qty(row.target_material_id)
        if request.args.get('available') == '1' and d['available_qty'] <= 0:
            continue
        items.append(d)
    return {'items': items, 'total': len(items)}


# ===========================================================================
# 模块四：BOM 展开与齐套核算
# ===========================================================================
@materials_flow_bp.route('/boms/<int:bom_id>/explode', methods=['GET'])
@_handle
def bom_explode(bom_id):
    m = _models()
    bom = db.session.get(m['MaterialBom'], bom_id)
    if not bom:
        fail('BOM 不存在', 'NOT_FOUND')
    quantity = _qty(request.args.get('quantity', 1))
    if quantity <= 0:
        fail('quantity 必须大于 0')
    base = _num(bom.base_qty or 1)
    result = {}
    visited = set()

    def walk(bom_obj, parent_qty, path):
        if bom_obj.id in visited:
            fail('BOM 存在循环引用', 'MASTER_DATA_CONFLICT', {'bom_id': bom_obj.id})
        visited.add(bom_obj.id)
        for item in bom_obj.items:
            need = parent_qty / base * _num(item.quantity) * (1 + _num(item.loss_rate) / 100)
            key = item.material_id
            entry = result.setdefault(key, {
                'material_id': key, 'material_code': item.material.code if item.material else '',
                'material_name': item.material.name if item.material else '',
                'required_qty': 0.0, 'paths': [], 'is_key': bool(item.is_key),
            })
            entry['required_qty'] = _qty(entry['required_qty'] + need)
            entry['paths'].append(f'{path}/{item.position_no or key}')
            # 若子件自身作为制造 BOM 成品，递归展开多层
            child = db.session.query(m['MaterialBom']).filter_by(
                product_material_id=key, status='active').first()
            if child and child.id != bom_obj.id:
                walk(child, need, entry['paths'][-1])
        visited.discard(bom_obj.id)

    walk(bom, quantity, bom.bom_no)
    items = []
    for entry in result.values():
        entry['available_qty'] = available_qty(entry['material_id'])
        entry['shortage_qty'] = max(0.0, _qty(entry['required_qty'] - entry['available_qty']))
        items.append(entry)
    return {'bom_id': bom.id, 'bom_no': bom.bom_no, 'quantity': quantity, 'items': items}


@materials_flow_bp.route('/boms/kitting', methods=['GET'])
@_handle
def bom_kitting():
    m = _models()
    material_id = request.args.get('material_id', type=int)
    quantity = _qty(request.args.get('quantity', 1))
    if not material_id:
        fail('material_id 必填')
    bom = db.session.query(m['MaterialBom']).filter_by(
        product_material_id=material_id, status='active').first()
    if not bom:
        fail('该物料暂无生效 BOM', 'NOT_FOUND')
    data = bom_explode(bom.id)
    items = data['items']
    key_items = [i for i in items if i['is_key']] or items
    satisfied = sum(1 for i in key_items if i['shortage_qty'] <= 0)
    rate = round(satisfied / len(key_items) * 100, 2) if key_items else 100.0
    return {
        'bom_id': bom.id, 'bom_no': bom.bom_no, 'material_id': material_id,
        'quantity': quantity, 'kitting_rate': rate,
        'satisfied_lines': satisfied, 'total_key_lines': len(key_items),
        'shortage_items': [i for i in items if i['shortage_qty'] > 0],
        'items': items,
    }


# ===========================================================================
# 模块五：供应商资质、阶梯价、订单变更与绩效
# ===========================================================================
@materials_flow_bp.route('/suppliers/<int:supplier_id>/qualifications', methods=['GET', 'POST'])
@_handle
def supplier_qualifications(supplier_id):
    m = _models()
    supplier = db.session.get(m['Supplier'], supplier_id)
    if not supplier:
        fail('供应商不存在', 'NOT_FOUND')
    if request.method == 'GET':
        q = db.session.query(SupplierQualification).filter_by(supplier_id=supplier_id)
        return _paginate(q.order_by(SupplierQualification.expiry_at.asc()))
    data = _json()
    if not data.get('cert_type'):
        fail('cert_type 必填')
    cert = SupplierQualification(
        supplier_id=supplier_id, cert_type=data['cert_type'],
        cert_no=data.get('cert_no'), issuer=data.get('issuer'),
        issued_at=parse_dt(data.get('issued_at')),
        expiry_at=parse_dt(data.get('expiry_at')),
        attachment_url=data.get('attachment_url'), status='valid',
    )
    db.session.add(cert)
    db.session.flush()
    supplier.qualification_status = 'valid'
    audit_log('create_supplier_qualification', 'supplier', supplier_id, after=cert.to_dict())
    db.session.commit()
    return jsonify(cert.to_dict()), 201


@materials_flow_bp.route('/supplier-materials/<int:sm_id>/price-tiers', methods=['GET', 'POST'])
@_handle
def supplier_price_tiers(sm_id):
    m = _models()
    sm = db.session.get(m['SupplierMaterial'], sm_id)
    if not sm:
        fail('供货清单不存在', 'NOT_FOUND')
    if request.method == 'GET':
        return _paginate(db.session.query(SupplierPriceTier).filter_by(supplier_material_id=sm_id))
    data = _json()
    if data.get('unit_price') is None:
        fail('unit_price 必填')
    tier = SupplierPriceTier(
        supplier_material_id=sm_id,
        min_qty=_qty(data.get('min_qty', 0)),
        max_qty=_qty(data['max_qty']) if data.get('max_qty') is not None else None,
        unit_price=_price(data['unit_price']),
        effective_from=parse_dt(data.get('effective_from')) or naive_now(),
        effective_to=parse_dt(data.get('effective_to')),
        status='active',
    )
    if tier.max_qty is not None and tier.max_qty <= tier.min_qty:
        fail('阶梯价区间必须满足 max_qty > min_qty')
    db.session.add(tier)
    db.session.flush()
    audit_log('create_supplier_price_tier', 'supplier_material', sm_id, after=tier.to_dict())
    db.session.commit()
    return jsonify(tier.to_dict()), 201


@materials_flow_bp.route('/suppliers/performance', methods=['GET'])
@_handle
def supplier_performance():
    m = _models()
    rows = db.session.query(m['Supplier']).all()
    items = []
    for s in rows:
        items.append({
            'supplier_id': s.id, 'supplier_code': s.code, 'supplier_name': s.name,
            'status': s.status, 'rating': s.rating,
            'on_time_rate': float(s.on_time_rate or 0),
            'quality_pass_rate': float(s.quality_pass_rate or 0),
            'qualification_status': s.qualification_status,
        })
    return {'items': items, 'total': len(items)}


@materials_flow_bp.route('/purchase-orders/<int:order_id>/changes', methods=['GET', 'POST'])
@_handle
def purchase_order_changes(order_id):
    m = _models()
    order = db.session.get(m['PurchaseOrder'], order_id)
    if not order:
        fail('采购订单不存在', 'NOT_FOUND')
    if request.method == 'GET':
        return _paginate(db.session.query(PurchaseOrderChange).filter_by(order_id=order_id))
    if order.status not in ('approved', 'partial'):
        fail('仅已批准订单可提交变更单', 'DOC_STATE_INVALID', {'status': order.status})
    data = _json()
    if not data.get('after_json'):
        fail('after_json 必填')
    change = PurchaseOrderChange(
        order_id=order_id,
        change_no=next_doc_no(PurchaseOrderChange, PurchaseOrderChange.change_no, 'POC'),
        change_type=data.get('change_type', 'quantity'),
        before_json=json_dumps(data.get('before_json')),
        after_json=json_dumps(data['after_json']),
        reason=data.get('reason'), status='pending', created_by=current_user_id(),
    )
    db.session.add(change)
    db.session.flush()
    audit_log('create_purchase_order_change', 'purchase_order', order_id, after=change.to_dict())
    db.session.commit()
    return jsonify(change.to_dict()), 201


# ===========================================================================
# 模块七：统一库存单据（入库/领用/出库/退料/调拨/调整）
# ===========================================================================
DOC_PREFIX = {
    'inbound': 'IN', 'issue': 'MR', 'outbound': 'OUT',
    'return': 'RET', 'transfer': 'TRF', 'adjustment': 'CHK', 'scrap': 'SCR',
}
TERMINAL_DOC_STATUS = {'completed', 'cancelled', 'void', 'rejected'}


def _serialize_document(doc):
    d = doc.to_dict()
    d['items'] = [i.to_dict() for i in db.session.query(StockDocumentItem).filter_by(
        document_id=doc.id).order_by(StockDocumentItem.line_no).all()]
    return d


def _document_lines(doc, phase=None, qty_map=None):
    """将单据明细转换为 post_stock 行（按剩余待执行量，支持分批执行）。"""
    lines = []
    qty_map = qty_map or {}
    for item in doc.items:
        remain = _qty(max(0.0, _num(item.quantity) - _num(item.done_quantity)))
        if item.id in qty_map:
            quantity = _qty(qty_map[item.id])
            if quantity <= 0:
                fail(f'第 {item.line_no} 行本次执行量必须大于 0', 'VALIDATION_ERROR')
            if quantity > remain + 1e-6:
                fail(f'第 {item.line_no} 行本次执行量超过剩余待执行量 {remain:g}',
                     'DOC_QTY_EXCEEDED',
                     {'item_id': item.id, 'requested': quantity, 'remain': remain})
        else:
            quantity = remain
        if quantity <= 0:
            continue
        sn = json_loads(item.serial_numbers) or []
        base = {
            'material_id': item.material_id,
            'requested_material_id': item.requested_material_id,
            'quantity': quantity,
            'unit_cost': _num(item.unit_cost),
            'batch_no': item.batch_no or '',
            'serial_numbers': sn,
            'inspection_id': item.inspection_id,
            'qc_result': item.qc_result,
            'reason': item.reason or doc.remark,
        }
        if doc.doc_type == 'inbound':
            lines.append(dict(base, direction='in',
                              warehouse_id=doc.to_warehouse_id,
                              location_id=item.to_location_id,
                              qc_status=item.qc_result or 'released'))
        elif doc.doc_type == 'transfer':
            if phase in (None, 'out'):
                lines.append(dict(base, direction='out',
                                  warehouse_id=doc.from_warehouse_id,
                                  location_id=item.from_location_id))
            if phase in (None, 'in'):
                lines.append(dict(base, direction='in',
                                  warehouse_id=doc.to_warehouse_id,
                                  location_id=item.to_location_id))
        elif doc.doc_type == 'return':
            good = (doc.biz_type or '') in ('production_return', 'issue_return', 'issue')
            direction = 'in' if good else 'out'
            lines.append(dict(base, direction=direction,
                              warehouse_id=(doc.to_warehouse_id if direction == 'in'
                                            else doc.from_warehouse_id),
                              location_id=(item.to_location_id if direction == 'in'
                                           else item.from_location_id),
                              qc_status='released' if good else 'nonconforming'))
        elif doc.doc_type == 'adjustment':
            direction = 'in' if (item.reason or '').startswith('surplus') else 'out'
            lines.append(dict(base, direction=direction,
                              warehouse_id=doc.to_warehouse_id or doc.from_warehouse_id,
                              location_id=item.to_location_id or item.from_location_id))
        else:
            # R-MR-03：出库/领用未指定批次时按 FEFO 自动拣配（临期先出）
            if not base['batch_no'] and doc.from_warehouse_id:
                try:
                    plan = pick_fefo(item.material_id, doc.from_warehouse_id, quantity,
                                     location_id=item.from_location_id)
                except MaterialError:
                    plan = [(None, quantity, None)]
                for inv, take, _ in plan:
                    lines.append(dict(base, direction='out',
                                      warehouse_id=doc.from_warehouse_id,
                                      location_id=inv.location_id if inv else item.from_location_id,
                                      batch_no=inv.batch_no if inv else '',
                                      quantity=take))
            else:
                lines.append(dict(base, direction='out',
                                  warehouse_id=doc.from_warehouse_id,
                                  location_id=item.from_location_id))
    return lines


def _validate_document_payload(data):
    doc_type = data.get('doc_type')
    if doc_type not in DOC_PREFIX:
        fail(f'不支持的单据类型: {doc_type}', 'VALIDATION_ERROR')
    rows = data.get('items') or []
    if not isinstance(rows, list) or not rows:
        fail('单据明细至少一行', 'VALIDATION_ERROR')
    cleaned = []
    for idx, row in enumerate(rows, start=1):
        if not row.get('material_id'):
            fail(f'第 {idx} 行缺少 material_id')
        quantity = _qty(row.get('quantity'))
        if quantity <= 0:
            fail(f'第 {idx} 行数量必须大于 0')
        sn = row.get('serial_numbers') or []
        if isinstance(sn, str):
            sn = json_loads(sn) or []
        cleaned.append({
            'line_no': int(row.get('line_no') or idx),
            'material_id': row['material_id'],
            'requested_material_id': row.get('requested_material_id'),
            'from_location_id': row.get('from_location_id'),
            'to_location_id': row.get('to_location_id'),
            'batch_no': row.get('batch_no') or '',
            'serial_numbers': json_dumps(sn) if sn else None,
            'quantity': quantity,
            'done_quantity': _qty(row.get('done_quantity') or 0),
            'unit_cost': _price(row.get('unit_cost') or 0),
            'inspection_id': row.get('inspection_id'),
            'qc_result': row.get('qc_result'),
            'reason': row.get('reason'),
            'remark': row.get('remark'),
        })
    return doc_type, cleaned


@materials_flow_bp.route('/stock-documents', methods=['GET', 'POST'])
@_handle
def stock_documents():
    if request.method == 'GET':
        q = db.session.query(StockDocument)
        for field in ('doc_type', 'biz_type', 'status', 'source_no', 'work_order_no'):
            if request.args.get(field):
                q = q.filter(getattr(StockDocument, field) == request.args[field])
        if request.args.get('keyword'):
            kw = f"%{request.args['keyword']}%"
            q = q.filter(or_(StockDocument.doc_no.like(kw), StockDocument.source_no.like(kw)))
        from services.warehouse_scope import apply_document_warehouse_scope
        q = apply_document_warehouse_scope(q, StockDocument)
        return _paginate(q.order_by(StockDocument.created_at.desc()), _serialize_document)

    data = _json()
    doc_type, items = _validate_document_payload(data)
    idempotency_key = request.headers.get('Idempotency-Key') or data.get('idempotency_key')
    if idempotency_key:
        old = db.session.query(StockDocument).filter_by(idempotency_key=idempotency_key).first()
        if old:
            return jsonify(_serialize_document(old)), 200

    doc = StockDocument(
        doc_no=next_doc_no(StockDocument, StockDocument.doc_no, DOC_PREFIX[doc_type]),
        doc_type=doc_type, biz_type=data.get('biz_type') or doc_type,
        status='draft', source_type=data.get('source_type'), source_no=data.get('source_no'),
        from_warehouse_id=data.get('from_warehouse_id'),
        to_warehouse_id=data.get('to_warehouse_id'),
        department=data.get('department'), project_id=data.get('project_id'),
        work_order_no=data.get('work_order_no'),
        handler_id=data.get('handler_id') or current_user_id(),
        idempotency_key=idempotency_key, remark=data.get('remark'),
        created_by=data.get('created_by') or current_user_id(),
    )
    db.session.add(doc)
    db.session.flush()
    for row in items:
        row['amount'] = _money(row['quantity'] * row['unit_cost'])
        db.session.add(StockDocumentItem(document_id=doc.id, **row))
    audit_log('create_stock_document', 'stock_document', doc.id, after=_serialize_document(doc),
              details={'doc_no': doc.doc_no, 'doc_type': doc_type})
    db.session.commit()
    return jsonify(_serialize_document(doc)), 201


@materials_flow_bp.route('/stock-documents/<int:doc_id>', methods=['GET', 'PUT', 'DELETE'])
@_handle
def stock_document_detail(doc_id):
    doc = db.session.get(StockDocument, doc_id)
    if not doc:
        fail('库存单据不存在', 'NOT_FOUND')
    if request.method == 'GET':
        return _serialize_document(doc)
    if doc.status != 'draft':
        fail('仅草稿状态单据可修改/删除', 'DOC_STATE_INVALID', {'status': doc.status})
    if request.method == 'DELETE':
        db.session.delete(doc)
        audit_log('delete_stock_document', 'stock_document', doc_id,
                  details={'doc_no': doc.doc_no})
        db.session.commit()
        return {'message': '草稿单据已删除'}
    data = _json()
    before = _serialize_document(doc)
    for key in ('biz_type', 'source_type', 'source_no', 'from_warehouse_id', 'to_warehouse_id',
                'department', 'project_id', 'work_order_no', 'remark'):
        if key in data:
            setattr(doc, key, data[key])
    if isinstance(data.get('items'), list):
        db.session.query(StockDocumentItem).filter_by(document_id=doc.id).delete()
        _, items = _validate_document_payload(dict(data, doc_type=doc.doc_type))
        for row in items:
            row['amount'] = _money(row['quantity'] * row['unit_cost'])
            db.session.add(StockDocumentItem(document_id=doc.id, **row))
    audit_log('update_stock_document', 'stock_document', doc.id, before=before,
              after=_serialize_document(doc))
    db.session.commit()
    return _serialize_document(doc)


@materials_flow_bp.route('/stock-documents/<int:doc_id>/<action>', methods=['POST'])
@_handle
def stock_document_action(doc_id, action):
    if action not in ('submit', 'approve', 'post', 'complete', 'reverse', 'cancel'):
        fail(f'不支持的单据动作: {action}', 'NOT_FOUND')
    doc = db.session.get(StockDocument, doc_id)
    if not doc:
        fail('库存单据不存在', 'NOT_FOUND')
    data = _json()
    before = _serialize_document(doc)
    now = naive_now()

    if action == 'submit':
        if doc.status != 'draft':
            fail('仅草稿单据可提交', 'DOC_STATE_INVALID', {'status': doc.status})
        doc.status = 'pending'
        amount = sum(_num(i.amount) for i in doc.items)
        # 审批链按单据子类型匹配（issue/transfer/adjustment），超领单独走升级链
        step_biz = 'over_issue' if (doc.doc_type == 'issue'
                                    and doc.biz_type == 'over_issue') else doc.doc_type
        start_approval('stock_document', doc.id, doc.doc_no, amount,
                       doc.created_by, step_biz)
        audit_log('submit_document', 'stock_document', doc.id, before=before,
                  after=_serialize_document(doc))
        db.session.commit()
        return _serialize_document(doc)

    if action == 'cancel':
        if doc.status in TERMINAL_DOC_STATUS:
            fail('终态单据不可取消', 'DOC_STATE_INVALID', {'status': doc.status})
        doc.status = 'cancelled'
        instances = db.session.query(ApprovalInstance).filter_by(
            doc_type='stock_document', doc_id=doc.id, status='running').all()
        for inst in instances:
            inst.status = 'cancelled'
            inst.finished_at = now
        audit_log('cancel_document', 'stock_document', doc.id, before=before,
                  after=_serialize_document(doc))
        db.session.commit()
        return _serialize_document(doc)

    if action == 'reverse':
        assert_sod('SOD-INV-01', current_user_id(), 'post_stock',
                   '库存过账人不可同时审批红字冲销', doc_no=doc.doc_no,
                   resource_id=doc.id)
        result = reverse_stock(doc.id, current_user_id(), data.get('reason', ''))
        return result

    # approve / post / complete
    if action == 'approve':
        if doc.status != 'pending':
            fail('仅待审批单据可审批', 'DOC_STATE_INVALID', {'status': doc.status})
        assert_not_self_approve(doc.created_by)
        inst = db.session.query(ApprovalInstance).filter_by(
            doc_type='stock_document', doc_id=doc.id, status='running').first()
        if inst:
            res = act_approval(inst.id, 'approve', data.get('comment'), current_user_id())
            if res['status'] == 'approved':
                doc.status = 'approved'
                doc.approved_by = current_user_id()
                doc.approved_at = now
        else:
            doc.status = 'approved'
            doc.approved_by = current_user_id()
            doc.approved_at = now
        audit_log('approve_document', 'stock_document', doc.id, before=before,
                  after=_serialize_document(doc))
        db.session.commit()
        return _serialize_document(doc)

    # post / complete
    if doc.status == 'draft' and action == 'complete':
        doc.status = 'approved'
        doc.approved_by = current_user_id()
        doc.approved_at = now
    if doc.status not in ('approved', 'partial', 'in_transit'):
        fail(f'单据状态 {doc.status} 不允许过账', 'DOC_STATE_INVALID', {'status': doc.status})
    if doc.status == 'in_transit' and doc.doc_type != 'transfer':
        fail('单据处于在途状态，无法过账', 'DOC_STATE_INVALID')

    phase = 'in' if doc.status == 'in_transit' else (
        data.get('phase') if doc.doc_type == 'transfer' else None)
    if phase not in (None, 'out', 'in'):
        fail('调拨执行阶段必须为 out 或 in', 'VALIDATION_ERROR')
    qty_map = None
    if data.get('items') and doc.doc_type != 'transfer':
        qty_map = {int(x['item_id']): _qty(x['quantity'])
                   for x in data['items'] if x.get('item_id')}
    lines = _document_lines(doc, phase=phase, qty_map=qty_map)
    if not lines:
        fail('没有可过账的明细', 'DOC_STATE_INVALID')
    # 幂等键按本次执行明细生成稳定指纹：相同请求重试命中，分批不同数量可正常执行
    fingerprint = ','.join(f"{l['material_id']}:{l['warehouse_id']}:{l['direction']}:{l['quantity']}"
                           for l in lines)
    idem_key = request.headers.get('Idempotency-Key') or \
        f'doc:{doc.id}:{phase or "all"}:{fingerprint}'
    try:
        result = post_stock(doc.doc_no, doc.doc_type, lines,
                            operator_id=current_user_id(),
                            idempotency_key=idem_key,
                            remark=doc.remark or data.get('remark', ''),
                            commit=False)
    except MaterialError as e:
        db.session.rollback()
        return jsonify(e.to_response()[0]), e.status

    if not result.get('idempotent'):
        for item in doc.items:
            executed = qty_map.get(item.id) if qty_map else None
            item.done_quantity = _qty(_num(item.done_quantity) +
                                      (executed if executed is not None else
                                       max(0.0, _num(item.quantity) - _num(item.done_quantity))))
    all_done = all(_num(i.done_quantity) >= _num(i.quantity) - 1e-6 for i in doc.items)
    if doc.doc_type == 'transfer':
        if phase == 'out' or not all_done:
            doc.status = 'in_transit'
        else:
            doc.status = 'completed'
            doc.completed_at = now
    elif all_done:
        doc.status = 'completed'
        doc.completed_at = now
    else:
        doc.status = 'partial'
    audit_log('post_stock', 'stock_document', doc.id, before=before,
              after=_serialize_document(doc),
              details={'transaction_ids': result.get('transaction_ids', []), 'phase': phase,
                       'idempotent': result.get('idempotent', False)})
    db.session.commit()
    return _serialize_document(doc)


# ===========================================================================
# 模块七：盘点闭环（冻结 / 复盘 / 差异审批与调整）
# ===========================================================================
@materials_flow_bp.route('/inventory-checks/<int:check_id>/<action>', methods=['POST'])
@_handle
def inventory_check_action(check_id, action):
    if action not in ('freeze', 'recheck', 'approve-variance'):
        fail(f'不支持的盘点动作: {action}', 'NOT_FOUND')
    m = _models()
    check = db.session.get(m['InventoryCheck'], check_id)
    if not check:
        fail('盘点单不存在', 'NOT_FOUND')
    data = _json()
    now = naive_now()
    before = snapshot(check)

    if action == 'freeze':
        check.frozen_at = now
        check.frozen_by = current_user_id()
        check.status = 'counting'
        check.blind_count = as_bool(data.get('blind_count'))
        audit_log('freeze_inventory', 'inventory_check', check_id, before=before,
                  after=snapshot(check), details={'blind_count': check.blind_count})
        db.session.commit()
        return {'id': check_id, 'status': check.status, 'frozen_at': to_utc_iso(now)}

    if action == 'recheck':
        check.recheck_count = (check.recheck_count or 0) + 1
        check.status = 'reviewing'
        audit_log('recheck_inventory', 'inventory_check', check_id, before=before,
                  after=snapshot(check))
        db.session.commit()
        return {'id': check_id, 'status': check.status, 'recheck_count': check.recheck_count}

    # approve-variance：差异审批并生成调整单过账
    assert_not_self_approve(check.checked_by)
    assert_sod('SOD-CHK-01', current_user_id(), ['freeze_inventory', 'recheck_inventory'],
               '发起/复盘盘点者不可审批本单差异调整', doc_no=check.check_no,
               resource_id=check_id)
    from services.stock_service import post_stock
    details = db.session.query(m['InventoryCheckDetail']).filter_by(check_id=check_id).all()
    groups = {}
    for d in details:
        groups.setdefault((d.material_id, d.warehouse_id, d.location_id), []).append(d)
    lines = []
    for key, group in groups.items():
        material_id, warehouse_id, location_id = key
        actual_sum = _qty(sum(_num(d.actual_quantity) for d in group))
        inv_rows = db.session.query(m['Inventory']).filter_by(
            material_id=material_id, warehouse_id=warehouse_id,
            location_id=location_id).all()
        book_qty = _qty(sum(_num(r.quantity) for r in inv_rows))
        variance = _qty(actual_sum - book_qty)
        unit_cost = _price(group[0].unit_cost or (inv_rows[0].unit_cost if inv_rows else 0))
        for d in group:
            d.approved_by = current_user_id()
            d.approved_at = now
        group[0].variance_quantity = variance
        group[0].variance_amount = _money(variance * unit_cost)
        if abs(variance) < 1e-6:
            continue
        lines.append({
            'material_id': material_id, 'warehouse_id': warehouse_id,
            'location_id': location_id,
            'batch_no': inv_rows[0].batch_no if inv_rows else '',
            'direction': 'in' if variance > 0 else 'out',
            'quantity': abs(variance), 'unit_cost': unit_cost,
            'reason': data.get('reason') or '盘点差异调整',
        })
    if lines:
        adj_no = next_doc_no(StockDocument, StockDocument.doc_no, 'CHK')
        try:
            post_stock(adj_no, 'adjustment', lines,
                       operator_id=current_user_id(),
                       idempotency_key=f'check:{check_id}:variance',
                       remark=f'盘点差异调整 {check.check_no}', commit=False)
        except MaterialError as e:
            db.session.rollback()
            return jsonify(e.to_response()[0]), e.status
        for d in details:
            d.adjustment_doc_no = adj_no
    check.status = 'completed'
    check.completed_at = now
    check.variance_quantity = _qty(sum(_num(d.variance_quantity) for d in details))
    check.variance_amount = _money(sum(_num(d.variance_amount) for d in details))
    audit_log('approve_check_variance', 'inventory_check', check_id, before=before,
              after=snapshot(check), details={'adjustment_lines': len(lines)})
    db.session.commit()
    return {'id': check_id, 'status': check.status,
            'variance_quantity': check.variance_quantity,
            'variance_amount': check.variance_amount}


@materials_flow_bp.route('/inventory/<int:inventory_id>/freeze', methods=['POST'])
@_handle
def inventory_freeze(inventory_id):
    m = _models()
    inv = db.session.get(m['Inventory'], inventory_id)
    if not inv:
        fail('库存记录不存在', 'NOT_FOUND')
    data = _json()
    frozen = as_bool(data.get('frozen', True))
    quantity = _qty(data.get('quantity') or inv.quantity)
    if quantity > _num(inv.quantity):
        fail('冻结量不能超过现有量', 'VALIDATION_ERROR')
    before = snapshot(inv)
    inv.frozen_quantity = quantity if frozen else 0.0
    refresh_available(inv.material_id, inv.warehouse_id)
    audit_log('freeze_inventory', 'inventory', inventory_id, before=before, after=snapshot(inv))
    db.session.commit()
    return inv.to_dict()


# ===========================================================================
# 模块七：报废单闭环
# ===========================================================================
@materials_flow_bp.route('/scrap-orders', methods=['GET', 'POST'])
@_handle
def scrap_orders():
    if request.method == 'GET':
        q = db.session.query(ScrapOrder)
        if request.args.get('status'):
            q = q.filter(ScrapOrder.status == request.args['status'])
        return _paginate(q.order_by(ScrapOrder.created_at.desc()))
    data = _json()
    if not data.get('reason_type'):
        fail('reason_type 必填')
    rows = data.get('items') or []
    if not rows:
        fail('报废明细至少一行')
    order = ScrapOrder(
        scrap_no=next_doc_no(ScrapOrder, ScrapOrder.scrap_no, 'SCR'),
        reason_type=data['reason_type'], source_type=data.get('source_type'),
        source_no=data.get('source_no'), status='draft',
        recovery_value=_money(data.get('recovery_value') or 0),
        disposal_method=data.get('disposal_method'),
        remark=data.get('remark'),
        created_by=data.get('created_by') or current_user_id(),
    )
    db.session.add(order)
    db.session.flush()
    for idx, row in enumerate(rows, start=1):
        if not row.get('material_id') or _qty(row.get('quantity')) <= 0:
            fail(f'第 {idx} 行报废明细缺少物料或数量非法')
        q = _qty(row['quantity'])
        cost = _price(row.get('unit_cost') or 0)
        db.session.add(ScrapItem(
            scrap_id=order.id, material_id=row['material_id'],
            warehouse_id=row['warehouse_id'], location_id=row['location_id'],
            batch_no=row.get('batch_no'),
            serial_numbers=json_dumps(row.get('serial_numbers') or []),
            quantity=q, unit_cost=cost, total_cost=_money(q * cost),
            reason=row.get('reason'),
        ))
    audit_log('create_scrap_order', 'scrap_order', order.id, after=order.to_dict())
    db.session.commit()
    return jsonify(order.to_dict()), 201


@materials_flow_bp.route('/scrap-orders/<int:scrap_id>', methods=['GET', 'PUT'])
@_handle
def scrap_order_detail(scrap_id):
    order = db.session.get(ScrapOrder, scrap_id)
    if not order:
        fail('报废单不存在', 'NOT_FOUND')
    if request.method == 'GET':
        d = order.to_dict()
        d['items'] = [i.to_dict() for i in db.session.query(ScrapItem).filter_by(scrap_id=scrap_id).all()]
        return d
    if order.status != 'draft':
        fail('仅草稿报废单可修改', 'DOC_STATE_INVALID', {'status': order.status})
    data = _json()
    for key in ('reason_type', 'recovery_value', 'disposal_method', 'remark'):
        if key in data:
            setattr(order, key, data[key])
    audit_log('update_scrap_order', 'scrap_order', scrap_id, after=order.to_dict())
    db.session.commit()
    return order.to_dict()


@materials_flow_bp.route('/scrap-orders/<int:scrap_id>/<action>', methods=['POST'])
@_handle
def scrap_order_action(scrap_id, action):
    if action not in ('submit', 'assess', 'approve', 'dispose'):
        fail(f'不支持的报废动作: {action}', 'NOT_FOUND')
    order = db.session.get(ScrapOrder, scrap_id)
    if not order:
        fail('报废单不存在', 'NOT_FOUND')
    data = _json()
    before = snapshot(order)
    now = naive_now()
    status_map = {
        'submit': ('draft', 'pending_tech'),
        'assess': ('pending_tech', 'pending_approval'),
        'approve': ('pending_approval', 'approved'),
        'dispose': ('approved', 'scrapped'),
    }
    src, dst = status_map[action]
    if order.status != src:
        fail(f'报废单状态为 {order.status}，不允许 {action}（需要 {src}）', 'DOC_STATE_INVALID')
    if action == 'assess':
        if not data.get('technical_assessment'):
            fail('技术鉴定意见必填')
        order.technical_assessment = data['technical_assessment']
        order.assessor_id = current_user_id()
        order.assessed_at = now
        if data.get('recovery_value') is not None:
            order.recovery_value = _money(data['recovery_value'])
    elif action == 'approve':
        if not order.assessed_at:
            fail('报废单未经技术鉴定，不可审批', 'DOC_STATE_INVALID')
        assert_not_self_approve(order.created_by)
        assert_sod('SOD-SCR-01', current_user_id(), 'create_scrap_order',
                   '报废发起人不可执行报废终审', doc_no=order.scrap_no,
                   resource_id=scrap_id)
        amount = sum(_num(i.total_cost) for i in db.session.query(ScrapItem).filter_by(scrap_id=scrap_id).all())
        inst = start_approval('scrap_order', order.id, order.scrap_no, amount, order.created_by)
        res = act_approval(inst.id, 'approve', data.get('comment'), current_user_id())
        if res['status'] == 'approved':
            order.approved_by = current_user_id()
            order.approved_at = now
        else:
            order.status = 'pending_approval'
    elif action == 'dispose':
        running = db.session.query(ApprovalInstance).filter_by(
            doc_type='scrap_order', doc_id=scrap_id, status='running').count()
        if running:
            fail('报废审批链未完成，不可执行处置', 'DOC_STATE_INVALID')
        assert_sod('SOD-SCR-02', current_user_id(), 'approve_scrap_order',
                   '报废终审人不可同时执行实物处置', doc_no=order.scrap_no,
                   resource_id=scrap_id)
        rows = db.session.query(ScrapItem).filter_by(scrap_id=scrap_id).all()
        lines = [{
            'material_id': r.material_id, 'warehouse_id': r.warehouse_id,
            'location_id': r.location_id, 'batch_no': r.batch_no or '',
            'serial_numbers': json_loads(r.serial_numbers) or [],
            'direction': 'out', 'quantity': _num(r.quantity),
            'unit_cost': _num(r.unit_cost),
            'sn_to_status': 'scrapped', 'reason': r.reason or '报废处置',
        } for r in rows]
        try:
            post_stock(order.scrap_no, 'scrap', lines,
                       operator_id=current_user_id(),
                       idempotency_key=f'scrap:{order.id}',
                       remark=order.remark or '报废核销', commit=False)
        except MaterialError as e:
            db.session.rollback()
            return jsonify(e.to_response()[0]), e.status
        order.disposed_by = current_user_id()
        order.disposed_at = now
        order.financial_posted = True
    order.status = dst
    audit_log(f'{action}_scrap_order', 'scrap_order', scrap_id, before=before, after=snapshot(order))
    db.session.commit()
    return order.to_dict()


# ===========================================================================
# 模块八：批次/SN 全链路追溯与召回影响
# ===========================================================================
@materials_flow_bp.route('/batches/<batch_no>/trace', methods=['GET'])
@_handle
def batch_trace(batch_no):
    m = _models()
    batches = db.session.query(m['MaterialBatch']).filter_by(batch_no=batch_no).all()
    if not batches:
        fail('批次不存在', 'NOT_FOUND')
    events = []
    for b in batches:
        sns = db.session.query(m['SerialNumber']).filter_by(batch_no=batch_no).all()
        for sn in sns:
            evs = db.session.query(SnEvent).filter_by(serial_number=sn.serial_number).all()
            events.extend(e.to_dict() for e in evs)
    txs = db.session.query(m['InventoryTransaction']).filter_by(reference_no=batch_no).all()
    return {
        'batch_no': batch_no,
        'batches': [b.to_dict() for b in batches],
        'total_qty': _qty(sum(_num(b.quantity) for b in batches)),
        'transactions': [t.to_dict() for t in txs],
        'sn_events': events,
        'serial_numbers': [sn.to_dict() for sn in db.session.query(m['SerialNumber']).filter_by(
            batch_no=batch_no).all()],
    }


@materials_flow_bp.route('/recall-impact', methods=['GET'])
@_handle
def recall_impact():
    batch_no = request.args.get('batch_no')
    if not batch_no:
        fail('batch_no 必填')
    m = _models()
    sns = db.session.query(m['SerialNumber']).filter_by(batch_no=batch_no).all()
    bindings = []
    for sn in sns:
        bindings.extend(db.session.query(SnBinding).filter_by(
            serial_number=sn.serial_number, status='active').all())
    batches = db.session.query(m['MaterialBatch']).filter_by(batch_no=batch_no).all()
    customers = sorted({b.related_no for b in bindings
                        if b.binding_type == 'customer' and b.related_no})
    work_orders = sorted({sn.work_order_no for sn in sns if sn.work_order_no})
    projects = sorted({str(sn.project_id) for sn in sns if sn.project_id})
    return {
        'batch_no': batch_no,
        'affected_qty': _qty(sum(_num(b.quantity) for b in batches)),
        'affected_serials': [s.serial_number for s in sns],
        'affected_customers': customers,
        'affected_work_orders': work_orders,
        'affected_projects': projects,
        'stock_distribution': [b.to_dict() for b in batches],
        'binding_count': len(bindings),
    }


@materials_flow_bp.route('/sn-bindings', methods=['GET', 'POST'])
@_handle
def sn_bindings():
    if request.method == 'GET':
        q = db.session.query(SnBinding)
        if request.args.get('serial_number'):
            sn = request.args['serial_number']
            q = q.filter(or_(SnBinding.serial_number == sn, SnBinding.parent_sn == sn))
        return _paginate(q.order_by(SnBinding.created_at.desc()))
    data = _json()
    if not data.get('serial_number'):
        fail('serial_number 必填')
    bind = SnBinding(
        serial_number=data['serial_number'], parent_sn=data.get('parent_sn'),
        binding_type=data.get('binding_type', 'assembly'),
        related_type=data.get('related_type'), related_no=data.get('related_no'),
        status='active',
    )
    db.session.add(bind)
    db.session.flush()
    audit_log('create_sn_binding', 'sn_binding', bind.id, after=bind.to_dict())
    db.session.commit()
    return jsonify(bind.to_dict()), 201


# ===========================================================================
# 模块十：预警规则、扫描与闭环
# ===========================================================================
@_handle
def alerts_list():
    q = db.session.query(InventoryAlert)
    for field in ('status', 'alert_type', 'severity', 'material_id', 'warehouse_id', 'rule_code'):
        if request.args.get(field):
            q = q.filter(getattr(InventoryAlert, field) == request.args[field])
    from services.warehouse_scope import apply_warehouse_scope
    q = apply_warehouse_scope(q, InventoryAlert)
    return _paginate(q.order_by(InventoryAlert.last_triggered_at.desc()))


@materials_flow_bp.route('/alerts/history', methods=['GET'])
@_handle
def alerts_history():
    q = db.session.query(InventoryAlert).filter(InventoryAlert.status != 'active')
    return _paginate(q.order_by(InventoryAlert.resolved_at.desc()))


@materials_flow_bp.route('/alerts/statistics', methods=['GET'])
@_handle
def alerts_statistics():
    rows = db.session.query(InventoryAlert.alert_type, InventoryAlert.status,
                            func.count(InventoryAlert.id)).group_by(
        InventoryAlert.alert_type, InventoryAlert.status).all()
    result = {t: {'active': 0, 'acknowledged': 0, 'resolved': 0, 'ignored': 0}
              for t in ALERT_DEFS}
    for alert_type, status, count in rows:
        if alert_type in result and status in result[alert_type]:
            result[alert_type][status] = count
    return {'by_type': result, 'total_active': sum(v['active'] for v in result.values())}


@materials_flow_bp.route('/alerts/scan', methods=['POST'])
@_handle
def alerts_scan():
    data = _json()
    result = scan_alerts(rule_types=data.get('rule_types'),
                         notify=as_bool(data.get('notify'), True))
    if as_bool(data.get('include_approval_timeouts'), True):
        result['approval_timeouts'] = scan_approval_timeouts()['reminded']
    return result


@materials_flow_bp.route('/alerts/<int:alert_id>/<action>', methods=['POST'])
@_handle
def alert_action(alert_id, action):
    if action not in ('acknowledge', 'resolve', 'ignore'):
        fail(f'不支持的预警动作: {action}', 'NOT_FOUND')
    alert = db.session.get(InventoryAlert, alert_id)
    if not alert:
        fail('预警记录不存在', 'NOT_FOUND')
    data = _json()
    before = snapshot(alert)
    now = naive_now()
    if action == 'acknowledge':
        note = data.get('resolve_note') or data.get('reason')
        if not note and not data.get('doc_no'):
            fail('确认预警需填写处理说明或关联处理单据', 'VALIDATION_ERROR')
        alert.status = 'acknowledged'
        alert.acknowledged_by = current_user_id()
        alert.acknowledged_at = now
        alert.resolve_note = note
        alert.doc_no = data.get('doc_no') or alert.doc_no
    elif action == 'resolve':
        alert.status = 'resolved'
        alert.resolved_by = current_user_id()
        alert.resolved_at = now
        alert.resolve_note = data.get('resolve_note') or data.get('reason')
        alert.doc_no = data.get('doc_no') or alert.doc_no
        if not alert.resolve_note and not alert.doc_no:
            fail('消警需填写处理说明或关联处理单据', 'VALIDATION_ERROR')
    else:
        alert.status = 'ignored'
        alert.resolve_note = data.get('reason')
    audit_log(f'{action}_alert', 'inventory_alert', alert_id,
              before=before, after=snapshot(alert))
    db.session.commit()
    return alert.to_dict()


@materials_flow_bp.route('/alert-rules', methods=['GET', 'POST', 'PUT'])
@_handle
def alert_rules():
    if request.method == 'GET':
        q = db.session.query(AlertRule)
        if request.args.get('rule_code'):
            q = q.filter(AlertRule.rule_code == request.args['rule_code'])
        return _paginate(q)
    data = _json()
    if request.method == 'PUT':
        rule = db.session.get(AlertRule, data.get('id'))
        if not rule:
            fail('预警规则不存在', 'NOT_FOUND')
        before = snapshot(rule)
        for key in ('rule_name', 'threshold_json', 'severity', 'enabled',
                    'notify_roles', 'cooldown_hours'):
            if key in data:
                value = json_dumps(data[key]) if key in ('threshold_json', 'notify_roles') else data[key]
                setattr(rule, key, value)
        audit_log('update_alert_rule', 'inventory_alert', rule.id, before=before, after=snapshot(rule))
        db.session.commit()
        return rule.to_dict()
    if not data.get('rule_code') or not data.get('rule_name'):
        fail('rule_code 与 rule_name 必填')
    rule = AlertRule(
        rule_code=data['rule_code'], rule_name=data['rule_name'],
        scope_type=data.get('scope_type', 'global'),
        scope_id=int(data.get('scope_id') or 0),
        threshold_json=json_dumps(data.get('threshold_json') or {}),
        severity=data.get('severity', 'warning'),
        enabled=as_bool(data.get('enabled'), True),
        notify_roles=json_dumps(data.get('notify_roles') or []),
        cooldown_hours=int(data.get('cooldown_hours') or 24),
    )
    db.session.add(rule)
    db.session.flush()
    audit_log('create_alert_rule', 'inventory_alert', rule.id, after=rule.to_dict())
    db.session.commit()
    return jsonify(rule.to_dict()), 201


# ===========================================================================
# 模块十一：通用审批
# ===========================================================================
def _approval_views(uid, view):
    q = db.session.query(ApprovalInstance)
    if view == 'pending':
        q = q.filter(ApprovalInstance.status == 'running').join(
            ApprovalStep, ApprovalStep.instance_id == ApprovalInstance.id).filter(
            ApprovalStep.status == 'waiting',
            or_(ApprovalStep.approver_id == uid, ApprovalStep.approver_id.is_(None)))
    elif view == 'initiated':
        q = q.filter(ApprovalInstance.initiator_id == uid)
    else:
        q = q.filter(ApprovalInstance.status.in_(('approved', 'rejected', 'cancelled')))
    rows = q.order_by(ApprovalInstance.started_at.desc()).limit(200).all()
    items = []
    for inst in rows:
        d = inst.to_dict()
        d['steps'] = [s.to_dict() for s in db.session.query(ApprovalStep).filter_by(
            instance_id=inst.id).order_by(ApprovalStep.step_no).all()]
        items.append(d)
    return {'items': items, 'total': len(items)}


@materials_flow_bp.route('/approvals/<view>', methods=['GET'])
@_handle
def approvals_list(view):
    if view not in ('pending', 'initiated', 'done'):
        fail('视图必须为 pending/initiated/done')
    return _approval_views(current_user_id(), view)


@materials_flow_bp.route('/approvals/<int:instance_id>/<action>', methods=['POST'])
@_handle
def approval_action(instance_id, action):
    if action not in ('approve', 'reject', 'transfer', 'withdraw'):
        fail(f'不支持的审批动作: {action}', 'NOT_FOUND')
    data = _json()
    result = act_approval(instance_id, action, data.get('comment'),
                          current_user_id(), data.get('delegate_from'),
                          data.get('target_user_id'))
    db.session.commit()
    return result


@materials_flow_bp.route('/approvals/timeout-check', methods=['POST'])
@_handle
def approval_timeout_check():
    """审批超时催办与升级（24h 提醒、72h 升级上级，供定时任务调用）。"""
    return scan_approval_timeouts()


@materials_flow_bp.route('/approval-flows', methods=['GET', 'POST', 'PUT'])
@_handle
def approval_flows():
    if request.method == 'GET':
        return _paginate(db.session.query(ApprovalFlow).order_by(ApprovalFlow.version.desc()))
    data = _json()
    if request.method == 'PUT':
        flow = db.session.get(ApprovalFlow, data.get('id'))
        if not flow:
            fail('审批流程不存在', 'NOT_FOUND')
        flow.conditions_json = json_dumps(data.get('conditions_json') or {})
        flow.enabled = as_bool(data.get('enabled'), True)
        flow.version = (flow.version or 1) + 1
        audit_log('update_approval_flow', 'approval_flow', flow.id, after=flow.to_dict())
        db.session.commit()
        return flow.to_dict()
    if not data.get('flow_code') or not data.get('doc_type'):
        fail('flow_code 与 doc_type 必填')
    existing = db.session.query(ApprovalFlow).filter_by(flow_code=data['flow_code']).count()
    flow = ApprovalFlow(
        flow_code=data['flow_code'], doc_type=data['doc_type'],
        name=data.get('name'), conditions_json=json_dumps(data.get('conditions_json') or {}),
        enabled=True, version=existing + 1,
    )
    db.session.add(flow)
    db.session.flush()
    audit_log('create_approval_flow', 'approval_flow', flow.id, after=flow.to_dict())
    db.session.commit()
    return jsonify(flow.to_dict()), 201


# ===========================================================================
# 模块十三：新增报表
# ===========================================================================
@materials_flow_bp.route('/reports/<report_type>', methods=['GET'])
@_handle
def extended_reports(report_type):
    from services.material_report import (
        parse_report_params, apply_date_filter, apply_dimension_filters, paginate_rows,
    )
    params = parse_report_params()
    m = _models()
    if report_type == 'kitting':
        return bom_kitting()
    if report_type == 'quality':
        from models.materials_quality import Inspection, Nonconformity
        ins = apply_date_filter(db.session.query(Inspection),
                                Inspection.created_at, params).all()
        ncs = apply_date_filter(db.session.query(Nonconformity), Nonconformity.created_at, params).all()
        passed = sum(1 for x in ins if x.result == 'pass')
        concession = sum(1 for x in ins if x.result == 'concession')
        return {
            'inspection_batches': len(ins), 'passed_batches': passed,
            'pass_rate': round(passed / len(ins) * 100, 2) if ins else 0,
            'concession_rate': round(concession / len(ins) * 100, 2) if ins else 0,
            'nonconformity_count': len(ncs),
            'defect_distribution': [
                {'defect_code': code, 'count': cnt}
                for code, cnt in db.session.query(Nonconformity.defect_code,
                                                  func.count(Nonconformity.id)).group_by(
                    Nonconformity.defect_code).all()
            ],
        }
    if report_type == 'supplier-performance':
        return supplier_performance()
    if report_type == 'trace':
        q = apply_date_filter(db.session.query(SnEvent), SnEvent.event_time, params)
        return _paginate(q.order_by(SnEvent.event_time.desc()))
    if report_type == 'check-variance':
        q = apply_date_filter(db.session.query(m['InventoryCheck']),
                              m['InventoryCheck'].created_at, params)
        q = apply_dimension_filters(q, {'warehouse_id': m['InventoryCheck'].warehouse_id}, params)
        checks = q.order_by(m['InventoryCheck'].created_at.desc()).all()
        items = [{
            'check_id': c.id, 'check_no': c.check_no, 'status': c.status,
            'total_items': c.total_items, 'checked_items': c.checked_items,
            'variance_quantity': c.variance_quantity, 'variance_amount': c.variance_amount,
            'created_at': c.created_at.isoformat(sep=' ') if c.created_at else None,
        } for c in checks]
        page_items, total = paginate_rows(items, params)
        return {'items': page_items, 'total': total, 'page': params['page'],
                'per_page': params['per_page']}
    if report_type == 'scrap':
        q = apply_date_filter(db.session.query(ScrapOrder), ScrapOrder.created_at, params)
        rows = q.order_by(ScrapOrder.created_at.desc()).all()
        items = []
        for o in rows:
            cost = sum(_num(i.total_cost) for i in db.session.query(ScrapItem).filter_by(scrap_id=o.id).all())
            items.append({'scrap_no': o.scrap_no, 'reason_type': o.reason_type,
                          'status': o.status, 'total_cost': _money(cost),
                          'recovery_value': float(o.recovery_value or 0),
                          'net_loss': _money(cost - _num(o.recovery_value)),
                          'created_at': o.created_at.isoformat(sep=' ') if o.created_at else None})
        page_items, total = paginate_rows(items, params)
        return {'items': page_items, 'total': total, 'page': params['page'],
                'per_page': params['per_page']}
    if report_type == 'alert-closure':
        q = apply_date_filter(db.session.query(InventoryAlert),
                              InventoryAlert.first_triggered_at, params)
        q = apply_dimension_filters(q, {'warehouse_id': InventoryAlert.warehouse_id,
                                        'material_id': InventoryAlert.material_id}, params)
        rows = q.with_entities(InventoryAlert.alert_type, InventoryAlert.status,
                               func.count(InventoryAlert.id)).group_by(
            InventoryAlert.alert_type, InventoryAlert.status).all()
        grouped = {}
        for t, s, c in rows:
            grouped.setdefault(t, {'active': 0, 'acknowledged': 0, 'resolved': 0, 'ignored': 0})[s] = c
        return {'items': [{'alert_type': k, **v} for k, v in grouped.items()],
                'total': len(grouped)}
    if report_type == 'stagnant-expiry':
        q = db.session.query(InventoryAlert).filter(
            InventoryAlert.alert_type.in_(('stagnant', 'expiry')))
        q = apply_date_filter(q, InventoryAlert.first_triggered_at, params)
        q = apply_dimension_filters(q, {'warehouse_id': InventoryAlert.warehouse_id,
                                        'material_id': InventoryAlert.material_id}, params)
        alerts = q.order_by(InventoryAlert.last_triggered_at.desc()).all()
        items = []
        for a in alerts:
            mat = db.session.get(m['Material'], a.material_id) if a.material_id else None
            val = _num(a.current_value)
            suggestion = ('尽快安排报废/降级处理' if a.alert_type == 'expiry' and val <= 0
                          else ('复检/临期优先出库' if a.alert_type == 'expiry'
                                else '评估调拨、促销或呆滞报废'))
            items.append({
                'alert_type': a.alert_type, 'material_id': a.material_id,
                'material_code': mat.code if mat else '', 'material_name': mat.name if mat else '',
                'warehouse_id': a.warehouse_id, 'batch_no': a.batch_no or '',
                'days': val, 'stock_value': _money((
                    _num(on_hand_qty(a.material_id, a.warehouse_id)) *
                    _num(mat.unit_cost if mat else 0))),
                'severity': a.severity, 'status': a.status,
                'suggestion': suggestion,
            })
        page_items, total = paginate_rows(items, params)
        return {'items': page_items, 'total': total, 'page': params['page'],
                'per_page': params['per_page']}
    fail(f'未知报表类型: {report_type}', 'NOT_FOUND')


@materials_flow_bp.route('/reports/<report_type>/export', methods=['GET'])
@_handle
def export_extended_report(report_type):
    """报表导出（统一 Excel 样式 + export_material_report 审计）。"""
    from services.material_report import parse_report_params, export_report_excel
    params = parse_report_params()
    report = extended_reports(report_type)
    if isinstance(report, tuple):
        return report
    items = report.get('items') or report.get('rows') or []
    headers = list(dict.fromkeys(
        [k for k in (list(items[0].keys()) if items else []) if not isinstance(items[0].get(k), (dict, list))]
    )) if items else ['alert_type', 'status']
    data, filename = export_report_excel(report_type, headers, items, params)
    db.session.commit()
    from flask import Response
    return Response(
        data,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition': f'attachment; filename={filename}'},
    )


# ===========================================================================
# 模块十二/十四：权限矩阵与校验规则字典
# ===========================================================================
@materials_flow_bp.route('/permissions/matrix', methods=['GET'])
@_handle
def permissions_matrix():
    from models.permissions import PERMISSION_CATEGORIES
    from services.material_support import SOD_RULES
    return {'material_permissions': PERMISSION_CATEGORIES.get('material', {}).get('permissions', []),
            'sod_rules': [{'code': k, 'description': v[0],
                           'forbidden_actions': v[1], 'protected_action': v[2]}
                          for k, v in SOD_RULES.items()]}


@materials_flow_bp.route('/validation-rules', methods=['GET'])
@_handle
def validation_rules():
    from services.material_support import ERROR_CODES
    return {
        'error_codes': ERROR_CODES,
        'levels': {
            'field': ['必填', '编码正则', '数值精度', '税率[0,100)', '枚举', 'effective_from<=effective_to'],
            'master': ['编码唯一', '分类末级', '单位存在', '模板必填参数齐备', '版本唯一生效', '替代无环'],
            'document': ['明细至少一行', 'quantity>0', 'done_quantity<=quantity', '源/目标仓不同', '状态机'],
            'stock': ['可用量充足', '批次余量充足', '批次未过期/冻结', 'qc_status=released', 'SN 条数=数量'],
            'cross_doc': ['收货<=PO未收', '领料<=定额或超领流程', '退料<=原发未退', 'PR转PO不超量'],
            'concurrency': ['乐观锁 version', '幂等键', '仓库冻结', '盘点冻结'],
        },
    }
