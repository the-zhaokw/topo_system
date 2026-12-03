import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import enhanced_app as e

e.init_extensions(e.app)
e.register_api_blueprints()
e.init_db()

client = e.app.test_client()
login = client.post('/api/auth/login', json={'username': 'admin', 'password': 'admin123'})
print('login:', login.status_code)
token = login.get_json()['data']['access_token']
headers = {'Authorization': f'Bearer {token}'}


def call(method, path, data=None):
    resp = getattr(client, method)(path, json=data, headers=headers)
    try:
        body = resp.get_json()
    except Exception:
        body = resp.data[:200]
    print(f'{method.upper():6} {path:60} {resp.status_code} {str(body)[:160]}')
    assert resp.status_code < 400, f'{path} failed: {body}'
    return body


call('get', '/api/materials/erp/dashboard')
call('post', '/api/materials/units', {'code': 'SMOKE-KG', 'name': '千克', 'symbol': 'kg', 'is_base': True})
call('post', '/api/materials/units', {'code': 'SMOKE-G', 'name': '克', 'symbol': 'g'})
call('post', '/api/materials/suppliers', {'code': 'SUP-SMOKE', 'name': '测试供应商', 'contact': '张三'})
category = call('post', '/api/materials/categories', {'code': 'CAT-SMOKE', 'name': '测试分类'})
material = call('post', '/api/materials/', {'material_code': 'MAT-SMOKE', 'name': '测试物料', 'unit': '件', 'category_id': category['id'], 'unit_cost': 12.5})
warehouse = call('post', '/api/materials/warehouses', {'code': 'WH-SMOKE', 'name': '测试仓库'})
location = call('post', '/api/materials/locations', {'warehouse_id': warehouse['id'], 'code': 'LOC-SMOKE', 'name': 'A-01'})

supplier = call('get', '/api/materials/suppliers?keyword=SUP-SMOKE')[0]
unit = call('get', '/api/materials/units?keyword=SMOKE-KG')[0]
gram = [u for u in call('get', '/api/materials/units') if u['code'] == 'SMOKE-G'][0]
call('post', '/api/materials/unit-conversions', {'from_unit_id': gram['id'], 'to_unit_id': unit['id'], 'factor': 0.001})

req = call('post', '/api/materials/requisitions', {
    'title': '测试采购申请', 'department': '生产部',
    'items': [{'material_id': material['id'], 'quantity': 10, 'unit_price': 12.5}],
})
call('post', f"/api/materials/requisitions/{req['id']}/submit")
call('post', f"/api/materials/requisitions/{req['id']}/approve")

po = call('post', '/api/materials/purchase-orders', {'supplier_id': supplier['id'], 'requisition_id': req['id']})
call('post', f"/api/materials/purchase-orders/{po['id']}/submit")
call('post', f"/api/materials/purchase-orders/{po['id']}/approve")
call('post', f"/api/materials/purchase-orders/{po['id']}/receive", {
    'warehouse_id': warehouse['id'],
    'items': [{'order_item_id': po['items'][0]['id'], 'quantity': 10,
               'location_id': location['id'], 'batch_no': 'B-SMOKE', 'unit_cost': 12.5}],
})

so = call('post', '/api/materials/sales-orders', {
    'customer': '测试客户', 'warehouse_id': warehouse['id'],
    'items': [{'material_id': material['id'], 'quantity': 3, 'unit_price': 20}],
})
call('post', f"/api/materials/sales-orders/{so['id']}/submit")
call('post', f"/api/materials/sales-orders/{so['id']}/approve")
call('post', f"/api/materials/sales-orders/{so['id']}/ship", {
    'items': [{'order_item_id': so['items'][0]['id'], 'quantity': 3,
               'location_id': location['id'], 'batch_no': 'B-SMOKE'}],
})

call('get', '/api/materials/inventory?material_id=%s' % material['id'])
call('post', '/api/materials/batches', {'material_id': material['id'], 'batch_no': 'MAN-BATCH', 'quantity': 5})
call('post', '/api/materials/reservations', {'material_id': material['id'], 'quantity': 2, 'reference_no': 'TEST'})
call('post', '/api/materials/boms', {'name': '测试BOM', 'product_material_id': material['id'],
      'items': [{'material_id': material['id'], 'quantity': 2, 'unit': '件', 'loss_rate': 1}]})
for report in ('procurement', 'sales', 'abc', 'aging'):
    call('get', f'/api/materials/erp/reports/{report}')

check = call('post', '/api/materials/inventory-checks', {
    'warehouse_id': warehouse['id'], 'check_type': 'full', 'check_date': '2026-12-03'})
detail = call('get', f"/api/materials/inventory-checks/{check['check_id']}")
if detail.get('details'):
    call('put', f"/api/materials/inventory-checks/{check['check_id']}", {
        'status': 'counting',
        'details': [{'id': detail['details'][0]['id'], 'actual_quantity': 7, 'reason': '测试差异'}],
    })
print('SMOKE TEST OK')
