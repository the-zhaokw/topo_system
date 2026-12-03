import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import enhanced_app as e

e.init_extensions(e.app)
e.register_api_blueprints()
e.init_db()

client = e.app.test_client()
token = client.post('/api/auth/login', json={
    'username': 'admin', 'password': 'admin123'}).get_json()['data']['access_token']
headers = {'Authorization': f'Bearer {token}'}


def call(method, path, data=None, expect=400):
    resp = getattr(client, method)(path, json=data, headers=headers)
    body = resp.get_json()
    assert resp.status_code < expect, f'{method} {path}: {resp.status_code} {body}'
    return body


def check(condition, message):
    assert condition, message
    print('  OK -', message)


call('post', '/api/materials/units', {'code': 'KG', 'name': '千克'})
call('post', '/api/materials/units', {'code': 'G', 'name': '克'})
supplier = call('post', '/api/materials/suppliers', {'code': 'SUP1', 'name': '供应商甲'})
category = call('post', '/api/materials/categories', {'code': 'CAT1', 'name': '原料'})
material = call('post', '/api/materials/', {
    'material_code': 'M001', 'name': '测试物料', 'unit': '件',
    'category_id': category['id'], 'unit_cost': 12.5})
warehouse = call('post', '/api/materials/warehouses', {'code': 'WH1', 'name': '主仓库'})
location = call('post', '/api/materials/locations', {
    'warehouse_id': warehouse['id'], 'code': 'A01', 'name': 'A-01'})

req = call('post', '/api/materials/requisitions', {
    'title': '生产备料', 'items': [
        {'material_id': material['id'], 'quantity': 10, 'unit_price': 12.5}]})
check(abs(req['total_amount'] - 125) < 0.01, '采购申请金额 = 数量 × 单价')
call('post', f"/api/materials/requisitions/{req['id']}/submit")
call('post', f"/api/materials/requisitions/{req['id']}/approve")

po = call('post', '/api/materials/purchase-orders', {
    'supplier_id': supplier['id'], 'requisition_id': req['id']})
call('post', f"/api/materials/purchase-orders/{po['id']}/submit")
call('post', f"/api/materials/purchase-orders/{po['id']}/approve")

for qty in (6, 4):
    receipt = call('post', f"/api/materials/purchase-orders/{po['id']}/receive", {
        'warehouse_id': warehouse['id'],
        'items': [{'order_item_id': po['items'][0]['id'], 'quantity': qty,
                   'location_id': location['id'], 'batch_no': 'B001', 'unit_cost': 12.5}]})
    check(abs(receipt['total_amount'] - qty * 12.5) < 0.01, f'收货 {qty} 件金额准确')
po_detail = call('get', f"/api/materials/purchase-orders/{po['id']}")
check(len(po_detail['receipts']) == 2, '多次收货生成两张收货单')
check(po_detail['status'] == 'received', '全部收货后订单状态为 received')

stock = call('get', f"/api/materials/inventory?material_id={material['id']}")['inventory'][0]
check(abs(stock['quantity'] - 10) < 0.001, '库存数量 = 两次收货合计 10')
check(abs(receipt['items'][0]['unit_cost'] - 12.5) < 0.001, '收货成本记录准确')
batches = call('get', f"/api/materials/batches?material_id={material['id']}")['items']
check(len(batches) == 1 and abs(batches[0]['quantity'] - 10) < 0.001, '相同批次合并而非重复建批')

so = call('post', '/api/materials/sales-orders', {
    'customer': '客户甲', 'warehouse_id': warehouse['id'],
    'items': [{'material_id': material['id'], 'quantity': 3, 'unit_price': 20}]})
call('post', f"/api/materials/sales-orders/{so['id']}/submit")
call('post', f"/api/materials/sales-orders/{so['id']}/approve")
reservations = call('get', '/api/materials/reservations?status=active')['items']
check(len(reservations) == 1 and abs(reservations[0]['quantity'] - 3) < 0.001,
      '审批销售订单自动创建 3 件预留')
stock = call('get', f"/api/materials/inventory?material_id={material['id']}")['inventory'][0]
check(abs(stock['locked_quantity'] - 3) < 0.001, '预留已锁定 3 件库存')
check(abs(stock['available_quantity'] - 7) < 0.001, '可用库存 = 10 - 3 = 7')

ship = call('post', f"/api/materials/sales-orders/{so['id']}/ship", {
    'items': [{'order_item_id': so['items'][0]['id'], 'quantity': 3,
               'location_id': location['id'], 'batch_no': 'B001'}]})
check(abs(ship['total_amount'] - 60) < 0.01, '发货单金额按销售价计算')
check(ship['items'][0]['unit_cost'] > 0, '发货成本取库存移动平均成本')
check(len(call('get', '/api/materials/reservations?status=active')['items']) == 0,
      '发货后预留自动释放')
stock = call('get', f"/api/materials/inventory?material_id={material['id']}")['inventory'][0]
check(abs(stock['quantity'] - 7) < 0.001 and abs(stock['available_quantity'] - 7) < 0.001,
      '发货后库存与可用量均为 7')
batches = call('get', f"/api/materials/batches?material_id={material['id']}")['items']
check(abs(batches[0]['quantity'] - 7) < 0.001, '出库同步扣减批次数量')

dash = call('get', '/api/materials/erp/dashboard')
months = [item['month'] for item in dash['trend']]
check(len(months) == 6 and len(set(months)) == 6, '趋势图返回 6 个不重复自然月')
check(abs(dash['kpi']['month_purchase'] - 125) < 0.01, '本月采购额按收货金额统计')
check(abs(dash['kpi']['month_sales'] - 60) < 0.01, '本月销售额按发货金额统计')

procurement = call('get', '/api/materials/erp/reports/procurement')['rows'][0]
check(procurement['orders'] == 1, '多次收货不重复统计采购订单数')
check(abs(procurement['amount'] - 125) < 0.01, '采购报表收货金额准确')
sales = call('get', '/api/materials/erp/reports/sales')['rows'][0]
check(sales['orders'] == 1 and abs(sales['amount'] - 60) < 0.01, '销售报表准确')
abc = call('get', '/api/materials/erp/reports/abc')['rows'][0]
check(abc['grade'] == 'A', 'ABC 单一高价值物料归入 A 类')
aging = call('get', '/api/materials/erp/reports/aging')['rows']
check(abs(sum(r['quantity'] for r in aging) - 7) < 0.001, 'FIFO 账龄合计等于当前库存 7')

call('post', '/api/materials/reservations', {
    'material_id': material['id'], 'warehouse_id': warehouse['id'], 'quantity': 2,
    'reference_no': 'MANUAL'})
stock = call('get', f"/api/materials/inventory?material_id={material['id']}")['inventory'][0]
check(abs(stock['available_quantity'] - 5) < 0.001, '人工预留同步扣减可用库存')
call('post', '/api/materials/reservations/2/release')
stock = call('get', f"/api/materials/inventory?material_id={material['id']}")['inventory'][0]
check(abs(stock['available_quantity'] - 7) < 0.001, '释放预留后可用库存恢复')

check_doc = call('post', '/api/materials/inventory-checks', {
    'warehouse_id': warehouse['id'], 'check_type': 'full', 'check_date': '2026-12-03'})
check_message = check_doc
detail = call('get', f"/api/materials/inventory-checks/{check_message['check_id']}")
call('put', f"/api/materials/inventory-checks/{check_message['check_id']}", {
    'status': 'completed', 'details': [
        {'id': detail['details'][0]['id'], 'actual_quantity': 7, 'reason': '正常'}]})
detail = call('get', f"/api/materials/inventory-checks/{check_message['check_id']}")
check(detail['check']['checked_items'] == 1, '盘点已盘项数准确')
check(detail['details'][0]['difference'] == 0, '盘点差异计算准确')

print('ALL DATA ACCURACY CHECKS PASSED')
