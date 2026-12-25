# -*- coding: utf-8 -*-
"""采购部分收货与盘点完整性回归，所有数据仅写入测试库。"""
from datetime import datetime
import uuid


def _create_stock_base(app, seed):
    import enhanced_app as e
    from models.materials_erp import Supplier, PurchaseOrder, PurchaseOrderItem

    suffix = uuid.uuid4().hex[:10]
    material = e.Material(code=f'PYTEST-MAT-{suffix}', name='测试物料', unit='个', unit_cost=10)
    warehouse = e.Warehouse(code=f'PYTEST-WH-{suffix}', name='测试仓库', status='active')
    e.db.session.add_all([material, warehouse])
    e.db.session.flush()
    location = e.Location(code=f'PYTEST-LOC-{suffix}', name='测试库位',
                          warehouse_id=warehouse.id, status='active')
    supplier = Supplier(code=f'PYTEST-SUP-{suffix}', name='测试供应商', status='active')
    e.db.session.add_all([location, supplier])
    e.db.session.flush()
    order = PurchaseOrder(
        po_no=f'PYTEST-PO-{suffix}', supplier_id=supplier.id,
        status='approved', total_amount=100, created_by=seed['admin_id'])
    e.db.session.add(order)
    e.db.session.flush()
    item = PurchaseOrderItem(
        order_id=order.id, material_id=material.id, quantity=10,
        received_quantity=0, unit_price=10, amount=100)
    e.db.session.add(item)
    check = e.InventoryCheck(
        check_no=f'PYTEST-CHK-{suffix}', check_number=f'PYTEST-CHK-{suffix}',
        warehouse_id=warehouse.id, check_type='full', status='counting',
        total_items=2, checked_items=0, check_date=datetime(2026, 12, 17))
    e.db.session.add(check)
    e.db.session.flush()
    details = [
        e.InventoryCheckDetail(check_id=check.id, material_id=material.id,
                               warehouse_id=warehouse.id, location_id=location.id,
                               system_quantity=5, actual_quantity=None),
        e.InventoryCheckDetail(check_id=check.id, material_id=material.id,
                               warehouse_id=warehouse.id, location_id=location.id,
                               system_quantity=3, actual_quantity=None),
    ]
    e.db.session.add_all(details)
    e.db.session.commit()
    return order.id, item.id, warehouse.id, location.id, check.id, [d.id for d in details]


def test_partial_receive_uses_submitted_quantity(client, tokens, auth_headers, seed, app):
    import enhanced_app as e
    from models.materials_erp import PurchaseOrderItem

    with app.app_context():
        order_id, item_id, warehouse_id, location_id, _, _ = _create_stock_base(app, seed)

    headers = auth_headers(tokens['admin'])
    response = client.post(f'/api/materials/purchase-orders/{order_id}/receive',
                           headers=headers, json={
        'warehouse_id': warehouse_id,
        'items': [{
            'order_item_id': item_id,
            'quantity': 3,
            'ordered_quantity': 10,
            'location_id': location_id,
            'batch_no': 'PYTEST-BATCH'
        }]
    })
    assert response.status_code in (200, 201), response.get_data(as_text=True)
    with app.app_context():
        item = e.db.session.get(PurchaseOrderItem, item_id)
        assert item.received_quantity == 3
        inventory = e.Inventory.query.filter_by(
            material_id=item.material_id, warehouse_id=warehouse_id,
            location_id=location_id).first()
        assert inventory.quantity == 3


def test_inventory_check_cannot_complete_with_uncounted_rows(client, tokens, auth_headers, seed, app):
    with app.app_context():
        *_, check_id, detail_ids = _create_stock_base(app, seed)

    headers = auth_headers(tokens['admin'])
    incomplete = client.put(f'/api/materials/inventory-checks/{check_id}',
                            headers=headers, json={
        'status': 'completed',
        'details': [{'id': detail_ids[0], 'actual_quantity': 0}]
    })
    assert incomplete.status_code == 400
    assert '未录入' in incomplete.get_json()['error']

    # 实盘 0 是有效盘点值，重复保存也只能计一项。
    first = client.put(f'/api/materials/inventory-checks/{check_id}', headers=headers, json={
        'status': 'counting', 'details': [{'id': detail_ids[0], 'actual_quantity': 0}]})
    assert first.status_code == 200
    second = client.put(f'/api/materials/inventory-checks/{check_id}', headers=headers, json={
        'status': 'counting', 'details': [{'id': detail_ids[0], 'actual_quantity': 0}]})
    assert second.status_code == 200

    with app.app_context():
        import enhanced_app as en
        check = en.InventoryCheck.query.get(check_id)
        assert check.checked_items == 1

    completed = client.put(f'/api/materials/inventory-checks/{check_id}', headers=headers, json={
        'status': 'completed',
        'details': [{'id': detail_ids[1], 'actual_quantity': 2}]
    })
    assert completed.status_code == 200, completed.get_data(as_text=True)
