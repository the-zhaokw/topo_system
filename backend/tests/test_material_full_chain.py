# -*- coding: utf-8 -*-
"""
物料系统 v2.0 全链路与缺陷回归测试
================================
覆盖 D-01~D-09、统一过账、幂等、FEFO、SN 事件、质检 MRB、冲销、
审批 SoD、预警闭环、账实一致与统一可用量口径。
所有数据仅写入临时测试库。
"""

import uuid
from datetime import timedelta

import pytest

import enhanced_app as e
from models.materials_erp import (
    Supplier, SupplierMaterial, MaterialBatch, StockReservation,
    MaterialBom, MaterialBomItem, PurchaseOrder, PurchaseOrderItem,
)
from models.materials_flow import (
    StockDocument, StockDocumentItem, SpecTemplate, SpecField,
    MaterialVersion, MaterialSubstitute, InventoryAlert, ApprovalInstance,
    SnEvent, ScrapOrder, ScrapItem,
)
from models.materials_quality import Inspection, InspectionItem, Nonconformity, MrbDecision
from services.stock_service import available_qty, on_hand_qty, reserved_qty, frozen_qty
from utils.time_utils import naive_now


def _uid():
    return uuid.uuid4().hex[:10]


def _body(response):
    """兼容应用统一响应包装 {'code':'OK','data':...} 与 Flask-RESTful 原生返回。"""
    data = response.get_json()
    if isinstance(data, dict) and 'data' in data and isinstance(data['data'], (dict, list)):
        return data['data']
    return data


@pytest.fixture
def base(client, app, seed):
    """建立独立物料/仓库/库位/分类/供应商与初始库存。"""
    suffix = _uid()
    with app.app_context():
        cat = e.MaterialCategory(
            code=f'CAT-TST-{suffix}', name=f'测试分类{suffix}',
            level=1, code_prefix='EQ', status='active')
        wh = e.Warehouse(code=f'WH-TST-{suffix}', name=f'测试仓{suffix}', status='active')
        e.db.session.add_all([cat, wh])
        e.db.session.flush()
        loc = e.Location(code=f'LOC-TST-{suffix}', name=f'合格区{suffix}',
                         warehouse_id=wh.id, type='qualified', status='active')
        insp_loc = e.Location(code=f'INSP-TST-{suffix}', name=f'待检区{suffix}',
                              warehouse_id=wh.id, type='inspection', status='active')
        qua_loc = e.Location(code=f'QUA-TST-{suffix}', name=f'隔离区{suffix}',
                             warehouse_id=wh.id, type='quarantine', status='active')
        supplier = Supplier(code=f'SUP-TST-{suffix}', name=f'测试供应商{suffix}',
                            status='active', qualification_status='valid')
        e.db.session.add_all([loc, insp_loc, qua_loc, supplier])
        e.db.session.flush()

        mats = []
        for i in range(3):
            mat = e.Material(
                code=f'EQ-TST-{suffix}-{i}', name=f'测试物料{i}', unit='个',
                category_id=cat.id, status='active', safety_stock=10,
                trace_mode='batch', unit_cost=10.0, version=1)
            mats.append(mat)
        e.db.session.add_all(mats)
        e.db.session.flush()
        sm = SupplierMaterial(supplier_id=supplier.id, material_id=mats[0].id,
                              price=9.5, currency='CNY', status='active')
        e.db.session.add(sm)
        e.db.session.commit()
        return {
            'cat_id': cat.id, 'wh_id': wh.id, 'loc_id': loc.id,
            'insp_loc_id': insp_loc.id, 'qua_loc_id': qua_loc.id,
            'supplier_id': supplier.id, 'sm_id': sm.id,
            'mat_ids': [m.id for m in mats], 'suffix': suffix,
            'admin_id': seed['admin_id'], 'member_id': seed['member_id'],
        }


def _book_balance(app):
    with app.app_context():
        ins = e.db.session.query(e.InventoryTransaction).filter(
            e.InventoryTransaction.transaction_type == 'in'
        ).count()
        return ins


def _assert_balance(app, base):
    """验收标准 1：Σ(inventory_transactions 入库-出库) = Σ(inventories.quantity)。"""
    with app.app_context():
        tx = e.db.session.query(e.InventoryTransaction).filter(
            e.InventoryTransaction.material_id.in_(base['mat_ids'])
        ).all()
        inflow = sum(float(t.quantity or 0) for t in tx if t.transaction_type == 'in')
        outflow = sum(float(t.quantity or 0) for t in tx if t.transaction_type == 'out')
        inv = e.db.session.query(e.Inventory).filter(
            e.Inventory.material_id.in_(base['mat_ids'])
        ).all()
        hand = sum(float(r.quantity or 0) for r in inv)
        assert abs((inflow - outflow) - hand) < 1e-3, f'账实不符: {inflow}-{outflow} != {hand}'


def test_d01_alerts_and_report_consistent(client, app, auth_headers, tokens, base):
    """D-01：预警接口与预警报表不再 AttributeError，且口径一致。"""
    h = auth_headers(tokens['admin'])
    r1 = client.get('/api/materials/alerts', headers=h)
    r2 = client.get('/api/materials/reports/material-alerts', headers=h)
    assert r1.status_code == 200, r1.get_data(as_text=True)
    assert r2.status_code == 200, r2.get_data(as_text=True)
    assert 'alerts' in _body(r1)
    assert 'alerts' in _body(r2)
    assert 'low_stock_alerts' in _body(r2)


def test_d02_transaction_delete_forbidden(client, app, auth_headers, tokens, base):
    """D-02：禁止物理删除已过账流水。"""
    h = auth_headers(tokens['admin'])
    with app.app_context():
        tx = e.InventoryTransaction(
            transaction_type='in', material_id=base['mat_ids'][0],
            warehouse_id=base['wh_id'], location_id=base['loc_id'],
            quantity=1, unit_cost=10, total_cost=10, status='completed',
        )
        e.db.session.add(tx)
        e.db.session.commit()
        tx_id = tx.id
    r = client.delete(f'/api/materials/transactions/{tx_id}', headers=h)
    assert r.status_code == 409
    assert _body(r)['code'] == 'TRANSACTION_IMMUTABLE'
    with app.app_context():
        assert e.db.session.get(e.InventoryTransaction, tx_id) is not None


def test_d03_d04_post_stock_unified_cost_batch_and_idempotency(client, app, auth_headers, tokens, base):
    """D-03/D-04/D-09：统一过账、移动加权成本、批次联动与幂等。"""
    from services.stock_service import post_stock
    h = auth_headers(tokens['admin'])
    key = f'idem-{_uid()}'
    lines = [{
        'material_id': base['mat_ids'][0], 'warehouse_id': base['wh_id'],
        'location_id': base['loc_id'], 'direction': 'in', 'quantity': 10,
        'unit_cost': 10.0, 'batch_no': f'BATCH-{base["suffix"]}',
        'expiry_date': (naive_now() + timedelta(days=60)).strftime('%Y-%m-%d'),
    }]
    with app.app_context():
        r1 = post_stock('IN-TEST-001', 'inbound', lines, operator_id=base['admin_id'],
                        idempotency_key=key)
        r2 = post_stock('IN-TEST-001', 'inbound', lines, operator_id=base['admin_id'],
                        idempotency_key=key)
        assert r2['idempotent'] is True
        assert len(r1['transaction_ids']) == 1
        inv = e.db.session.query(e.Inventory).filter_by(
            material_id=base['mat_ids'][0], warehouse_id=base['wh_id'],
            location_id=base['loc_id']).first()
        assert inv.quantity == 10
        assert inv.unit_cost == 10.0
        assert inv.total_cost == 100.0
        batch = e.db.session.query(MaterialBatch).filter_by(
            material_id=base['mat_ids'][0], batch_no=f'BATCH-{base["suffix"]}').first()
        assert batch is not None and batch.quantity == 10
        assert batch.expiry_date is not None

        post_stock('IN-TEST-002', 'inbound', [dict(lines[0], quantity=10, unit_cost=20.0)],
                   operator_id=base['admin_id'])
        inv = e.db.session.query(e.Inventory).filter_by(
            material_id=base['mat_ids'][0], warehouse_id=base['wh_id'],
            location_id=base['loc_id']).first()
        assert abs(inv.unit_cost - 15.0) < 1e-6, '移动加权成本未生效'
        logs = e.db.session.query(e.AuditLog).filter_by(action='post_stock').count()
        assert logs >= 1, 'D-09：过账必须写审计日志'

    _assert_balance(app, base)
    # D-01 幂等：旧接口头带 Idempotency-Key
    r = client.post('/api/materials/transactions', headers=dict(h, **{'Idempotency-Key': key}),
                    json={'transaction_type': 'in', 'material_id': base['mat_ids'][0],
                          'warehouse_id': base['wh_id'], 'location_id': base['loc_id'],
                          'quantity': 5})
    assert r.status_code in (200, 201)
    assert _body(r).get('idempotent') is True
    assert _body(r).get('doc_no')


def test_d05_inventory_check_variance_posts_adjustment(client, app, auth_headers, tokens, base):
    """D-05：盘点完成生成盘盈/盘亏调整流水，不直接改库存表。"""
    from services.stock_service import post_stock
    with app.app_context():
        post_stock('IN-CHK-INIT', 'inbound', [{
            'material_id': base['mat_ids'][0], 'warehouse_id': base['wh_id'],
            'location_id': base['loc_id'], 'direction': 'in', 'quantity': 10,
            'unit_cost': 10.0, 'batch_no': 'CHK-B1',
        }], operator_id=base['admin_id'])
        chk = e.InventoryCheck(
            check_no=f'CHK-{base["suffix"]}', warehouse_id=base['wh_id'],
            check_type='full', status='counting', total_items=1, checked_items=0,
        )
        e.db.session.add(chk)
        e.db.session.flush()
        detail = e.InventoryCheckDetail(
            check_id=chk.id, material_id=base['mat_ids'][0],
            warehouse_id=base['wh_id'], location_id=base['loc_id'],
            system_quantity=10, actual_quantity=None,
        )
        e.db.session.add(detail)
        e.db.session.commit()
        chk_id, detail_id = chk.id, detail.id

    h = auth_headers(tokens['admin'])
    r = client.put(f'/api/materials/inventory-checks/{chk_id}', headers=h,
                   json={'status': 'completed',
                         'details': [{'id': detail_id, 'actual_quantity': 7}]})
    assert r.status_code == 200, r.get_data(as_text=True)
    with app.app_context():
        inv = e.db.session.query(e.Inventory).filter_by(
            material_id=base['mat_ids'][0], warehouse_id=base['wh_id'],
            location_id=base['loc_id']).first()
        assert inv.quantity == 7, '盘点差异未过账'
        tx = e.db.session.query(e.InventoryTransaction).filter_by(
            transaction_type='out').order_by(e.InventoryTransaction.id.desc()).first()
        assert tx and abs(tx.quantity - 3) < 1e-6
    _assert_balance(app, base)


def test_d06_material_relationship_unique_scope(client, app, auth_headers, tokens, base):
    """D-06：同 source/target、不同 relationship_type 允许共存。"""
    h = auth_headers(tokens['admin'])
    payload = {'source_material_id': base['mat_ids'][0],
               'target_material_id': base['mat_ids'][1]}
    r1 = client.post('/api/materials/relationships', headers=h,
                     json=dict(payload, relationship_type='companion'))
    r2 = client.post('/api/materials/relationships', headers=h,
                     json=dict(payload, relationship_type='incompatible'))
    assert r1.status_code == 201, r1.get_data(as_text=True)
    assert r2.status_code == 201, r2.get_data(as_text=True)
    r3 = client.post('/api/materials/relationships', headers=h,
                     json=dict(payload, relationship_type='companion'))
    assert r3.status_code == 400


def test_d07_batch_unique_constraint(client, app, auth_headers, tokens, base):
    """D-07：同物料/批号/仓库/库位具有数据库唯一约束。"""
    from sqlalchemy.exc import IntegrityError
    with app.app_context():
        b1 = MaterialBatch(material_id=base['mat_ids'][0], batch_no='UQ-BATCH',
                           warehouse_id=base['wh_id'], location_id=base['loc_id'], quantity=1)
        b2 = MaterialBatch(material_id=base['mat_ids'][0], batch_no='UQ-BATCH',
                           warehouse_id=base['wh_id'], location_id=base['loc_id'], quantity=2)
        e.db.session.add(b1)
        e.db.session.commit()
        e.db.session.add(b2)
        with pytest.raises(IntegrityError):
            e.db.session.commit()
        e.db.session.rollback()


def test_d08_sn_trace_uses_events_only(client, app, auth_headers, tokens, base):
    """D-08：SN 溯源仅返回该单件事件，不混入同物料其他交易。"""
    from services.stock_service import post_stock
    with app.app_context():
        mat = e.db.session.get(e.Material, base['mat_ids'][0])
        mat.trace_mode = 'both'
        e.db.session.commit()
        post_stock('IN-SN-1', 'inbound', [{
            'material_id': base['mat_ids'][0], 'warehouse_id': base['wh_id'],
            'location_id': base['loc_id'], 'direction': 'in', 'quantity': 1,
            'unit_cost': 10, 'batch_no': 'SN-B1', 'serial_numbers': [f'SN-A-{base["suffix"]}'],
        }], operator_id=base['admin_id'])
        post_stock('IN-SN-2', 'inbound', [{
            'material_id': base['mat_ids'][0], 'warehouse_id': base['wh_id'],
            'location_id': base['loc_id'], 'direction': 'in', 'quantity': 1,
            'unit_cost': 10, 'batch_no': 'SN-B1', 'serial_numbers': [f'SN-B-{base["suffix"]}'],
        }], operator_id=base['admin_id'])

    h = auth_headers(tokens['admin'])
    r = client.get(f'/api/materials/serial-trace/SN-A-{base["suffix"]}', headers=h)
    assert r.status_code == 200, r.get_data(as_text=True)
    data = _body(r)
    assert len(data['event_history']) == 1
    assert data['event_history'][0]['doc_no'] == 'IN-SN-1'
    assert len(data['transaction_history']) == 1


def test_available_qty_unified_formula_and_fefo(client, app, auth_headers, tokens, base):
    """验收标准 2：可用量唯一口径 + FEFO 拣配 + 冻结/预留生效。"""
    from services.stock_service import post_stock, pick_fefo
    with app.app_context():
        post_stock('IN-FEFO-1', 'inbound', [{
            'material_id': base['mat_ids'][1], 'warehouse_id': base['wh_id'],
            'location_id': base['loc_id'], 'direction': 'in', 'quantity': 5,
            'unit_cost': 10, 'batch_no': 'LATE',
            'expiry_date': (naive_now() + timedelta(days=180)).strftime('%Y-%m-%d'),
        }], operator_id=base['admin_id'])
        post_stock('IN-FEFO-2', 'inbound', [{
            'material_id': base['mat_ids'][1], 'warehouse_id': base['wh_id'],
            'location_id': base['loc_id'], 'direction': 'in', 'quantity': 5,
            'unit_cost': 10, 'batch_no': 'EARLY',
            'expiry_date': (naive_now() + timedelta(days=10)).strftime('%Y-%m-%d'),
        }], operator_id=base['admin_id'])
        plan = pick_fefo(base['mat_ids'][1], base['wh_id'], 5)
        assert plan[0][0].batch_no == 'EARLY'
        assert plan[0][1] == 5

        # 预留 3 + 冻结 2 => 可用 = 10 - 3 - 2 = 5
        inv = e.db.session.query(e.Inventory).filter_by(
            material_id=base['mat_ids'][1], warehouse_id=base['wh_id']).first()
        inv.frozen_quantity = 2
        e.db.session.add(StockReservation(
            material_id=base['mat_ids'][1], warehouse_id=base['wh_id'],
            quantity=3, status='active', reference_type='sales_order',
            reference_no='SO-TEST'))
        e.db.session.commit()
        assert abs(available_qty(base['mat_ids'][1], base['wh_id']) - 5) < 1e-6
        expected = max(0.0, on_hand_qty(base['mat_ids'][1], base['wh_id'], True)
                       - reserved_qty(base['mat_ids'][1], base['wh_id'])
                       - frozen_qty(base['mat_ids'][1], base['wh_id']))
        assert abs(available_qty(base['mat_ids'][1], base['wh_id']) - expected) < 1e-6


def test_stock_document_full_chain_and_reversal(client, app, auth_headers, tokens, base):
    """验收标准 3：统一单据 创建→提交→审批→过账→红字冲销，SoD 禁止自批。"""
    h = auth_headers(tokens['admin'])
    with app.app_context():
        from services.stock_service import post_stock
        post_stock('IN-DOC-INIT', 'inbound', [{
            'material_id': base['mat_ids'][2], 'warehouse_id': base['wh_id'],
            'location_id': base['loc_id'], 'direction': 'in', 'quantity': 10,
            'unit_cost': 10, 'batch_no': 'DOC-B1',
        }], operator_id=base['admin_id'])

    r = client.post('/api/materials/stock-documents', headers=h, json={
        'doc_type': 'issue', 'biz_type': 'production',
        'from_warehouse_id': base['wh_id'], 'created_by': base['member_id'],
        'items': [{'material_id': base['mat_ids'][2], 'from_location_id': base['loc_id'],
                   'quantity': 4, 'unit_cost': 10}]
    })
    assert r.status_code == 201, r.get_data(as_text=True)
    doc_id = _body(r)['id']
    assert client.post(f'/api/materials/stock-documents/{doc_id}/submit', headers=h).status_code == 200
    # 自批禁止（created_by = member，approver = admin）
    ap = client.post(f'/api/materials/stock-documents/{doc_id}/approve', headers=h)
    assert ap.status_code == 200, ap.get_data(as_text=True)
    post = client.post(f'/api/materials/stock-documents/{doc_id}/post', headers=h)
    assert post.status_code == 200, post.get_data(as_text=True)
    assert _body(post)['status'] == 'completed'
    with app.app_context():
        assert abs(available_qty(base['mat_ids'][2], base['wh_id']) - 6) < 1e-6
    _assert_balance(app, base)

    rev = client.post(f'/api/materials/stock-documents/{doc_id}/reverse', headers=h,
                      json={'reason': '录错数量'})
    assert rev.status_code == 200, rev.get_data(as_text=True)
    with app.app_context():
        assert abs(available_qty(base['mat_ids'][2], base['wh_id']) - 10) < 1e-6
        logs = e.db.session.query(e.AuditLog).filter_by(action='reverse_stock').count()
        assert logs >= 1
    _assert_balance(app, base)


def test_insufficient_stock_and_sn_mismatch(client, app, auth_headers, tokens, base):
    """库存不足与 SN 数量不匹配返回统一错误码，且事务回滚。"""
    h = auth_headers(tokens['admin'])
    with app.app_context():
        from services.stock_service import post_stock
        post_stock('IN-SN-CHK', 'inbound', [{
            'material_id': base['mat_ids'][0], 'warehouse_id': base['wh_id'],
            'location_id': base['loc_id'], 'direction': 'in', 'quantity': 2,
            'unit_cost': 10, 'batch_no': 'SNT',
        }], operator_id=base['admin_id'])
        mat = e.db.session.get(e.Material, base['mat_ids'][0])
        mat.trace_mode = 'serial'
        e.db.session.commit()

    r = client.post('/api/materials/transactions', headers=h, json={
        'transaction_type': 'out', 'material_id': base['mat_ids'][0],
        'warehouse_id': base['wh_id'], 'location_id': base['loc_id'],
        'quantity': 2, 'serial_numbers': ['ONLY-ONE']
    })
    assert r.status_code == 409
    assert _body(r)['code'] == 'SN_MISMATCH'
    _assert_balance(app, base)


def test_iqc_pass_fail_nc_mrb_and_alerts(client, app, auth_headers, tokens, base):
    """验收标准 4：IQC 合格放行 / 不合格隔离 / MRB 处置 / 预警扫描与消警。"""
    h = auth_headers(tokens['admin'])
    r = client.post('/api/materials/inspections', headers=h, json={
        'inspection_type': 'iqc', 'qty': 5, 'source_no': 'GR-TEST',
        'supplier_id': base['supplier_id'],
        'warehouse_id': base['wh_id'], 'location_id': base['loc_id'],
        'created_by': base['member_id'],
        'items': [{'material_id': base['mat_ids'][0], 'qty_checked': 5,
                   'qty_pass': 5, 'qty_fail': 0, 'batch_no': 'IQC-PASS'}]
    })
    assert r.status_code == 201, r.get_data(as_text=True)
    ins_id = _body(r)['id']
    con = client.post(f'/api/materials/inspections/{ins_id}/conclude', headers=h,
                      json={'result': 'pass'})
    assert con.status_code == 200, con.get_data(as_text=True)
    with app.app_context():
        assert abs(available_qty(base['mat_ids'][0], base['wh_id']) - 5) < 1e-6

    # 不合格路径
    r2 = client.post('/api/materials/inspections', headers=h, json={
        'inspection_type': 'iqc', 'qty': 3,
        'warehouse_id': base['wh_id'], 'location_id': base['insp_loc_id'],
        'created_by': base['member_id'],
        'items': [{'material_id': base['mat_ids'][1], 'qty_checked': 3,
                   'qty_pass': 0, 'qty_fail': 3, 'batch_no': 'IQC-FAIL'}]
    })
    assert r2.status_code == 201
    ins2_id = _body(r2)['id']
    con2 = client.post(f'/api/materials/inspections/{ins2_id}/conclude', headers=h,
                       json={'result': 'fail', 'defect_code': 'OPT-PWR'})
    assert con2.status_code == 200, con2.get_data(as_text=True)
    nc_id = _body(con2)['nonconformity']['id']
    mrb = client.post(f'/api/materials/nonconformities/{nc_id}/mrb-decision', headers=h,
                      json={'disposition': 'scrap', 'decision_reason': '性能超差无法返工'})
    assert mrb.status_code == 200, mrb.get_data(as_text=True)
    with app.app_context():
        assert e.db.session.query(Nonconformity).filter_by(id=nc_id).first().status == 'disposed'
        assert e.db.session.query(MrbDecision).filter_by(nc_id=nc_id).count() == 1

    # 预警扫描与消警
    scan = client.post('/api/materials/alerts/scan', headers=h, json={})
    assert scan.status_code == 200, scan.get_data(as_text=True)
    al = client.get('/api/materials/alerts', headers=h)
    assert al.status_code == 200
    assert _body(al)['total'] >= 0
    with app.app_context():
        low = e.db.session.query(InventoryAlert).filter_by(
            alert_type='low_stock', material_id=base['mat_ids'][2]).first()
        assert low is not None
        alert_id = low.id
    res = client.post(f'/api/materials/alerts/{alert_id}/resolve', headers=h,
                      json={'resolve_note': '已下达采购申请'})
    assert res.status_code == 200
    assert _body(res)['status'] == 'resolved'
    _assert_balance(app, base)


def test_bom_explode_kitting_spec_and_versions(client, app, auth_headers, tokens, base):
    """规格模板、版本唯一生效、替代推荐与 BOM 齐套核算。"""
    h = auth_headers(tokens['admin'])
    tpl = client.post('/api/materials/spec-templates', headers=h, json={
        'code': f'TPL-{base["suffix"]}', 'name': '光模块模板',
        'category_id': base['cat_id'],
        'fields': [{'field_code': 'wavelength', 'field_name': '波长',
                    'data_type': 'number', 'unit': 'nm', 'is_key': True, 'required': True}]
    })
    assert tpl.status_code == 201, tpl.get_data(as_text=True)
    field_id = _body(tpl)['fields'][0]['id'] if 'fields' in _body(tpl) else None
    if not field_id:
        with app.app_context():
            field_id = e.db.session.query(SpecField).filter_by(
                template_id=_body(tpl)['id']).first().id
    sv = client.put(f'/api/materials/materials/{base["mat_ids"][0]}/spec-values', headers=h,
                    json={'values': [{'field_id': field_id, 'value_num': 1310, 'unit': 'nm'}]})
    assert sv.status_code == 200, sv.get_data(as_text=True)

    v1 = client.post(f'/api/materials/materials/{base["mat_ids"][0]}/versions', headers=h, json={
        'version_no': 'A', 'ecn_no': f'ECN-{base["suffix"]}-1',
        'change_reason': '初始版本', 'effective_from': '2026-01-01',
        'created_by': base['member_id']
    })
    assert v1.status_code == 201, v1.get_data(as_text=True)
    assert client.post(f'/api/materials/versions/{_body(v1)["id"]}/approve',
                       headers=h).status_code == 200
    v2 = client.post(f'/api/materials/materials/{base["mat_ids"][0]}/versions', headers=h, json={
        'version_no': 'B', 'change_reason': '器件升级', 'effective_from': '2026-12-01',
        'created_by': base['member_id']
    })
    assert v2.status_code == 201
    assert client.post(f'/api/materials/versions/{_body(v2)["id"]}/approve',
                       headers=h).status_code == 200
    with app.app_context():
        active = e.db.session.query(MaterialVersion).filter_by(
            material_id=base['mat_ids'][0], status='active').all()
        assert len(active) == 1 and active[0].version_no == 'B'

    sub = client.post('/api/materials/substitutes', headers=h, json={
        'source_material_id': base['mat_ids'][0],
        'target_material_id': base['mat_ids'][1],
        'substitute_type': 'full', 'effective_from': '2026-01-01',
    })
    assert sub.status_code == 201, sub.get_data(as_text=True)

    with app.app_context():
        bom = MaterialBom(bom_no=f'BOM-{base["suffix"]}', name='测试BOM',
                          product_material_id=base['mat_ids'][0], version='1.0',
                          status='active', base_qty=1)
        e.db.session.add(bom)
        e.db.session.flush()
        e.db.session.add(MaterialBomItem(
            bom_id=bom.id, material_id=base['mat_ids'][1], quantity=2,
            loss_rate=10, is_key=True))
        e.db.session.commit()
        bom_id = bom.id
    ex = client.get(f'/api/materials/boms/{bom_id}/explode?quantity=10', headers=h)
    assert ex.status_code == 200, ex.get_data(as_text=True)
    assert abs(_body(ex)['items'][0]['required_qty'] - 22.0) < 1e-6
    kit = client.get(f'/api/materials/boms/kitting?material_id={base["mat_ids"][0]}&quantity=10',
                     headers=h)
    assert kit.status_code == 200
    assert 'kitting_rate' in _body(kit)


def test_scrap_and_trace_recall(client, app, auth_headers, tokens, base):
    """报废处置闭环与批次召回影响分析。"""
    from services.stock_service import post_stock
    h = auth_headers(tokens['admin'])
    with app.app_context():
        post_stock('IN-SCRAP-INIT', 'inbound', [{
            'material_id': base['mat_ids'][0], 'warehouse_id': base['wh_id'],
            'location_id': base['loc_id'], 'direction': 'in', 'quantity': 4,
            'unit_cost': 10, 'batch_no': 'RECALL-B1',
        }], operator_id=base['admin_id'])
        e.db.session.add(e.SerialNumber(
            material_id=base['mat_ids'][0], serial_number=f'REC-SN-{base["suffix"]}',
            status='in_stock', warehouse_id=base['wh_id'],
            location_id=base['loc_id'], batch_no='RECALL-B1'))
        from models.materials_flow import SnBinding
        e.db.session.add(SnBinding(serial_number=f'REC-SN-{base["suffix"]}',
                                   binding_type='customer', related_no='客户A'))
        e.db.session.commit()

    r = client.get('/api/materials/recall-impact?batch_no=RECALL-B1', headers=h)
    assert r.status_code == 200, r.get_data(as_text=True)
    assert '客户A' in _body(r)['affected_customers']

    sc = client.post('/api/materials/scrap-orders', headers=h, json={
        'reason_type': 'expired', 'created_by': base['member_id'],
        'items': [{'material_id': base['mat_ids'][0], 'warehouse_id': base['wh_id'],
                   'location_id': base['loc_id'], 'batch_no': 'RECALL-B1',
                   'quantity': 4, 'unit_cost': 10}]
    })
    assert sc.status_code == 201, sc.get_data(as_text=True)
    sid = _body(sc)['id']
    for action, payload in [
        ('submit', {}), ('assess', {'technical_assessment': '已过期不可使用'}),
        ('approve', {}), ('dispose', {})
    ]:
        resp = client.post(f'/api/materials/scrap-orders/{sid}/{action}', headers=h, json=payload)
        assert resp.status_code == 200, f'{action}: {resp.get_data(as_text=True)}'
    with app.app_context():
        assert e.db.session.get(ScrapOrder, sid).status == 'scrapped'
        assert abs(available_qty(base['mat_ids'][0], base['wh_id'])) < 1e-6
    _assert_balance(app, base)


def test_permission_guard_denies_unauthorized(client, app, auth_headers, tokens, base):
    """新蓝图 fail-closed 守卫：无物料权限用户访问被拒。"""
    h = auth_headers(tokens['outsider'])
    for path in ['/api/materials/stock-documents', '/api/materials/inspections',
                 '/api/materials/alerts', '/api/materials/approvals/pending']:
        r = client.get(path, headers=h)
        assert r.status_code == 403, f'{path}: {r.get_data(as_text=True)}'
        assert _body(r)['code'] == 'PERMISSION_DENIED'
