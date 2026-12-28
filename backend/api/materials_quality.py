# -*- coding: utf-8 -*-
"""
物料质检与不合格品处理 API（IQC / IPQC / OQC / NC / MRB）
=========================================================
对应 docs/material_system_comprehensive_plan.md v2.0 §12、§19.1。
"""

from functools import wraps

from flask import Blueprint, jsonify, request
from flask_jwt_extended import verify_jwt_in_request, get_jwt_identity

from config.extensions import db
from services.material_support import (
    MaterialError, fail, qty as _qty, price as _price, num as _num,
    as_bool, next_doc_no,     current_user_id, audit_log, json_dumps,
    assert_not_self_approve, assert_sod,
)
from services.stock_service import post_stock, available_qty
from utils.time_utils import naive_now
from models.materials_quality import (
    Inspection, InspectionItem, Nonconformity, MrbDecision,
)
from models.materials_flow import StockDocument, ScrapOrder, ScrapItem

materials_quality_bp = Blueprint('materials_quality', __name__, url_prefix='/materials')

QUALITY_VIEW = 'material:quality_view'
QUALITY_EDIT = 'material:quality_edit'
QUALITY_APPROVE = 'material:quality_approve'


def _guard():
    if request.method == 'OPTIONS':
        return None
    path = request.path or ''
    method = request.method
    from utils.permission_unified import check_perm
    from enhanced_app import User
    try:
        verify_jwt_in_request()
    except Exception:
        return jsonify({'error': '未登录或登录已过期', 'code': 'UNAUTHORIZED'}), 401
    code = QUALITY_VIEW if method == 'GET' else (
        QUALITY_APPROVE if ('/conclude' in path or '/mrb-decision' in path) else QUALITY_EDIT)
    user = db.session.get(User, get_jwt_identity())
    if not user:
        return jsonify({'error': '用户不存在', 'code': 'UNAUTHORIZED'}), 401
    if not check_perm(user, code):
        return jsonify({'error': f'缺少权限：{code}', 'code': 'PERMISSION_DENIED',
                        'required_permission': code}), 403
    return None


materials_quality_bp.before_request(_guard)


def _json():
    return request.get_json(silent=True) or {}


def _handle(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except MaterialError as e:
            db.session.rollback()
            body, status = e.to_response()
            return jsonify(body), status
    return wrapper


def _paginate(query):
    page = max(1, int(request.args.get('page', 1) or 1))
    per_page = min(200, max(1, int(request.args.get('per_page', 50) or 50)))
    total = query.count()
    rows = query.offset((page - 1) * per_page).limit(per_page).all()
    data = [row.to_dict() for row in rows]
    return {'items': data, 'rows': data, 'total': total, 'page': page, 'per_page': per_page}


@materials_quality_bp.route('/inspections', methods=['GET', 'POST'])
@_handle
def inspections():
    if request.method == 'GET':
        q = db.session.query(Inspection)
        for field in ('status', 'inspection_type', 'result', 'supplier_id'):
            if request.args.get(field):
                q = q.filter(getattr(Inspection, field) == request.args[field])
        return _paginate(q.order_by(Inspection.created_at.desc()))
    data = _json()
    if not data.get('qty') or _qty(data['qty']) <= 0:
        fail('送检数量 qty 必须大于 0')
    prefix = str(data.get('inspection_type') or 'iqc').upper()
    ins = Inspection(
        inspection_no=next_doc_no(Inspection, Inspection.inspection_no, prefix),
        inspection_type=data.get('inspection_type', 'iqc'),
        source_type=data.get('source_type'), source_no=data.get('source_no'),
        supplier_id=data.get('supplier_id'), warehouse_id=data.get('warehouse_id'),
        location_id=data.get('location_id'),
        sample_plan=data.get('sample_plan', 'sampling'),
        sample_qty=_qty(data.get('sample_qty') or 0),
        qty=_qty(data['qty']), status='pending',
        remark=data.get('remark'),
        created_by=data.get('created_by') or current_user_id(),
    )
    db.session.add(ins)
    db.session.flush()
    for idx, row in enumerate(data.get('items') or [], start=1):
        if not row.get('material_id'):
            fail(f'第 {idx} 行检验明细缺少 material_id')
        db.session.add(InspectionItem(
            inspection_id=ins.id, material_id=row['material_id'],
            batch_no=row.get('batch_no'), serial_number=row.get('serial_number'),
            spec_item=row.get('spec_item'),
            qty_checked=_qty(row.get('qty_checked') or ins.qty),
            qty_pass=_qty(row.get('qty_pass') or 0),
            qty_fail=_qty(row.get('qty_fail') or 0),
            defect_code=row.get('defect_code'),
            measure_value=row.get('measure_value'),
            conclusion=row.get('conclusion'), remark=row.get('remark'),
        ))
    audit_log('create_inspection', 'inspection', ins.id, after=ins.to_dict())
    db.session.commit()
    return jsonify(ins.to_dict()), 201


@materials_quality_bp.route('/inspections/<int:inspection_id>', methods=['GET', 'PUT'])
@_handle
def inspection_detail(inspection_id):
    ins = db.session.get(Inspection, inspection_id)
    if not ins:
        fail('检验单不存在', 'NOT_FOUND')
    if request.method == 'GET':
        d = ins.to_dict()
        d['items'] = [i.to_dict() for i in db.session.query(InspectionItem).filter_by(
            inspection_id=ins.id).all()]
        return d
    if ins.status not in ('pending', 'inspecting'):
        fail('已判定检验单不可编辑', 'DOC_STATE_INVALID', {'status': ins.status})
    data = _json()
    for key in ('sample_plan', 'sample_qty', 'remark', 'inspector_id'):
        if key in data:
            setattr(ins, key, data[key])
    if data.get('status') == 'inspecting':
        ins.status = 'inspecting'
        ins.inspector_id = ins.inspector_id or current_user_id()
        ins.inspected_at = naive_now()
    audit_log('update_inspection', 'inspection', ins.id, after=ins.to_dict())
    db.session.commit()
    return ins.to_dict()


@materials_quality_bp.route('/inspections/<int:inspection_id>/conclude', methods=['POST'])
@_handle
def inspection_conclude(inspection_id):
    """检验判定（R-QC-01/02/03/06）。

    pass → 状态 qualified，合格量生成 IN 入库单并过账（若提供仓库/库位/物料）；
    fail → 状态 unqualified，自动生成 NC 单并移入隔离库位；
    concession → 状态 concession，按批准量生成让步接收记录。
    """
    ins = db.session.get(Inspection, inspection_id)
    if not ins:
        fail('检验单不存在', 'NOT_FOUND')
    if ins.status not in ('pending', 'inspecting'):
        fail('检验单已判定', 'DOC_STATE_INVALID', {'status': ins.status})
    data = _json()
    result = data.get('result')
    if result not in ('pass', 'fail', 'concession'):
        fail('result 必须为 pass/fail/concession')
    assert_not_self_approve(ins.created_by)
    before = ins.to_dict()
    ins.result = result
    ins.inspected_at = naive_now()
    ins.inspector_id = ins.inspector_id or current_user_id()
    ins.reviewer_id = current_user_id()
    ins.reviewed_at = naive_now()
    ins.status = {'pass': 'qualified', 'fail': 'unqualified',
                  'concession': 'concession'}[result]
    if data.get('remark'):
        ins.remark = data['remark']

    items = db.session.query(InspectionItem).filter_by(inspection_id=ins.id).all()
    nc = None
    inbound_doc = None
    if result == 'fail':
        nc = Nonconformity(
            nc_no=next_doc_no(Nonconformity, Nonconformity.nc_no, 'NC'),
            inspection_id=ins.id, source_type='inspection', source_no=ins.inspection_no,
            supplier_id=ins.supplier_id,
            material_id=items[0].material_id if items else data.get('material_id'),
            batch_no=items[0].batch_no if items else data.get('batch_no'),
            qty=_qty(data.get('fail_qty') or sum(_num(i.qty_fail) for i in items) or ins.qty),
            defect_code=data.get('defect_code') or (items[0].defect_code if items else None),
            defect_desc=data.get('defect_desc'),
            severity=data.get('severity', 'major'),
            status='quarantined',
            quarantine_location_id=data.get('quarantine_location_id') or ins.location_id,
            quarantined_at=naive_now(), created_by=ins.created_by or current_user_id(),
        )
        db.session.add(nc)
        db.session.flush()
        if nc.quarantine_location_id and nc.batch_no:
            # 将不合格量移入隔离库位（不计可用量）
            try:
                post_stock(nc.nc_no, 'adjustment', [{
                    'material_id': nc.material_id,
                    'warehouse_id': ins.warehouse_id,
                    'location_id': nc.quarantine_location_id,
                    'direction': 'in', 'quantity': _num(nc.qty),
                    'batch_no': nc.batch_no, 'qc_status': 'nonconforming',
                    'reason': 'IQC 不合格隔离',
                }], operator_id=current_user_id(), idempotency_key=f'nc:{nc.id}',
                    commit=False)
            except MaterialError:
                pass
    elif result in ('pass', 'concession') and ins.warehouse_id and ins.location_id and items:
        approved_qty = _qty(data.get('approved_qty') or ins.qty)
        if result == 'concession':
            if not data.get('condition_desc'):
                fail('让步接收必须注明限量/限期条件', 'VALIDATION_ERROR')
            if approved_qty > _num(data.get('allowed_qty', approved_qty)):
                fail('让步接收放行量不得超过批准量', 'DOC_QTY_EXCEEDED')
        lines = []
        for item in items:
            q = _qty(data.get('approved_qty') or item.qty_pass or item.qty_checked or ins.qty)
            if q <= 0:
                continue
            lines.append({
                'material_id': item.material_id, 'warehouse_id': ins.warehouse_id,
                'location_id': ins.location_id, 'direction': 'in',
                'quantity': q, 'unit_cost': _price(data.get('unit_cost') or 0),
                'batch_no': item.batch_no or data.get('batch_no') or '',
                'qc_status': 'released', 'inspection_id': ins.id,
                'reason': '让步接收' if result == 'concession' else 'IQC 放行入库',
            })
        if lines:
            inbound_doc = StockDocument(
                doc_no=next_doc_no(StockDocument, StockDocument.doc_no, 'IN'),
                doc_type='inbound', biz_type='purchase',
                status='approved', source_type='inspection', source_no=ins.inspection_no,
                to_warehouse_id=ins.warehouse_id, handler_id=current_user_id(),
                created_by=current_user_id(), completed_at=naive_now(),
            )
            db.session.add(inbound_doc)
            db.session.flush()
            try:
                post_stock(inbound_doc.doc_no, 'inbound', lines,
                           operator_id=current_user_id(),
                           idempotency_key=f'inspection:{ins.id}:release',
                           remark='检验放行入库', commit=False)
                inbound_doc.status = 'completed'
            except MaterialError as e:
                db.session.rollback()
                return jsonify(e.to_response()[0]), e.status

    audit_log('inspect_conclude', 'inspection', ins.id,
              before=before, after=ins.to_dict(),
              details={'result': result, 'nc_id': nc.id if nc else None,
                       'inbound_doc_id': inbound_doc.id if inbound_doc else None})
    db.session.commit()
    return {'inspection': ins.to_dict(), 'nonconformity': nc.to_dict() if nc else None,
            'inbound_document': inbound_doc.to_dict() if inbound_doc else None}


@materials_quality_bp.route('/nonconformities', methods=['GET', 'POST'])
@_handle
def nonconformities():
    if request.method == 'GET':
        q = db.session.query(Nonconformity)
        for field in ('status', 'severity', 'supplier_id', 'material_id'):
            if request.args.get(field):
                q = q.filter(getattr(Nonconformity, field) == request.args[field])
        return _paginate(q.order_by(Nonconformity.created_at.desc()))
    data = _json()
    if not data.get('material_id') or _qty(data.get('qty')) <= 0:
        fail('material_id 与 qty(>0) 必填')
    nc = Nonconformity(
        nc_no=next_doc_no(Nonconformity, Nonconformity.nc_no, 'NC'),
        inspection_id=data.get('inspection_id'), source_type=data.get('source_type'),
        source_no=data.get('source_no'), supplier_id=data.get('supplier_id'),
        material_id=data['material_id'], batch_no=data.get('batch_no'),
        serial_number=data.get('serial_number'), qty=_qty(data['qty']),
        defect_code=data.get('defect_code'), defect_desc=data.get('defect_desc'),
        severity=data.get('severity', 'major'), status='open',
        quarantine_location_id=data.get('quarantine_location_id'),
        created_by=data.get('created_by') or current_user_id(),
    )
    db.session.add(nc)
    db.session.flush()
    audit_log('create_nonconformity', 'nonconformity', nc.id, after=nc.to_dict())
    db.session.commit()
    return jsonify(nc.to_dict()), 201


@materials_quality_bp.route('/nonconformities/<int:nc_id>/mrb-decision', methods=['POST'])
@_handle
def mrb_decision(nc_id):
    """MRB 处置裁定：return_supplier / concession / sorting / rework / scrap / downgrade。"""
    nc = db.session.get(Nonconformity, nc_id)
    if not nc:
        fail('不合格品单不存在', 'NOT_FOUND')
    if nc.status in ('closed', 'disposed'):
        fail('不合格品单已关闭', 'DOC_STATE_INVALID', {'status': nc.status})
    data = _json()
    disposition = data.get('disposition')
    valid = {'return_supplier', 'concession', 'sorting', 'rework', 'scrap', 'downgrade'}
    if disposition not in valid:
        fail(f'disposition 必须为 {sorted(valid)} 之一')
    approved_qty = _qty(data.get('approved_qty') or nc.qty)
    if approved_qty <= 0 or approved_qty > _num(nc.qty):
        fail('批准处置数量必须在 (0, 不合格数量] 范围内', 'DOC_QTY_EXCEEDED')
    if not data.get('decision_reason'):
        fail('MRB 处置原因必填')
    assert_not_self_approve(nc.created_by)
    assert_sod('SOD-QC-01', current_user_id(), 'inspect_conclude',
               'IQC 结果录入人不可同时执行 MRB 终裁', doc_no=nc.nc_no,
               resource_id=nc_id)
    decision = MrbDecision(
        nc_id=nc.id, disposition=disposition, approved_qty=approved_qty,
        condition_desc=data.get('condition_desc'),
        claim_amount=data.get('claim_amount') or 0,
        mrb_members=json_dumps(data.get('mrb_members') or []),
        decision_reason=data['decision_reason'],
        approved_by=current_user_id(), approved_at=naive_now(),
        created_by=current_user_id(),
    )
    db.session.add(decision)
    db.session.flush()

    linked = None
    if disposition == 'return_supplier' and data.get('warehouse_id') and data.get('location_id'):
        doc = StockDocument(
            doc_no=next_doc_no(StockDocument, StockDocument.doc_no, 'OUT'),
            doc_type='outbound', biz_type='return_to_supplier',
            status='draft', source_type='nonconformity', source_no=nc.nc_no,
            from_warehouse_id=data['warehouse_id'], created_by=current_user_id(),
        )
        db.session.add(doc)
        db.session.flush()
        post_stock(doc.doc_no, 'outbound', [{
            'material_id': nc.material_id, 'warehouse_id': data['warehouse_id'],
            'location_id': data['location_id'], 'direction': 'out',
            'quantity': approved_qty, 'batch_no': nc.batch_no or '',
            'qc_status': 'nonconforming', 'reason': 'MRB 退货供应商',
        }], operator_id=current_user_id(), idempotency_key=f'nc:{nc.id}:return', commit=False)
        doc.status = 'completed'
        doc.completed_at = naive_now()
        linked = {'type': 'outbound_document', 'id': doc.id, 'doc_no': doc.doc_no}
    elif disposition == 'scrap':
        order = ScrapOrder(
            scrap_no=next_doc_no(ScrapOrder, ScrapOrder.scrap_no, 'SCR'),
            reason_type='nonconforming', source_type='nonconformity', source_no=nc.nc_no,
            status='draft', created_by=current_user_id(),
        )
        db.session.add(order)
        db.session.flush()
        db.session.add(ScrapItem(
            scrap_id=order.id, material_id=nc.material_id,
            warehouse_id=data.get('warehouse_id'), location_id=data.get('location_id'),
            batch_no=nc.batch_no, quantity=approved_qty,
            reason=data['decision_reason'],
        ))
        linked = {'type': 'scrap_order', 'id': order.id, 'scrap_no': order.scrap_no}

    nc.status = 'disposed' if not (disposition in ('rework', 'sorting')) else 'decision_made'
    audit_log('mrb_decision', 'nonconformity', nc.id,
              before=nc.to_dict(), after=nc.to_dict(),
              details={'disposition': disposition, 'decision_id': decision.id,
                       'linked': linked})
    db.session.commit()
    return {'nonconformity': nc.to_dict(), 'decision': decision.to_dict(), 'linked': linked}
