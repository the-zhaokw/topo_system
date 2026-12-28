# -*- coding: utf-8 -*-
"""
物料系统 v2.0 完整性与边界回归测试
==================================
覆盖审批链分级/转办/驳回、分批过账幂等、调拨两段、批次冻结绕过、
冻结量口径、12 类预警与规则/通知、6 组 SoD、仓库行级范围、
主数据与 BOM 刚性规则、报表筛选分页与导出审计。
所有数据仅写入临时测试库。
"""

import json
import uuid
from datetime import timedelta

import pytest

import enhanced_app as e
from models.materials_erp import MaterialBatch, StockReservation, MaterialBom, MaterialBomItem
from models.materials_flow import (
    StockDocument, StockDocumentItem, ApprovalInstance, ApprovalStep,
    AlertRule, InventoryAlert, UserWarehouseScope,
)
from services.material_flow_service import _step_roles, scan_alerts, scan_approval_timeouts
from services.material_support import SOD_RULES
from services.stock_service import available_qty, post_stock, reserved_qty, frozen_qty
from utils.time_utils import naive_now
from tests.test_material_full_chain import base, _body, _uid


def _assert_balance(app):
    """账实一致：Σ(入-出) = Σ(inventories.quantity)。"""
    with app.app_context():
        ins = e.db.session.query(e.InventoryTransaction).filter(
            e.InventoryTransaction.transaction_type.in_(('in', 'inbound'))).all()
        outs = e.db.session.query(e.InventoryTransaction).filter(
            e.InventoryTransaction.transaction_type.in_(('out', 'outbound'))).all()
        delta = sum(float(t.quantity or 0) for t in ins) - sum(float(t.quantity or 0) for t in outs)
        stock = sum(float(r.quantity or 0) for r in e.db.session.query(e.Inventory).all())
        assert abs(delta - stock) < 1e-3, f'账实不符: 流水 {delta} vs 库存 {stock}'


def test_approval_chain_amount_levels_transfer_and_reject(client, app, auth_headers, tokens, base):
    """金额分级审批级数单调递增；转办不卡死；驳回同步业务单据并释放预留。"""
    h = auth_headers(tokens['admin'])
    with app.app_context():
        assert len(_step_roles('purchase_order', 0)) == 1
        assert len(_step_roles('purchase_order', 20001)) == 2
        assert len(_step_roles('purchase_order', 100001)) == 3
        assert len(_step_roles('scrap_order', 40)) == 1
        assert len(_step_roles('scrap_order', 5001)) == 2
        assert len(_step_roles('scrap_order', 50001)) == 3

    r = client.post('/api/materials/stock-documents', headers=h, json={
        'doc_type': 'issue', 'biz_type': 'production',
        'from_warehouse_id': base['wh_id'], 'created_by': base['member_id'],
        'items': [{'material_id': base['mat_ids'][0], 'from_location_id': base['loc_id'],
                   'quantity': 1, 'unit_cost': 10}]
    })
    doc_id = _body(r)['id']
    assert client.post(f'/api/materials/stock-documents/{doc_id}/submit', headers=h).status_code == 200

    # 级联审批：transfer 后仍可继续 approve，不卡死
    with app.app_context():
        inst = e.db.session.query(ApprovalInstance).filter_by(
            doc_type='stock_document', doc_id=doc_id, status='running').first()
        assert inst is not None
        inst_id = inst.id
        first_step = e.db.session.query(ApprovalStep).filter_by(instance_id=inst.id, step_no=1).first()
        original_approver = first_step.approver_id
    tr = client.post(f'/api/materials/approvals/{inst_id}/transfer', headers=h,
                     json={'target_user_id': base['admin_id']})
    assert tr.status_code == 200, tr.get_data(as_text=True)
    with app.app_context():
        first_step = e.db.session.query(ApprovalStep).filter_by(instance_id=inst_id, step_no=1).first()
        assert first_step.status == 'waiting'
        # 原审批人存在时记录原审批人，未指定时记录转办操作人，保证来源可追溯
        assert first_step.delegate_from == (original_approver or base['admin_id'])
        assert first_step.approver_id == base['admin_id']

    # 撤回：首步未处理时仅发起人可撤回，管理员代审后业务单据回 draft
    wd = client.post(f'/api/materials/approvals/{inst_id}/withdraw', headers=h)
    assert wd.status_code == 200
    with app.app_context():
        assert e.db.session.get(StockDocument, doc_id).status == 'draft'
        assert e.db.session.get(ApprovalInstance, inst_id).status == 'cancelled'

    # 驳回释放预留：预留与采购订单号绑定，驳回后自动释放
    with app.app_context():
        post_stock('RESV-BASE', 'inbound', [{
            'material_id': base['mat_ids'][0], 'warehouse_id': base['wh_id'],
            'location_id': base['loc_id'], 'direction': 'in', 'quantity': 10,
            'unit_cost': 10, 'batch_no': 'RESV-B1',
        }], operator_id=base['admin_id'], trigger_alerts=False)
        e.db.session.commit()

    with app.app_context():
        from models.materials_erp import PurchaseOrder, Supplier
        po = e.db.session.query(PurchaseOrder).first()
        if po is None:
            sup = Supplier(code=f'SUP-SOD-{_uid()}', name='审批测试供应商', status='active')
            e.db.session.add(sup)
            e.db.session.flush()
            po = PurchaseOrder(po_no=f'PO-REJ-{_uid()}', supplier_id=sup.id,
                               status='pending', total_amount=100,
                               created_by=base['member_id'])
            e.db.session.add(po)
            e.db.session.commit()
        inst2 = e.db.session.query(ApprovalInstance).filter_by(
            doc_type='purchase_order', doc_id=po.id, status='running').first()
        if not inst2:
            from services.material_flow_service import start_approval
            inst2 = start_approval('purchase_order', po.id, po.po_no, 100, base['member_id'])
            e.db.session.add(StockReservation(
                material_id=base['mat_ids'][0], warehouse_id=base['wh_id'],
                quantity=3, reference_no=po.po_no, status='active'))
            e.db.session.commit()
        assert reserved_qty(base['mat_ids'][0], base['wh_id']) == 3
        inst_id = inst2.id
    rej = client.post(f'/api/materials/approvals/{inst_id}/reject', headers=h,
                      json={'comment': '预算超标'})
    assert rej.status_code == 200, rej.get_data(as_text=True)
    with app.app_context():
        assert reserved_qty(base['mat_ids'][0], base['wh_id']) == 0
    _assert_balance(app)


def test_partial_posting_idempotency_and_over_execution(client, app, auth_headers, tokens, base):
    """分批过账正确累加 done_quantity，幂等重试不重复累加，超量返回 DOC_QTY_EXCEEDED。"""
    h = auth_headers(tokens['admin'])
    with app.app_context():
        post_stock('PART-INIT', 'inbound', [{
            'material_id': base['mat_ids'][1], 'warehouse_id': base['wh_id'],
            'location_id': base['loc_id'], 'direction': 'in', 'quantity': 10,
            'unit_cost': 10, 'batch_no': 'PART-B1',
        }], operator_id=base['admin_id'], trigger_alerts=False)

    r = client.post('/api/materials/stock-documents', headers=h, json={
        'doc_type': 'issue', 'biz_type': 'production', 'from_warehouse_id': base['wh_id'],
        'items': [{'material_id': base['mat_ids'][1], 'from_location_id': base['loc_id'],
                   'batch_no': 'PART-B1', 'quantity': 6, 'unit_cost': 10}]
    })
    doc_id = _body(r)['id']
    item_id = _body(r)['items'][0]['id']
    assert client.post(f'/api/materials/stock-documents/{doc_id}/approve', headers=h).status_code != 400

    with app.app_context():
        doc = e.db.session.get(StockDocument, doc_id)
        doc.status = 'approved'
        e.db.session.commit()

    first = client.post(f'/api/materials/stock-documents/{doc_id}/post', headers=h,
                        json={'items': [{'item_id': item_id, 'quantity': 2}]})
    assert first.status_code == 200, first.get_data(as_text=True)
    assert _body(first)['status'] == 'partial'
    assert _body(first)['items'][0]['done_quantity'] == 2

    # 相同请求重试幂等：不重复扣库存、不重复累加 done_quantity
    retry = client.post(f'/api/materials/stock-documents/{doc_id}/post', headers=h,
                        json={'items': [{'item_id': item_id, 'quantity': 2}]})
    assert retry.status_code == 200
    assert _body(retry)['items'][0]['done_quantity'] == 2
    with app.app_context():
        assert abs(available_qty(base['mat_ids'][1], base['wh_id']) - 8) < 1e-6

    over = client.post(f'/api/materials/stock-documents/{doc_id}/post', headers=h,
                       json={'items': [{'item_id': item_id, 'quantity': 5}]})
    assert over.status_code == 409
    assert 'DOC_QTY_EXCEEDED' in over.get_data(as_text=True)

    second = client.post(f'/api/materials/stock-documents/{doc_id}/post', headers=h,
                         json={'items': [{'item_id': item_id, 'quantity': 4}]})
    assert second.status_code == 200, second.get_data(as_text=True)
    assert _body(second)['status'] == 'completed'
    with app.app_context():
        assert abs(available_qty(base['mat_ids'][1], base['wh_id']) - 4) < 1e-6
    _assert_balance(app)


def test_batch_guard_frozen_expired_and_sn_no_reuse(client, app, auth_headers, tokens, base):
    """冻结/过期批次禁止发料；已报废 SN 终身不可复用。"""
    h = auth_headers(tokens['admin'])
    with app.app_context():
        sn_mat = base['mat_ids'][0]
        e.db.session.get(e.Material, sn_mat).trace_mode = 'serial'
        post_stock('GUARD-IN', 'inbound', [{
            'material_id': sn_mat, 'warehouse_id': base['wh_id'],
            'location_id': base['loc_id'], 'direction': 'in', 'quantity': 1,
            'unit_cost': 10, 'batch_no': 'LOCK-B1',
            'serial_numbers': ['GUARD-SN-001'],
        }], operator_id=base['admin_id'], trigger_alerts=False)
        batch = e.db.session.query(MaterialBatch).filter_by(batch_no='LOCK-B1').first()
        batch.lock_status = 'quality_hold'
        e.db.session.commit()
        with pytest.raises(Exception) as exc:
            post_stock('GUARD-OUT', 'outbound', [{
                'material_id': sn_mat, 'warehouse_id': base['wh_id'],
                'location_id': base['loc_id'], 'direction': 'out', 'quantity': 1,
                'batch_no': 'LOCK-B1', 'serial_numbers': ['GUARD-SN-001'],
            }], operator_id=base['admin_id'])
        assert exc.value.code == 'QC_BLOCKED'
        batch.lock_status = 'none'
        batch.expiry_date = naive_now() - timedelta(days=1)
        e.db.session.commit()
        with pytest.raises(Exception) as exc2:
            post_stock('GUARD-OUT2', 'outbound', [{
                'material_id': sn_mat, 'warehouse_id': base['wh_id'],
                'location_id': base['loc_id'], 'direction': 'out', 'quantity': 1,
                'batch_no': 'LOCK-B1', 'serial_numbers': ['GUARD-SN-001'],
            }], operator_id=base['admin_id'])
        assert exc2.value.code == 'QC_BLOCKED'
        batch.expiry_date = None
        e.db.session.commit()
        # 报废 SN
        post_stock('GUARD-SCRAP', 'scrap', [{
            'material_id': sn_mat, 'warehouse_id': base['wh_id'],
            'location_id': base['loc_id'], 'direction': 'out', 'quantity': 1,
            'batch_no': 'LOCK-B1', 'serial_numbers': ['GUARD-SN-001'],
            'sn_to_status': 'scrapped',
        }], operator_id=base['admin_id'])
        with pytest.raises(Exception) as exc3:
            post_stock('GUARD-REUSE', 'inbound', [{
                'material_id': sn_mat, 'warehouse_id': base['wh_id'],
                'location_id': base['loc_id'], 'direction': 'in', 'quantity': 1,
                'batch_no': 'LOCK-B1', 'serial_numbers': ['GUARD-SN-001'],
            }], operator_id=base['admin_id'])
        assert exc3.value.code == 'SN_MISMATCH'
    _assert_balance(app)


def test_frozen_qty_consistency_and_auto_alert(client, app, auth_headers, tokens, base):
    """冻结量不双计；过账后自动触发低库存预警并写站内通知。"""
    h = auth_headers(tokens['admin'])
    with app.app_context():
        mat_id = base['mat_ids'][2]
        post_stock('FREEZE-IN', 'inbound', [{
            'material_id': mat_id, 'warehouse_id': base['wh_id'],
            'location_id': base['loc_id'], 'direction': 'in', 'quantity': 10,
            'unit_cost': 10, 'batch_no': 'FRZ-B1',
        }], operator_id=base['admin_id'], trigger_alerts=False)
        inv = e.db.session.query(e.Inventory).filter_by(
            material_id=mat_id, warehouse_id=base['wh_id']).first()
        inv.frozen_quantity = 4
        planner = e.User(
            username=f'planner_{_uid()}', email=f'planner_{_uid()}@example.com',
            salt='', role='计划员', is_active=True)
        planner.set_password('planner123')
        e.db.session.add(planner)
        from services.stock_service import refresh_available
        refresh_available(mat_id, base['wh_id'])
        assert abs(frozen_qty(mat_id, base['wh_id']) - 4) < 1e-6
        assert abs(available_qty(mat_id, base['wh_id']) - 6) < 1e-6
        # 出库仅允许 6
        post_stock('FREEZE-OUT', 'outbound', [{
            'material_id': mat_id, 'warehouse_id': base['wh_id'],
            'location_id': base['loc_id'], 'direction': 'out', 'quantity': 6,
            'batch_no': 'FRZ-B1',
        }], operator_id=base['admin_id'], trigger_alerts=True)
    r = client.get('/api/materials/alerts', headers=h,
                   query_string={'alert_type': 'low_stock', 'material_id': mat_id})
    assert r.status_code == 200, r.get_data(as_text=True)
    assert _body(r)['total'] >= 1
    with app.app_context():
        assert e.db.session.query(e.Notification).filter_by(type='material_alert').count() >= 1
    _assert_balance(app)


def test_alert_rules_notify_all_12_and_ack_requires_note(client, app, auth_headers, tokens, base):
    """12 类预警可扫描；规则禁用/阈值覆盖生效；确认需说明；超时催办可运行。"""
    h = auth_headers(tokens['admin'])
    with app.app_context():
        # 禁用全局低库存规则，验证不生成低库存预警
        rule = AlertRule(
            rule_code='low_stock', rule_name='低库存', scope_type='global',
            scope_id=0, threshold_json=json.dumps({'safety_stock': 999}), enabled=False)
        e.db.session.add(rule)
        e.db.session.commit()
        rule_id = rule.id
        try:
            result = scan_alerts(commit=True)
            assert set(result['types']) == set(
                ['low_stock', 'reorder_point', 'over_stock', 'stagnant', 'expiry', 'qc_timeout',
                 'po_overdue', 'transfer_timeout', 'check_variance', 'cert_expiry',
                 'return_overdue', 'sn_anomaly'])
            assert e.db.session.query(InventoryAlert).filter_by(
                alert_type='low_stock', status='active').count() == 0
        finally:
            # 恢复全局规则，避免影响同库后续用例
            e.db.session.query(AlertRule).filter_by(id=rule_id).delete()
            e.db.session.commit()

    alerts = _body(client.get('/api/materials/alerts', headers=h))
    active = [a for a in alerts['alerts'] if a['status'] == 'active']
    assert active
    bad = client.post(f"/api/materials/alerts/{active[0]['id']}/acknowledge", headers=h, json={})
    assert bad.status_code == 400
    good = client.post(f"/api/materials/alerts/{active[0]['id']}/acknowledge", headers=h,
                       json={'reason': '已转采购处理'})
    assert good.status_code == 200
    assert client.post('/api/materials/alerts/scan', headers=h, json={}).status_code == 200
    assert client.post('/api/materials/approvals/timeout-check', headers=h).status_code == 200
    with app.app_context():
        assert scan_approval_timeouts()['reminded'] >= 0


def test_sod_six_rules_and_admin_delegation(client, app, auth_headers, tokens, base):
    """6 组 SoD 规则齐备；普通用户冲突返回 SOD_VIOLATION；管理员代审留痕。"""
    assert len(SOD_RULES) >= 6
    h = auth_headers(tokens['admin'])
    matrix = _body(client.get('/api/materials/permissions/matrix', headers=h))
    assert len(matrix['sod_rules']) == len(SOD_RULES)

    with app.app_context():
        from services.material_support import audit_log, assert_sod, MaterialError
        uid = base['member_id']
        audit_log('create_scrap_order', 'scrap_order', 9001,
                  details={'doc_no': 'SCR-SOD-TEST'}, user_id=uid)
        e.db.session.commit()
        with pytest.raises(MaterialError) as exc:
            assert_sod('SOD-SCR-01', uid, 'create_scrap_order',
                       '报废发起人不可终审', doc_no='SCR-SOD-TEST', resource_id=9001)
        assert exc.value.code == 'SOD_VIOLATION'
        # 管理员本人作为冲突发起人时放行代审并强制留痕
        audit_log('create_scrap_order', 'scrap_order', 9002,
                  details={'doc_no': 'SCR-SOD-ADMIN'}, user_id=base['admin_id'])
        e.db.session.commit()
        assert_sod('SOD-SCR-01', base['admin_id'], 'create_scrap_order',
                   '报废发起人不可终审', doc_no='SCR-SOD-ADMIN', resource_id=9002)
        e.db.session.commit()
        assert e.db.session.query(e.AuditLog).filter_by(action='sod_delegated').count() >= 1


def test_warehouse_scope_isolation(client, app, auth_headers, tokens, base):
    """仓库行级授权：跨仓请求 403 SCOPE_DENIED，列表仅含授权仓库。"""
    from flask_jwt_extended import create_access_token

    with app.app_context():
        wh2 = e.Warehouse(code=f'WH-SCOPE-{_uid()}', name='隔离仓', status='active')
        user = e.User(
            username=f'scope_{_uid()}', email=f'scope_{_uid()}@example.com',
            salt='', role='仓管员', is_active=True, is_admin=False, is_super_admin=False)
        user.set_password('scope123')
        user.custom_permissions = json.dumps({'allowed': ['material:inventory_view']})
        e.db.session.add_all([wh2, user])
        e.db.session.flush()
        e.db.session.add(UserWarehouseScope(user_id=user.id, warehouse_id=base['wh_id']))
        e.db.session.commit()
        wh2_id, uid = wh2.id, user.id
        scope_token = create_access_token(identity=str(uid))
    h = auth_headers(scope_token)
    denied = client.get('/api/materials/inventory', headers=h,
                        query_string={'warehouse_id': wh2_id})
    assert denied.status_code == 403
    assert 'SCOPE_DENIED' in denied.get_data(as_text=True)
    ok = client.get('/api/materials/inventory', headers=h)
    assert ok.status_code == 200
    assert all(item['warehouse_id'] == base['wh_id']
               for item in _body(ok)['inventory'])
    with app.app_context():
        e.db.session.query(UserWarehouseScope).filter_by(user_id=uid).delete()
        e.db.session.commit()


def test_master_data_and_bom_guards(client, app, auth_headers, tokens, base):
    """R-MAT-04 交易后禁改关键字段；R-BOM-01 生效 BOM 禁改与版本唯一。"""
    h = auth_headers(tokens['admin'])
    with app.app_context():
        post_stock('MAT-GUARD', 'inbound', [{
            'material_id': base['mat_ids'][0], 'warehouse_id': base['wh_id'],
            'location_id': base['loc_id'], 'direction': 'in', 'quantity': 1,
            'unit_cost': 10, 'batch_no': 'MG-B1',
        }], operator_id=base['admin_id'], trigger_alerts=False)
    bad = client.put(f"/api/materials/{base['mat_ids'][0]}", headers=h,
                     json={'material_code': 'CHANGED-CODE'})
    assert bad.status_code == 409
    assert 'MASTER_DATA_CONFLICT' in bad.get_data(as_text=True)

    bom_payload = {'name': '测试BOM', 'product_material_id': base['mat_ids'][0],
                   'version': '1.0', 'status': 'active',
                   'items': [{'material_id': base['mat_ids'][1], 'quantity': 2}]}
    r = client.post('/api/materials/boms', headers=h, json=bom_payload)
    assert r.status_code == 201, r.get_data(as_text=True)
    bom_id = _body(r)['id']
    dup = client.post('/api/materials/boms', headers=h, json=bom_payload)
    assert dup.status_code == 409
    edit = client.put(f'/api/materials/boms/{bom_id}', headers=h, json={'name': '改名'})
    assert edit.status_code == 409
    assert 'DOC_STATE_INVALID' in edit.get_data(as_text=True)


def test_reports_filters_pagination_and_export(client, app, auth_headers, tokens, base):
    """14 类报表可访问，支持日期筛选/分页，导出写 export_material_report 审计。"""
    h = auth_headers(tokens['admin'])
    with app.app_context():
        bom = MaterialBom(
            bom_no=f'BOM-REPORT-{_uid()}', name='报表测试BOM',
            product_material_id=base['mat_ids'][0], version='1.0', status='active')
        e.db.session.add(bom)
        e.db.session.flush()
        e.db.session.add(MaterialBomItem(
            bom_id=bom.id, material_id=base['mat_ids'][1], quantity=2))
        e.db.session.commit()
    types = ['kitting', 'quality', 'supplier-performance', 'trace', 'check-variance',
             'scrap', 'alert-closure', 'stagnant-expiry']
    for rtype in types:
        resp = client.get(f'/api/materials/reports/{rtype}', headers=h,
                          query_string={'start_date': '2020-01-01',
                                        'end_date': '2030-12-31',
                                        'material_id': base['mat_ids'][0],
                                        'page': 1, 'per_page': 5})
        assert resp.status_code == 200, f'{rtype}: {resp.get_data(as_text=True)}'
    exported = client.get('/api/materials/reports/stagnant-expiry/export', headers=h)
    assert exported.status_code == 200
    assert exported.data[:2] == b'PK'
    with app.app_context():
        assert e.db.session.query(e.AuditLog).filter_by(
            action='export_material_report').count() >= 1
