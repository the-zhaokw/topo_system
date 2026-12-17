"""
ERP 物料管理扩展 API
====================
基于现有物料主数据与库存模块，提供：
供应商 / 计量单位 / 采购申请 / 采购订单 / 采购收货 /
销售订单 / 销售发货 / 批次 / 库存预留 / BOM / ERP 工作台与报表。

所有接口挂在 /api/materials 下，复用物料模块的细分权限码。
"""

from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP

from flask import Blueprint, request
from flask_restful import Api, Resource
from flask_jwt_extended import get_jwt_identity
from sqlalchemy import distinct, func

from config.extensions import db
from utils.time_utils import now_china, naive_now, parse_iso_date
from models.materials_erp import (
    MeasurementUnit, UnitConversion, Supplier, SupplierMaterial,
    PurchaseRequisition, PurchaseRequisitionItem, PurchaseOrder, PurchaseOrderItem,
    GoodsReceipt, GoodsReceiptItem, SalesOrder, SalesOrderItem,
    DeliveryNote, DeliveryNoteItem, MaterialBatch, StockReservation,
    MaterialBom, MaterialBomItem,
)
from api.materials import require_material_perm


materials_erp_bp = Blueprint('materials_erp', __name__, url_prefix='/materials')
materials_erp_api = Api(materials_erp_bp)

READ = 'material:view'
MASTER_WRITE = 'material:category_manage'
DOC_CREATE = 'material:create'
DOC_EDIT = 'material:edit'
DOC_DELETE = 'material:delete'
STOCK_WRITE = 'material:inventory_edit'
REPORT = 'material:view_reports'


# ---------------------------------------------------------------------------
# 通用工具
# ---------------------------------------------------------------------------
def _date(value):
    if not value:
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    text = str(value).strip().replace('Z', '')
    for fmt in ('%Y-%m-%dT%H:%M:%S.%f', '%Y-%m-%dT%H:%M:%S',
                '%Y-%m-%d %H:%M:%S', '%Y-%m-%d'):
        try:
            return datetime.strptime(text[:26], fmt)
        except ValueError:
            continue
    try:
        return parse_iso_date(text)
    except ValueError:
        return None


def _num(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _money(value):
    return float(Decimal(str(value or 0)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


def _qty(value, default=0.0):
    """数量按三位小数归一，避免浮点累加误差。"""
    try:
        return float(Decimal(str(value if value not in (None, '') else default))
                     .quantize(Decimal('0.001'), rounding=ROUND_HALF_UP))
    except (TypeError, ValueError, ArithmeticError):
        return default


def _price(value, default=0.0):
    """单价按四位小数归一，保留成本精度。"""
    try:
        return float(Decimal(str(value if value not in (None, '') else default))
                     .quantize(Decimal('0.0001'), rounding=ROUND_HALF_UP))
    except (TypeError, ValueError, ArithmeticError):
        return default


def _month_start(dt, offset=0):
    total = dt.year * 12 + dt.month - 1 + offset
    year, month = divmod(total, 12)
    return datetime(year, month + 1, 1)


def _user_id():
    try:
        return int(get_jwt_identity())
    except (TypeError, ValueError):
        return None


def _next_no(model, column, prefix):
    """按当日已有单号的最大流水递增，避免删除单据后单号重复。"""
    today = now_china().strftime('%Y%m%d')
    like = f'{prefix}-{today}-%'
    values = db.session.query(column).filter(column.like(like)).all()
    latest = 0
    for (value,) in values:
        suffix = str(value or '').rsplit('-', 1)[-1]
        if suffix.isdigit():
            latest = max(latest, int(suffix))
    return f'{prefix}-{today}-{latest + 1:04d}'


def _page_args():
    try:
        page = max(1, int(request.args.get('page', 1)))
    except (TypeError, ValueError):
        page = 1
    try:
        per_page = min(200, max(1, int(request.args.get('per_page', 20))))
    except (TypeError, ValueError):
        per_page = 20
    return page, per_page


def _paged(query, serializer, page=None, per_page=None):
    page = page or _page_args()[0]
    per_page = per_page or _page_args()[1]
    total = query.count()
    rows = query.offset((page - 1) * per_page).limit(per_page).all()
    return {
        'items': [serializer(row) for row in rows],
        'total': total, 'page': page, 'per_page': per_page,
    }


def _bool_filter(query, column, value):
    if value not in (None, '', 'all'):
        query = query.filter(column == value)
    return query


def _reserved_qty(material_id, warehouse_id=None):
    """当前有效预留量（按物料 + 仓库汇总）。"""
    query = db.session.query(func.coalesce(func.sum(StockReservation.quantity), 0)).filter(
        StockReservation.material_id == material_id,
        StockReservation.status == 'active',
    )
    if warehouse_id:
        query = query.filter(StockReservation.warehouse_id == warehouse_id)
    return _num(query.scalar())


def _refresh_available(material_id, warehouse_id=None):
    """按库存余额和实际预留重算可用量/锁定量。"""
    from enhanced_app import Inventory

    query = db.session.query(Inventory).filter(Inventory.material_id == material_id)
    if warehouse_id:
        query = query.filter(Inventory.warehouse_id == warehouse_id)
    reserved = _reserved_qty(material_id, warehouse_id)
    rows = query.all()
    total_qty = sum(_num(r.quantity) for r in rows)
    allocated = 0.0
    for row in rows:
        qty = _num(row.quantity)
        locked = min(max(0.0, qty), max(0.0, reserved - allocated)) if total_qty else 0.0
        allocated += locked
        row.locked_quantity = _qty(locked)
        row.available_quantity = _qty(max(0.0, qty - locked))
    return rows


def _current_cost(material_id, warehouse_id, location_id, fallback=0.0):
    from enhanced_app import Inventory

    inventory = db.session.query(Inventory).filter_by(
        material_id=material_id, warehouse_id=warehouse_id, location_id=location_id
    ).first()
    return _price(inventory.unit_cost) if inventory and _num(inventory.unit_cost) > 0 else _price(fallback)


def _post_stock(material_id, warehouse_id, location_id, quantity,
                unit_cost, direction, reference_no, remark=''):
    """统一库存过账：写库存余额 + 库存流水，可用量始终按 实物-预留 计算。"""
    from enhanced_app import Inventory, InventoryTransaction

    quantity = _qty(quantity)
    cost = _price(unit_cost)
    if quantity <= 0:
        raise ValueError('过账数量必须大于 0')

    inventory = db.session.query(Inventory).filter_by(
        material_id=material_id, warehouse_id=warehouse_id, location_id=location_id
    ).first()

    if direction == 'in':
        if inventory:
            old_qty = _num(inventory.quantity)
            old_cost = _num(inventory.unit_cost)
            new_qty = _qty(old_qty + quantity)
            inventory.unit_cost = _price(
                (old_qty * old_cost + quantity * cost) / new_qty if new_qty else cost)
            inventory.quantity = new_qty
        else:
            inventory = Inventory(
                material_id=material_id, warehouse_id=warehouse_id,
                location_id=location_id, quantity=quantity,
                available_quantity=quantity, locked_quantity=0,
                unit_cost=cost, total_cost=_money(quantity * cost),
            )
            db.session.add(inventory)
    else:
        if not inventory:
            raise ValueError('对应仓库/库位没有库存记录，无法出库')
        reserved = _reserved_qty(material_id, warehouse_id)
        available = max(0.0, _num(inventory.quantity) - reserved)
        if available + 1e-6 < quantity:
            raise ValueError(f'可用库存不足，当前可用 {available:g}')
        inventory.quantity = _qty(max(0.0, _num(inventory.quantity) - quantity))
        cost = _num(inventory.unit_cost)

    inventory.total_cost = _money(_num(inventory.quantity) * _num(inventory.unit_cost))
    _refresh_available(material_id, warehouse_id)

    transaction = InventoryTransaction(
        transaction_date=now_china(),
        transaction_type=direction,
        reference_no=reference_no,
        material_id=material_id,
        warehouse_id=warehouse_id,
        location_id=location_id,
        quantity=quantity,
        unit_cost=cost,
        total_cost=_money(quantity * cost),
        status='completed',
        remarks=remark,
        created_by=_user_id(),
    )
    db.session.add(transaction)
    return inventory


def _sync_batch(material_id, warehouse_id, location_id, batch_no, quantity, direction):
    """按物料+批次+仓库+库位同步批次数量，出库时校验批次余量。"""
    if not batch_no:
        return
    quantity = _qty(quantity)
    query = db.session.query(MaterialBatch).filter_by(
        material_id=material_id, batch_no=batch_no,
        warehouse_id=warehouse_id, location_id=location_id,
    )
    batch = query.first()
    if direction == 'in':
        if batch:
            batch.quantity = _qty(_num(batch.quantity) + quantity)
            if batch.status == 'expired':
                batch.status = 'active'
        else:
            db.session.add(MaterialBatch(
                material_id=material_id, batch_no=batch_no,
                warehouse_id=warehouse_id, location_id=location_id,
                quantity=quantity, status='active',
            ))
    elif batch:
        if _num(batch.quantity) + 1e-6 < quantity:
            raise ValueError(f'批次 {batch_no} 余量不足，当前 {_num(batch.quantity):g}')
        batch.quantity = _qty(max(0.0, _num(batch.quantity) - quantity))


def _consume_reservations(order, material_id, quantity):
    """按订单消耗对应预留，发货后释放锁定库存。"""
    quantity = _qty(quantity)
    if quantity <= 0:
        return
    rows = db.session.query(StockReservation).filter_by(
        material_id=material_id, reference_type='sales_order',
        reference_no=order.so_no, status='active',
    ).order_by(StockReservation.id).all()
    for row in rows:
        if quantity <= 0:
            break
        take = min(_num(row.quantity), quantity)
        row.quantity = _qty(max(0.0, _num(row.quantity) - take))
        quantity = _qty(max(0.0, quantity - take))
        if row.quantity <= 0:
            row.status = 'fulfilled'
        _refresh_available(material_id, row.warehouse_id or order.warehouse_id)


def _bom_items_from_payload(rows):
    """BOM 明细不包含价格字段，单独构造。"""
    items = []
    for row in rows or []:
        if not isinstance(row, dict) or not row.get('material_id'):
            raise ValueError('BOM 明细缺少物料')
        quantity = _qty(row.get('quantity'), 1)
        if quantity <= 0:
            raise ValueError('BOM 明细用量必须大于 0')
        items.append(MaterialBomItem(
            material_id=int(row['material_id']), quantity=quantity,
            unit=row.get('unit'), loss_rate=_num(row.get('loss_rate')),
            remark=row.get('remark'),
        ))
    if not items:
        raise ValueError('BOM 至少需要一条组件明细')
    return items


def _items_from_payload(rows, item_model, key_map):
    """构造单据明细，返回 (items, total_amount)"""
    items, total = [], 0.0
    for row in rows:
        if not isinstance(row, dict) or not row.get('material_id'):
            raise ValueError('明细行缺少物料')
        quantity = _qty(row.get('quantity'))
        if quantity <= 0:
            raise ValueError('明细行数量必须大于 0')
        price = _price(row.get('unit_price'))
        if price < 0:
            raise ValueError('明细行单价不能为负')
        amount = _money(quantity * price)
        kwargs = {'material_id': int(row['material_id']), 'quantity': quantity,
                  'unit_price': price, 'amount': amount}
        for source, target in key_map.items():
            if source in row:
                kwargs[target] = row[source]
        if 'tax_rate' in kwargs:
            kwargs['tax_rate'] = _num(kwargs['tax_rate'])
            if kwargs['tax_rate'] < 0 or kwargs['tax_rate'] >= 100:
                raise ValueError('税率应在 0 到 100 之间')
        items.append(item_model(**kwargs))
        total += amount
    if not items:
        raise ValueError('单据至少需要一条明细')
    return items, _money(total)


# ---------------------------------------------------------------------------
# 计量单位 / 换算
# ---------------------------------------------------------------------------
class UnitListResource(Resource):
    method_decorators = {'get': [require_material_perm(READ)],
                         'post': [require_material_perm(MASTER_WRITE)]}

    def get(self):
        query = db.session.query(MeasurementUnit)
        keyword = request.args.get('keyword')
        if keyword:
            query = query.filter(MeasurementUnit.name.contains(keyword) |
                                 MeasurementUnit.code.contains(keyword))
        query = _bool_filter(query, MeasurementUnit.status, request.args.get('status'))
        rows = query.order_by(MeasurementUnit.id).all()
        return [row.to_dict() for row in rows]

    def post(self):
        data = request.get_json() or {}
        if not data.get('code') or not data.get('name'):
            return {'error': '单位编码和名称必填'}, 400
        if db.session.query(MeasurementUnit).filter_by(code=data['code']).first():
            return {'error': '单位编码已存在'}, 400
        unit = MeasurementUnit(
            code=data['code'], name=data['name'], symbol=data.get('symbol'),
            category=data.get('category') or '通用',
            precision=int(_num(data.get('precision'), 2)),
            is_base=bool(data.get('is_base')), status=data.get('status', 'active'),
            description=data.get('description'),
        )
        db.session.add(unit)
        db.session.commit()
        return unit.to_dict(), 201


class UnitResource(Resource):
    method_decorators = {'get': [require_material_perm(READ)],
                         'put': [require_material_perm(MASTER_WRITE)],
                         'delete': [require_material_perm(MASTER_WRITE)]}

    def get(self, unit_id):
        unit = db.session.get(MeasurementUnit, unit_id)
        return unit.to_dict() if unit else ({'error': '单位不存在'}, 404)

    def put(self, unit_id):
        unit = db.session.get(MeasurementUnit, unit_id)
        if not unit:
            return {'error': '单位不存在'}, 404
        data = request.get_json() or {}
        for field in ('name', 'symbol', 'category', 'status', 'description'):
            if field in data:
                setattr(unit, field, data[field])
        if 'precision' in data:
            unit.precision = int(_num(data['precision'], 2))
        if 'is_base' in data:
            unit.is_base = bool(data['is_base'])
        db.session.commit()
        return unit.to_dict()

    def delete(self, unit_id):
        unit = db.session.get(MeasurementUnit, unit_id)
        if not unit:
            return {'error': '单位不存在'}, 404
        if db.session.query(UnitConversion).filter(
                (UnitConversion.from_unit_id == unit_id) |
                (UnitConversion.to_unit_id == unit_id)).count():
            return {'error': '该单位已被换算关系引用，无法删除'}, 400
        db.session.delete(unit)
        db.session.commit()
        return {'message': '删除成功'}


class UnitConversionListResource(Resource):
    method_decorators = {'get': [require_material_perm(READ)],
                         'post': [require_material_perm(MASTER_WRITE)]}

    def get(self):
        rows = db.session.query(UnitConversion).order_by(UnitConversion.id).all()
        return [row.to_dict() for row in rows]

    def post(self):
        data = request.get_json() or {}
        from_id, to_id = data.get('from_unit_id'), data.get('to_unit_id')
        factor = _num(data.get('factor'))
        if not from_id or not to_id or factor <= 0:
            return {'error': '源单位、目标单位和换算系数必填且系数大于 0'}, 400
        if int(from_id) == int(to_id):
            return {'error': '源单位与目标单位不能相同'}, 400
        exists = db.session.query(UnitConversion).filter_by(
            from_unit_id=int(from_id), to_unit_id=int(to_id)).first()
        if exists:
            return {'error': '换算关系已存在'}, 400
        conversion = UnitConversion(
            from_unit_id=int(from_id), to_unit_id=int(to_id),
            factor=factor, status=data.get('status', 'active'), remark=data.get('remark'),
        )
        db.session.add(conversion)
        db.session.commit()
        return conversion.to_dict(), 201


class UnitConversionResource(Resource):
    method_decorators = {'delete': [require_material_perm(MASTER_WRITE)],
                         'put': [require_material_perm(MASTER_WRITE)]}

    def put(self, conversion_id):
        conversion = db.session.get(UnitConversion, conversion_id)
        if not conversion:
            return {'error': '换算关系不存在'}, 404
        data = request.get_json() or {}
        if 'factor' in data:
            if _num(data['factor']) <= 0:
                return {'error': '换算系数必须大于 0'}, 400
            conversion.factor = _num(data['factor'])
        if 'status' in data:
            conversion.status = data['status']
        if 'remark' in data:
            conversion.remark = data['remark']
        db.session.commit()
        return conversion.to_dict()

    def delete(self, conversion_id):
        conversion = db.session.get(UnitConversion, conversion_id)
        if not conversion:
            return {'error': '换算关系不存在'}, 404
        db.session.delete(conversion)
        db.session.commit()
        return {'message': '删除成功'}


# ---------------------------------------------------------------------------
# 供应商主数据
# ---------------------------------------------------------------------------
class SupplierListResource(Resource):
    method_decorators = {'get': [require_material_perm(READ)],
                         'post': [require_material_perm(MASTER_WRITE)]}

    def get(self):
        query = db.session.query(Supplier)
        keyword = request.args.get('keyword')
        if keyword:
            query = query.filter(Supplier.name.contains(keyword) |
                                 Supplier.code.contains(keyword) |
                                 Supplier.contact.contains(keyword))
        query = _bool_filter(query, Supplier.status, request.args.get('status'))
        query = query.order_by(Supplier.id.desc())
        if request.args.get('page') or request.args.get('per_page'):
            return _paged(query, lambda row: row.to_dict())
        return [row.to_dict() for row in query.all()]

    def post(self):
        data = request.get_json() or {}
        if not data.get('code') or not data.get('name'):
            return {'error': '供应商编码和名称必填'}, 400
        if db.session.query(Supplier).filter_by(code=data['code']).first():
            return {'error': '供应商编码已存在'}, 400
        fields = ('code', 'name', 'short_name', 'supplier_type', 'contact', 'phone',
                  'email', 'address', 'tax_no', 'bank', 'bank_account',
                  'payment_terms', 'remark')
        supplier = Supplier(**{f: data.get(f) for f in fields})
        supplier.lead_time_days = int(_num(data.get('lead_time_days')))
        supplier.rating = int(_num(data.get('rating'), 3))
        supplier.status = data.get('status', 'active')
        supplier.created_by = _user_id()
        db.session.add(supplier)
        db.session.commit()
        return supplier.to_dict(), 201


class SupplierResource(Resource):
    method_decorators = {'get': [require_material_perm(READ)],
                         'put': [require_material_perm(MASTER_WRITE)],
                         'delete': [require_material_perm(MASTER_WRITE)]}

    def get(self, supplier_id):
        supplier = db.session.get(Supplier, supplier_id)
        if not supplier:
            return {'error': '供应商不存在'}, 404
        data = supplier.to_dict()
        data['materials'] = [m.to_dict() for m in supplier.materials]
        return data

    def put(self, supplier_id):
        supplier = db.session.get(Supplier, supplier_id)
        if not supplier:
            return {'error': '供应商不存在'}, 404
        data = request.get_json() or {}
        for field in ('name', 'short_name', 'supplier_type', 'contact', 'phone',
                      'email', 'address', 'tax_no', 'bank', 'bank_account',
                      'payment_terms', 'status', 'remark'):
            if field in data:
                setattr(supplier, field, data[field])
        for field in ('lead_time_days', 'rating'):
            if field in data:
                setattr(supplier, field, int(_num(data[field])))
        db.session.commit()
        return supplier.to_dict()

    def delete(self, supplier_id):
        supplier = db.session.get(Supplier, supplier_id)
        if not supplier:
            return {'error': '供应商不存在'}, 404
        if db.session.query(PurchaseOrder).filter_by(supplier_id=supplier_id).count():
            return {'error': '该供应商已有关联采购订单，无法删除'}, 400
        db.session.delete(supplier)
        db.session.commit()
        return {'message': '删除成功'}


class SupplierMaterialListResource(Resource):
    method_decorators = {'get': [require_material_perm(READ)],
                         'post': [require_material_perm(MASTER_WRITE)]}

    def get(self):
        query = db.session.query(SupplierMaterial)
        if request.args.get('supplier_id'):
            query = query.filter_by(supplier_id=int(request.args['supplier_id']))
        if request.args.get('material_id'):
            query = query.filter_by(material_id=int(request.args['material_id']))
        return [row.to_dict() for row in query.order_by(SupplierMaterial.id).all()]

    def post(self):
        data = request.get_json() or {}
        if not data.get('supplier_id') or not data.get('material_id'):
            return {'error': '供应商和物料必填'}, 400
        exists = db.session.query(SupplierMaterial).filter_by(
            supplier_id=int(data['supplier_id']), material_id=int(data['material_id'])
        ).first()
        if exists:
            return {'error': '该物料已在此供应商的供货清单中，请直接编辑'}, 400
        row = SupplierMaterial(
            supplier_id=int(data['supplier_id']), material_id=int(data['material_id']),
            supplier_sku=data.get('supplier_sku'), price=_num(data.get('price')),
            currency=data.get('currency') or 'CNY', moq=_num(data.get('moq'), 1),
            lead_time_days=int(_num(data.get('lead_time_days'))),
            status=data.get('status', 'active'), remark=data.get('remark'),
        )
        db.session.add(row)
        db.session.commit()
        return row.to_dict(), 201


class SupplierMaterialResource(Resource):
    method_decorators = {'put': [require_material_perm(MASTER_WRITE)],
                         'delete': [require_material_perm(MASTER_WRITE)]}

    def put(self, link_id):
        row = db.session.get(SupplierMaterial, link_id)
        if not row:
            return {'error': '供货关系不存在'}, 404
        data = request.get_json() or {}
        for field in ('supplier_sku', 'currency', 'status', 'remark'):
            if field in data:
                setattr(row, field, data[field])
        for field in ('price', 'moq'):
            if field in data:
                setattr(row, field, _num(data[field]))
        if 'lead_time_days' in data:
            row.lead_time_days = int(_num(data['lead_time_days']))
        db.session.commit()
        return row.to_dict()

    def delete(self, link_id):
        row = db.session.get(SupplierMaterial, link_id)
        if not row:
            return {'error': '供货关系不存在'}, 404
        db.session.delete(row)
        db.session.commit()
        return {'message': '删除成功'}


# ---------------------------------------------------------------------------
# 采购申请
# ---------------------------------------------------------------------------
class RequisitionListResource(Resource):
    method_decorators = {'get': [require_material_perm(READ)],
                         'post': [require_material_perm(DOC_CREATE)]}

    def get(self):
        query = db.session.query(PurchaseRequisition)
        if request.args.get('status'):
            query = query.filter_by(status=request.args['status'])
        if request.args.get('keyword'):
            query = query.filter(PurchaseRequisition.title.contains(request.args['keyword']) |
                                 PurchaseRequisition.req_no.contains(request.args['keyword']))
        return _paged(query.order_by(PurchaseRequisition.id.desc()),
                      lambda row: row.to_dict())

    def post(self):
        data = request.get_json() or {}
        if not data.get('title'):
            return {'error': '申请标题必填'}, 400
        try:
            items, total = _items_from_payload(
                data.get('items') or [], PurchaseRequisitionItem,
                {'remark': 'remark'})
        except ValueError as exc:
            return {'error': str(exc)}, 400
        req = PurchaseRequisition(
            req_no=_next_no(PurchaseRequisition, PurchaseRequisition.req_no, 'PR'),
            title=data['title'], department=data.get('department'),
            requester_id=_user_id(), needed_date=_date(data.get('needed_date')),
            status=data.get('status', 'draft'), total_amount=total,
            remark=data.get('remark'), created_by=_user_id(),
        )
        db.session.add(req)
        db.session.flush()
        for item in items:
            item.requisition_id = req.id
            db.session.add(item)
        db.session.commit()
        return req.to_dict(with_items=True), 201


class RequisitionResource(Resource):
    method_decorators = {'get': [require_material_perm(READ)],
                         'put': [require_material_perm(DOC_EDIT)],
                         'delete': [require_material_perm(DOC_DELETE)]}

    def get(self, req_id):
        row = db.session.get(PurchaseRequisition, req_id)
        return row.to_dict(with_items=True) if row else ({'error': '申请单不存在'}, 404)

    def put(self, req_id):
        row = db.session.get(PurchaseRequisition, req_id)
        if not row:
            return {'error': '申请单不存在'}, 404
        if row.status not in ('draft', 'rejected'):
            return {'error': '只有草稿或已驳回的申请可以编辑'}, 400
        data = request.get_json() or {}
        for field in ('title', 'department', 'remark'):
            if field in data:
                setattr(row, field, data[field])
        if 'needed_date' in data:
            row.needed_date = _date(data['needed_date'])
        if data.get('items'):
            try:
                items, total = _items_from_payload(
                    data['items'], PurchaseRequisitionItem, {'remark': 'remark'})
            except ValueError as exc:
                return {'error': str(exc)}, 400
            for old_item in list(row.items):
                db.session.delete(old_item)
            db.session.flush()
            for item in items:
                item.requisition_id = row.id
                db.session.add(item)
            row.total_amount = total
        db.session.commit()
        return row.to_dict(with_items=True)

    def delete(self, req_id):
        row = db.session.get(PurchaseRequisition, req_id)
        if not row:
            return {'error': '申请单不存在'}, 404
        if row.status in ('approved', 'pending'):
            return {'error': '已提交或已审批的申请不能删除'}, 400
        db.session.delete(row)
        db.session.commit()
        return {'message': '删除成功'}


class RequisitionActionResource(Resource):
    method_decorators = {'post': [require_material_perm(DOC_EDIT)]}

    def post(self, req_id, action):
        row = db.session.get(PurchaseRequisition, req_id)
        if not row:
            return {'error': '申请单不存在'}, 404
        transitions = {
            'submit': ('draft', 'rejected'), 'approve': ('pending',),
            'reject': ('pending',), 'cancel': ('draft', 'pending'),
        }
        if action not in transitions or row.status not in transitions[action]:
            return {'error': f'当前状态 {row.status} 不允许执行 {action}'}, 400
        row.status = {'submit': 'pending', 'approve': 'approved',
                      'reject': 'rejected', 'cancel': 'cancelled'}[action]
        if action == 'approve':
            row.approved_by, row.approved_at = _user_id(), naive_now()
        db.session.commit()
        return row.to_dict(with_items=True)


# ---------------------------------------------------------------------------
# 采购订单 / 收货
# ---------------------------------------------------------------------------
class PurchaseOrderListResource(Resource):
    method_decorators = {'get': [require_material_perm(READ)],
                         'post': [require_material_perm(DOC_CREATE)]}

    def get(self):
        query = db.session.query(PurchaseOrder)
        if request.args.get('status'):
            query = query.filter_by(status=request.args['status'])
        if request.args.get('supplier_id'):
            query = query.filter_by(supplier_id=int(request.args['supplier_id']))
        if request.args.get('keyword'):
            query = query.filter(PurchaseOrder.po_no.contains(request.args['keyword']) |
                                 PurchaseOrder.remark.contains(request.args['keyword']))
        return _paged(query.order_by(PurchaseOrder.id.desc()),
                      lambda row: row.to_dict())

    def post(self):
        data = request.get_json() or {}
        supplier_id = data.get('supplier_id')
        if not supplier_id or not db.session.get(Supplier, int(supplier_id)):
            return {'error': '请选择有效的供应商'}, 400
        requisition_id = data.get('requisition_id')
        items = data.get('items')
        if requisition_id and not items:
            requisition = db.session.get(PurchaseRequisition, int(requisition_id))
            if not requisition or requisition.status != 'approved':
                return {'error': '采购申请不存在或未审批通过'}, 400
            items = [{'material_id': i.material_id, 'quantity': i.quantity,
                      'unit_price': i.unit_price, 'remark': i.remark}
                     for i in requisition.items]
        try:
            order_items, total = _items_from_payload(
                items or [], PurchaseOrderItem,
                {'tax_rate': 'tax_rate', 'remark': 'remark'})
        except ValueError as exc:
            return {'error': str(exc)}, 400
        order = PurchaseOrder(
            po_no=_next_no(PurchaseOrder, PurchaseOrder.po_no, 'PO'),
            supplier_id=int(supplier_id),
            requisition_id=int(requisition_id) if requisition_id else None,
            expected_date=_date(data.get('expected_date')),
            status=data.get('status', 'draft'), total_amount=total,
            remark=data.get('remark'), created_by=_user_id(),
        )
        db.session.add(order)
        db.session.flush()
        for item in order_items:
            item.order_id = order.id
            item.amount = _money(item.quantity * item.unit_price * (1 + _num(item.tax_rate) / 100))
            db.session.add(item)
        order.total_amount = _money(sum(i.amount for i in order_items))
        db.session.commit()
        return order.to_dict(with_items=True), 201


class PurchaseOrderResource(Resource):
    method_decorators = {'get': [require_material_perm(READ)],
                         'put': [require_material_perm(DOC_EDIT)],
                         'delete': [require_material_perm(DOC_DELETE)]}

    def get(self, order_id):
        row = db.session.get(PurchaseOrder, order_id)
        if not row:
            return {'error': '采购订单不存在'}, 404
        data = row.to_dict(with_items=True)
        data['receipts'] = [r.to_dict() for r in db.session.query(GoodsReceipt)
                            .filter_by(order_id=order_id).all()]
        return data

    def put(self, order_id):
        row = db.session.get(PurchaseOrder, order_id)
        if not row:
            return {'error': '采购订单不存在'}, 404
        if row.status not in ('draft', 'rejected'):
            return {'error': '只有草稿或已驳回的订单可以编辑'}, 400
        data = request.get_json() or {}
        if data.get('supplier_id'):
            row.supplier_id = int(data['supplier_id'])
        for field in ('remark', 'status'):
            if field in data:
                setattr(row, field, data[field])
        if 'expected_date' in data:
            row.expected_date = _date(data['expected_date'])
        if data.get('items'):
            try:
                items, _ = _items_from_payload(
                    data['items'], PurchaseOrderItem,
                    {'tax_rate': 'tax_rate', 'remark': 'remark'})
            except ValueError as exc:
                return {'error': str(exc)}, 400
            for old_item in list(row.items):
                db.session.delete(old_item)
            db.session.flush()
            for item in items:
                item.order_id = row.id
                item.amount = _money(item.quantity * item.unit_price * (1 + _num(item.tax_rate) / 100))
                db.session.add(item)
            row.total_amount = _money(sum(i.amount for i in items))
        db.session.commit()
        return row.to_dict(with_items=True)

    def delete(self, order_id):
        row = db.session.get(PurchaseOrder, order_id)
        if not row:
            return {'error': '采购订单不存在'}, 404
        if row.status in ('approved', 'partial', 'received'):
            return {'error': '已审批或已收货的订单不能删除'}, 400
        db.session.delete(row)
        db.session.commit()
        return {'message': '删除成功'}


class PurchaseOrderActionResource(Resource):
    method_decorators = {'post': [require_material_perm(STOCK_WRITE)]}

    def post(self, order_id, action):
        row = db.session.get(PurchaseOrder, order_id)
        if not row:
            return {'error': '采购订单不存在'}, 404
        transitions = {
            'submit': ('draft', 'rejected'), 'approve': ('pending',),
            'reject': ('pending',), 'cancel': ('draft', 'pending'),
        }
        if action not in transitions or row.status not in transitions[action]:
            return {'error': f'当前状态 {row.status} 不允许执行 {action}'}, 400
        row.status = {'submit': 'pending', 'approve': 'approved',
                      'reject': 'rejected', 'cancel': 'cancelled'}[action]
        if action == 'approve':
            row.approved_by, row.approved_at = _user_id(), naive_now()
        db.session.commit()
        return row.to_dict(with_items=True)


class PurchaseReceiveResource(Resource):
    method_decorators = {'post': [require_material_perm(STOCK_WRITE)]}

    def post(self, order_id):
        order = db.session.get(PurchaseOrder, order_id)
        if not order:
            return {'error': '采购订单不存在'}, 404
        if order.status not in ('approved', 'partial'):
            return {'error': '只有已审批的订单可以收货'}, 400
        data = request.get_json() or {}
        warehouse_id = data.get('warehouse_id')
        if not warehouse_id:
            return {'error': '请选择收货仓库'}, 400
        lines = data.get('items') or []
        if not lines:
            return {'error': '请填写收货明细'}, 400

        receipt_items, total = [], 0.0
        try:
            for line in lines:
                item = db.session.get(PurchaseOrderItem, line.get('order_item_id'))
                if not item or item.order_id != order.id:
                    raise ValueError('收货明细对应的订单行不存在')
                qty = _qty(line.get('quantity'))
                remaining = _qty(_num(item.quantity) - _num(item.received_quantity))
                if qty <= 0 or qty > remaining + 1e-6:
                    raise ValueError(f'{item.material.name} 可收数量 {remaining:g}')
                location_id = line.get('location_id')
                if not location_id:
                    raise ValueError('请为每条收货明细指定库位')
                from enhanced_app import Location
                location = db.session.get(Location, int(location_id))
                if not location or int(location.warehouse_id) != int(warehouse_id):
                    raise ValueError('所选库位不属于本次收货仓库')
                cost = _price(line.get('unit_cost'), item.unit_price)
                if cost < 0:
                    raise ValueError('收货成本不能为负')
                amount = _money(qty * cost)
                receipt_items.append(GoodsReceiptItem(
                    order_item_id=item.id, material_id=item.material_id,
                    location_id=int(location_id), batch_no=line.get('batch_no'),
                    quantity=qty, unit_cost=cost, amount=amount,
                ))
                item.received_quantity = _qty(_num(item.received_quantity) + qty)
                total += amount
        except ValueError as exc:
            return {'error': str(exc)}, 400

        receipt = GoodsReceipt(
            gr_no=_next_no(GoodsReceipt, GoodsReceipt.gr_no, 'GR'),
            order_id=order.id, supplier_id=order.supplier_id,
            warehouse_id=int(warehouse_id), receipt_date=naive_now(),
            total_amount=_money(total), remark=data.get('remark'),
            created_by=_user_id(),
        )
        db.session.add(receipt)
        db.session.flush()
        try:
            for ri in receipt_items:
                ri.receipt_id = receipt.id
                db.session.add(ri)
                _post_stock(ri.material_id, receipt.warehouse_id, ri.location_id,
                            ri.quantity, ri.unit_cost, 'in', receipt.gr_no, '采购收货')
                _sync_batch(ri.material_id, receipt.warehouse_id, ri.location_id,
                            ri.batch_no, ri.quantity, 'in')
                _refresh_available(ri.material_id, receipt.warehouse_id)
        except ValueError as exc:
            db.session.rollback()
            return {'error': str(exc)}, 400

        received_all = all(
            _num(i.received_quantity) + 1e-6 >= _num(i.quantity) for i in order.items
        )
        order.status = 'received' if received_all else 'partial'
        db.session.commit()
        return receipt.to_dict(with_items=True), 201


class GoodsReceiptListResource(Resource):
    method_decorators = {'get': [require_material_perm(READ)]}

    def get(self):
        query = db.session.query(GoodsReceipt)
        if request.args.get('order_id'):
            query = query.filter_by(order_id=int(request.args['order_id']))
        return _paged(query.order_by(GoodsReceipt.id.desc()),
                      lambda row: row.to_dict())


class GoodsReceiptResource(Resource):
    method_decorators = {'get': [require_material_perm(READ)]}

    def get(self, receipt_id):
        row = db.session.get(GoodsReceipt, receipt_id)
        return row.to_dict(with_items=True) if row else ({'error': '收货单不存在'}, 404)


# ---------------------------------------------------------------------------
# 销售订单 / 发货
# ---------------------------------------------------------------------------
class SalesOrderListResource(Resource):
    method_decorators = {'get': [require_material_perm(READ)],
                         'post': [require_material_perm(DOC_CREATE)]}

    def get(self):
        query = db.session.query(SalesOrder)
        if request.args.get('status'):
            query = query.filter_by(status=request.args['status'])
        if request.args.get('keyword'):
            query = query.filter(SalesOrder.so_no.contains(request.args['keyword']) |
                                 SalesOrder.customer.contains(request.args['keyword']))
        return _paged(query.order_by(SalesOrder.id.desc()),
                      lambda row: row.to_dict())

    def post(self):
        data = request.get_json() or {}
        if not data.get('customer'):
            return {'error': '客户名称必填'}, 400
        try:
            items, total = _items_from_payload(
                data.get('items') or [], SalesOrderItem, {'remark': 'remark'})
        except ValueError as exc:
            return {'error': str(exc)}, 400
        order = SalesOrder(
            so_no=_next_no(SalesOrder, SalesOrder.so_no, 'SO'),
            customer=data['customer'], customer_contact=data.get('customer_contact'),
            warehouse_id=data.get('warehouse_id'),
            delivery_date=_date(data.get('delivery_date')),
            status=data.get('status', 'draft'), total_amount=total,
            remark=data.get('remark'), created_by=_user_id(),
        )
        db.session.add(order)
        db.session.flush()
        for item in items:
            item.order_id = order.id
            db.session.add(item)
        db.session.commit()
        return order.to_dict(with_items=True), 201


class SalesOrderResource(Resource):
    method_decorators = {'get': [require_material_perm(READ)],
                         'put': [require_material_perm(DOC_EDIT)],
                         'delete': [require_material_perm(DOC_DELETE)]}

    def get(self, order_id):
        row = db.session.get(SalesOrder, order_id)
        if not row:
            return {'error': '销售订单不存在'}, 404
        data = row.to_dict(with_items=True)
        data['deliveries'] = [d.to_dict() for d in db.session.query(DeliveryNote)
                              .filter_by(order_id=order_id).all()]
        return data

    def put(self, order_id):
        row = db.session.get(SalesOrder, order_id)
        if not row:
            return {'error': '销售订单不存在'}, 404
        if row.status not in ('draft', 'rejected'):
            return {'error': '只有草稿或已驳回的订单可以编辑'}, 400
        data = request.get_json() or {}
        for field in ('customer', 'customer_contact', 'remark', 'status', 'warehouse_id'):
            if field in data:
                setattr(row, field, data[field])
        if 'delivery_date' in data:
            row.delivery_date = _date(data['delivery_date'])
        if data.get('items'):
            try:
                items, total = _items_from_payload(
                    data['items'], SalesOrderItem, {'remark': 'remark'})
            except ValueError as exc:
                return {'error': str(exc)}, 400
            for old_item in list(row.items):
                db.session.delete(old_item)
            db.session.flush()
            for item in items:
                item.order_id = row.id
                db.session.add(item)
            row.total_amount = total
        db.session.commit()
        return row.to_dict(with_items=True)

    def delete(self, order_id):
        row = db.session.get(SalesOrder, order_id)
        if not row:
            return {'error': '销售订单不存在'}, 404
        if row.status in ('approved', 'partial', 'shipped'):
            return {'error': '已审批或已发货的订单不能删除'}, 400
        db.session.delete(row)
        db.session.commit()
        return {'message': '删除成功'}


class SalesOrderActionResource(Resource):
    method_decorators = {'post': [require_material_perm(STOCK_WRITE)]}

    def post(self, order_id, action):
        row = db.session.get(SalesOrder, order_id)
        if not row:
            return {'error': '销售订单不存在'}, 404
        transitions = {
            'submit': ('draft', 'rejected'), 'approve': ('pending',),
            'reject': ('pending',), 'cancel': ('draft', 'pending'),
        }
        if action not in transitions or row.status not in transitions[action]:
            return {'error': f'当前状态 {row.status} 不允许执行 {action}'}, 400
        row.status = {'submit': 'pending', 'approve': 'approved',
                      'reject': 'rejected', 'cancel': 'cancelled'}[action]
        if action in ('reject', 'cancel'):
            for reservation in db.session.query(StockReservation).filter_by(
                    reference_type='sales_order', reference_no=row.so_no,
                    status='active').all():
                reservation.status = 'released'
                _refresh_available(reservation.material_id, reservation.warehouse_id or row.warehouse_id)
        if action == 'approve':
            from enhanced_app import Inventory

            # 审批前校验可用库存，避免创建无法履约的订单
            shortages = []
            for item in row.items:
                need = _qty(_num(item.quantity) - _num(item.shipped_quantity))
                if need <= 0:
                    continue
                stock_query = db.session.query(func.coalesce(func.sum(Inventory.quantity), 0)) \
                    .filter(Inventory.material_id == item.material_id)
                if row.warehouse_id:
                    stock_query = stock_query.filter(Inventory.warehouse_id == row.warehouse_id)
                available = _num(stock_query.scalar()) - _reserved_qty(item.material_id, row.warehouse_id)
                if available + 1e-6 < need:
                    shortages.append(f'{item.material.name} 需 {need:g}，可用 {max(0, available):g}')
            if shortages:
                return {'error': '可用库存不足：' + '；'.join(shortages)}, 400

            row.approved_by, row.approved_at = _user_id(), now_china()
            # 审批通过时按订单数量锁定库存预留
            for item in row.items:
                quantity = _qty(_num(item.quantity) - _num(item.shipped_quantity))
                if quantity <= 0:
                    continue
                reservation = StockReservation(
                    material_id=item.material_id, warehouse_id=row.warehouse_id,
                    quantity=quantity,
                    reference_type='sales_order', reference_no=row.so_no,
                    status='active', created_by=_user_id(),
                )
                db.session.add(reservation)
                db.session.flush()
                _refresh_available(item.material_id, row.warehouse_id)
        db.session.commit()
        return row.to_dict(with_items=True)


class SalesShipResource(Resource):
    method_decorators = {'post': [require_material_perm(STOCK_WRITE)]}

    def post(self, order_id):
        order = db.session.get(SalesOrder, order_id)
        if not order:
            return {'error': '销售订单不存在'}, 404
        if order.status not in ('approved', 'partial'):
            return {'error': '只有已审批的订单可以发货'}, 400
        data = request.get_json() or {}
        # 弹窗允许改仓时以本次选择为准；未传则沿用订单仓库。
        warehouse_id = data.get('warehouse_id') or order.warehouse_id
        if not warehouse_id:
            return {'error': '请选择发货仓库'}, 400
        lines = data.get('items') or []
        if not lines:
            return {'error': '请填写发货明细'}, 400

        delivery_items, total = [], 0.0
        try:
            for line in lines:
                item = db.session.get(SalesOrderItem, line.get('order_item_id'))
                if not item or item.order_id != order.id:
                    raise ValueError('发货明细对应的订单行不存在')
                qty = _qty(line.get('quantity'))
                remaining = _qty(_num(item.quantity) - _num(item.shipped_quantity))
                if qty <= 0 or qty > remaining + 1e-6:
                    raise ValueError(f'{item.material.name} 可发数量 {remaining:g}')
                location_id = line.get('location_id')
                if not location_id:
                    raise ValueError('请为每条发货明细指定库位')
                from enhanced_app import Location
                location = db.session.get(Location, int(location_id))
                if not location or int(location.warehouse_id) != int(warehouse_id):
                    raise ValueError('所选库位不属于本次发货仓库')
                cost = _current_cost(item.material_id, int(warehouse_id), int(location_id),
                                     line.get('unit_cost') or item.unit_price)
                amount = _money(qty * _num(item.unit_price))
                delivery_items.append(DeliveryNoteItem(
                    order_item_id=item.id, material_id=item.material_id,
                    location_id=int(location_id), batch_no=line.get('batch_no'),
                    quantity=qty, unit_cost=cost, amount=amount,
                ))
                item.shipped_quantity = _qty(_num(item.shipped_quantity) + qty)
                total += amount
        except ValueError as exc:
            return {'error': str(exc)}, 400

        delivery = DeliveryNote(
            dn_no=_next_no(DeliveryNote, DeliveryNote.dn_no, 'DN'),
            order_id=order.id, warehouse_id=int(warehouse_id),
            delivery_date=naive_now(), total_amount=_money(total),
            remark=data.get('remark'), created_by=_user_id(),
        )
        db.session.add(delivery)
        db.session.flush()
        try:
            for di in delivery_items:
                di.delivery_id = delivery.id
                db.session.add(di)
                # 先释放本单对应预留，再按释放后的可用量扣减库存
                _consume_reservations(order, di.material_id, di.quantity)
                _post_stock(di.material_id, delivery.warehouse_id, di.location_id,
                            di.quantity, di.unit_cost, 'out', delivery.dn_no, '销售发货')
                _sync_batch(di.material_id, delivery.warehouse_id, di.location_id,
                            di.batch_no, di.quantity, 'out')
        except ValueError as exc:
            db.session.rollback()
            return {'error': str(exc)}, 400

        shipped_all = all(
            _num(i.shipped_quantity) + 1e-6 >= _num(i.quantity) for i in order.items
        )
        order.status = 'shipped' if shipped_all else 'partial'
        if shipped_all:
            leftovers = db.session.query(StockReservation).filter_by(
                reference_type='sales_order', reference_no=order.so_no,
                status='active').all()
            for reservation in leftovers:
                reservation.status = 'fulfilled'
                _refresh_available(reservation.material_id, reservation.warehouse_id or delivery.warehouse_id)
        db.session.commit()
        return delivery.to_dict(with_items=True), 201


class DeliveryNoteListResource(Resource):
    method_decorators = {'get': [require_material_perm(READ)]}

    def get(self):
        query = db.session.query(DeliveryNote)
        if request.args.get('order_id'):
            query = query.filter_by(order_id=int(request.args['order_id']))
        return _paged(query.order_by(DeliveryNote.id.desc()),
                      lambda row: row.to_dict())


class DeliveryNoteResource(Resource):
    method_decorators = {'get': [require_material_perm(READ)]}

    def get(self, delivery_id):
        row = db.session.get(DeliveryNote, delivery_id)
        return row.to_dict(with_items=True) if row else ({'error': '发货单不存在'}, 404)


# ---------------------------------------------------------------------------
# 批次 / 预留 / BOM
# ---------------------------------------------------------------------------
class BatchListResource(Resource):
    method_decorators = {'get': [require_material_perm(READ)],
                         'post': [require_material_perm(MASTER_WRITE)]}

    def get(self):
        query = db.session.query(MaterialBatch)
        if request.args.get('material_id'):
            query = query.filter_by(material_id=int(request.args['material_id']))
        if request.args.get('status'):
            query = query.filter_by(status=request.args['status'])
        if request.args.get('expiring_days'):
            limit = now_china() + timedelta(days=int(request.args['expiring_days']))
            query = query.filter(MaterialBatch.expiry_date.isnot(None),
                                 MaterialBatch.expiry_date >= now_china(),
                                 MaterialBatch.expiry_date <= limit,
                                 MaterialBatch.quantity > 0)
        return _paged(query.order_by(MaterialBatch.id.desc()),
                      lambda row: row.to_dict())

    def post(self):
        data = request.get_json() or {}
        if not data.get('material_id') or not data.get('batch_no'):
            return {'error': '物料和批次号必填'}, 400
        exists = db.session.query(MaterialBatch).filter_by(
            material_id=int(data['material_id']), batch_no=data['batch_no'],
            warehouse_id=data.get('warehouse_id'), location_id=data.get('location_id'),
        ).first()
        if exists:
            return {'error': '相同物料/仓库/库位的批次号已存在'}, 400
        row = MaterialBatch(
            material_id=int(data['material_id']), batch_no=data['batch_no'],
            warehouse_id=data.get('warehouse_id'), location_id=data.get('location_id'),
            quantity=_qty(data.get('quantity')),
            manufacture_date=_date(data.get('manufacture_date')),
            expiry_date=_date(data.get('expiry_date')),
            status=data.get('status', 'active'), remark=data.get('remark'),
        )
        db.session.add(row)
        db.session.commit()
        return row.to_dict(), 201


class BatchResource(Resource):
    method_decorators = {'get': [require_material_perm(READ)],
                         'put': [require_material_perm(MASTER_WRITE)],
                         'delete': [require_material_perm(MASTER_WRITE)]}

    def get(self, batch_id):
        row = db.session.get(MaterialBatch, batch_id)
        return row.to_dict() if row else ({'error': '批次不存在'}, 404)

    def put(self, batch_id):
        row = db.session.get(MaterialBatch, batch_id)
        if not row:
            return {'error': '批次不存在'}, 404
        data = request.get_json() or {}
        for field in ('batch_no', 'status', 'remark', 'warehouse_id', 'location_id'):
            if field in data:
                setattr(row, field, data[field])
        for field in ('quantity',):
            if field in data:
                if _num(data[field]) < 0:
                    return {'error': '批次数量不能为负'}, 400
                setattr(row, field, _qty(data[field]))
        for field in ('manufacture_date', 'expiry_date'):
            if field in data:
                setattr(row, field, _date(data[field]))
        db.session.commit()
        return row.to_dict()

    def delete(self, batch_id):
        row = db.session.get(MaterialBatch, batch_id)
        if not row:
            return {'error': '批次不存在'}, 404
        db.session.delete(row)
        db.session.commit()
        return {'message': '删除成功'}


class ReservationListResource(Resource):
    method_decorators = {'get': [require_material_perm(READ)],
                         'post': [require_material_perm(STOCK_WRITE)]}

    def get(self):
        query = db.session.query(StockReservation)
        if request.args.get('status'):
            query = query.filter_by(status=request.args['status'])
        if request.args.get('material_id'):
            query = query.filter_by(material_id=int(request.args['material_id']))
        return _paged(query.order_by(StockReservation.id.desc()),
                      lambda row: row.to_dict())

    def post(self):
        data = request.get_json() or {}
        if not data.get('material_id') or _num(data.get('quantity')) <= 0:
            return {'error': '物料和预留数量必填'}, 400
        row = StockReservation(
            material_id=int(data['material_id']),
            warehouse_id=data.get('warehouse_id'), location_id=data.get('location_id'),
            quantity=_qty(data['quantity']),
            reference_type=data.get('reference_type') or 'manual',
            reference_no=data.get('reference_no'), status='active',
            remark=data.get('remark'), created_by=_user_id(),
        )
        db.session.add(row)
        db.session.flush()
        _refresh_available(row.material_id, row.warehouse_id)
        db.session.commit()
        return row.to_dict(), 201


class ReservationActionResource(Resource):
    method_decorators = {'post': [require_material_perm(STOCK_WRITE)]}

    def post(self, reservation_id, action):
        row = db.session.get(StockReservation, reservation_id)
        if not row:
            return {'error': '预留记录不存在'}, 404
        if action not in ('release', 'fulfill') or row.status != 'active':
            return {'error': '当前预留记录不能执行该操作'}, 400
        row.status = 'released' if action == 'release' else 'fulfilled'
        _refresh_available(row.material_id, row.warehouse_id)
        db.session.commit()
        return row.to_dict()


class BomListResource(Resource):
    method_decorators = {'get': [require_material_perm(READ)],
                         'post': [require_material_perm(MASTER_WRITE)]}

    def get(self):
        query = db.session.query(MaterialBom)
        if request.args.get('status'):
            query = query.filter_by(status=request.args['status'])
        if request.args.get('keyword'):
            query = query.filter(MaterialBom.name.contains(request.args['keyword']) |
                                 MaterialBom.bom_no.contains(request.args['keyword']))
        return _paged(query.order_by(MaterialBom.id.desc()),
                      lambda row: row.to_dict(with_items=True))

    def post(self):
        data = request.get_json() or {}
        if not data.get('name') or not data.get('product_material_id'):
            return {'error': 'BOM 名称和成品物料必填'}, 400
        try:
            items = _bom_items_from_payload(data.get('items') or [])
        except ValueError as exc:
            return {'error': str(exc)}, 400
        bom = MaterialBom(
            bom_no=_next_no(MaterialBom, MaterialBom.bom_no, 'BOM'),
            name=data['name'], product_material_id=int(data['product_material_id']),
            version=data.get('version') or '1.0', status=data.get('status', 'active'),
            remark=data.get('remark'), created_by=_user_id(),
        )
        db.session.add(bom)
        db.session.flush()
        for item in items:
            item.bom_id = bom.id
            db.session.add(item)
        db.session.commit()
        return bom.to_dict(with_items=True), 201


class BomResource(Resource):
    method_decorators = {'get': [require_material_perm(READ)],
                         'put': [require_material_perm(MASTER_WRITE)],
                         'delete': [require_material_perm(MASTER_WRITE)]}

    def get(self, bom_id):
        row = db.session.get(MaterialBom, bom_id)
        return row.to_dict(with_items=True) if row else ({'error': 'BOM 不存在'}, 404)

    def put(self, bom_id):
        row = db.session.get(MaterialBom, bom_id)
        if not row:
            return {'error': 'BOM 不存在'}, 404
        data = request.get_json() or {}
        for field in ('name', 'version', 'status', 'remark'):
            if field in data:
                setattr(row, field, data[field])
        if data.get('product_material_id'):
            row.product_material_id = int(data['product_material_id'])
        if data.get('items'):
            try:
                items = _bom_items_from_payload(data['items'])
            except ValueError as exc:
                return {'error': str(exc)}, 400
            for old_item in list(row.items):
                db.session.delete(old_item)
            db.session.flush()
            for item in items:
                item.bom_id = row.id
                db.session.add(item)
        db.session.commit()
        return row.to_dict(with_items=True)

    def delete(self, bom_id):
        row = db.session.get(MaterialBom, bom_id)
        if not row:
            return {'error': 'BOM 不存在'}, 404
        db.session.delete(row)
        db.session.commit()
        return {'message': '删除成功'}


# ---------------------------------------------------------------------------
# ERP 工作台与经营报表
# ---------------------------------------------------------------------------
class ErpDashboardResource(Resource):
    method_decorators = {'get': [require_material_perm(READ)]}

    def get(self):
        from enhanced_app import Material, Inventory, MaterialCategory

        material_count = db.session.query(Material).count()
        active_material = db.session.query(Material).filter_by(status='active').count()
        stock_value = _money(db.session.query(func.sum(Inventory.total_cost)).scalar() or 0)
        stock_qty = _num(db.session.query(func.sum(Inventory.quantity)).scalar() or 0)
        low_stock = db.session.query(Material).filter(
            Material.safety_stock > 0,
            Material.safety_stock > db.session.query(func.coalesce(func.sum(Inventory.quantity), 0))
            .filter(Inventory.material_id == Material.id).scalar_subquery()
        ).count()
        pending_po = db.session.query(PurchaseOrder).filter_by(status='pending').count()
        pending_so = db.session.query(SalesOrder).filter_by(status='pending').count()
        pending_req = db.session.query(PurchaseRequisition).filter_by(status='pending').count()
        receiving = db.session.query(PurchaseOrder).filter(
            PurchaseOrder.status.in_(('approved', 'partial'))).count()
        shipping = db.session.query(SalesOrder).filter(
            SalesOrder.status.in_(('approved', 'partial'))).count()
        today = now_china()
        expiring = db.session.query(MaterialBatch).filter(
            MaterialBatch.expiry_date.isnot(None),
            MaterialBatch.expiry_date >= today,
            MaterialBatch.expiry_date <= today + timedelta(days=30),
            MaterialBatch.status == 'active',
            MaterialBatch.quantity > 0,
        ).count()

        month_start = today.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        month_purchase = _money(db.session.query(func.sum(GoodsReceipt.total_amount))
                                .filter(GoodsReceipt.receipt_date >= month_start).scalar() or 0)
        month_sales = _money(db.session.query(func.sum(DeliveryNote.total_amount))
                             .filter(DeliveryNote.delivery_date >= month_start).scalar() or 0)

        trend = []
        for offset in range(-5, 1):
            start = _month_start(today, offset)
            end = _month_start(today, offset + 1)
            purchase = _money(db.session.query(func.sum(GoodsReceipt.total_amount))
                              .filter(GoodsReceipt.receipt_date >= start,
                                      GoodsReceipt.receipt_date < end).scalar() or 0)
            sales = _money(db.session.query(func.sum(DeliveryNote.total_amount))
                           .filter(DeliveryNote.delivery_date >= start,
                                   DeliveryNote.delivery_date < end).scalar() or 0)
            trend.append({'month': start.strftime('%Y-%m'), 'purchase': purchase, 'sales': sales})

        top_materials = db.session.query(
            Material.name, Material.code,
            func.coalesce(func.sum(Inventory.quantity), 0).label('quantity'),
            func.coalesce(func.sum(Inventory.total_cost), 0).label('value'),
        ).outerjoin(Inventory, Inventory.material_id == Material.id) \
            .group_by(Material.id).order_by(func.sum(Inventory.total_cost).desc()).limit(8).all()

        alerts = db.session.query(PurchaseOrder).filter_by(status='pending') \
            .order_by(PurchaseOrder.id.desc()).limit(5).all()

        return {
            'kpi': {
                'material_count': material_count, 'active_material': active_material,
                'stock_value': stock_value, 'stock_quantity': round(stock_qty, 2),
                'low_stock': low_stock, 'pending_purchase': pending_po,
                'pending_sales': pending_so, 'pending_requisition': pending_req,
                'receiving': receiving, 'shipping': shipping,
                'expiring_batches': expiring,
                'month_purchase': month_purchase, 'month_sales': month_sales,
                'category_count': db.session.query(MaterialCategory).count(),
                'supplier_count': db.session.query(Supplier).count(),
            },
            'trend': trend,
            'top_materials': [
                {'name': r.name, 'code': r.code, 'quantity': round(_num(r.quantity), 2),
                 'value': _money(r.value)} for r in top_materials
            ],
            'pending_purchase': [r.to_dict() for r in alerts],
        }


class ErpReportResource(Resource):
    method_decorators = {'get': [require_material_perm(REPORT)]}

    def get(self, report_type):
        from enhanced_app import Material, Inventory, InventoryTransaction

        if report_type == 'procurement':
            rows = db.session.query(
                Supplier.id.label('supplier_id'), Supplier.name.label('supplier'),
                func.count(distinct(PurchaseOrder.id)).label('orders'),
                func.coalesce(func.sum(GoodsReceipt.total_amount), 0).label('amount'),
            ).join(PurchaseOrder, PurchaseOrder.supplier_id == Supplier.id) \
                .outerjoin(GoodsReceipt, GoodsReceipt.order_id == PurchaseOrder.id) \
                .group_by(Supplier.id, Supplier.name) \
                .order_by(func.sum(GoodsReceipt.total_amount).desc()).all()
            ordered = dict(db.session.query(
                PurchaseOrder.supplier_id, func.coalesce(func.sum(PurchaseOrder.total_amount), 0)
            ).group_by(PurchaseOrder.supplier_id).all())
            return {'rows': [
                {'name': r.supplier, 'orders': r.orders, 'amount': _money(r.amount),
                 'ordered_amount': _money(ordered.get(r.supplier_id, 0))} for r in rows
            ]}

        if report_type == 'sales':
            rows = db.session.query(
                SalesOrder.customer.label('customer'),
                func.count(distinct(SalesOrder.id)).label('orders'),
                func.coalesce(func.sum(DeliveryNote.total_amount), 0).label('amount'),
            ).outerjoin(DeliveryNote, DeliveryNote.order_id == SalesOrder.id) \
                .group_by(SalesOrder.customer) \
                .order_by(func.sum(DeliveryNote.total_amount).desc()).all()
            ordered = dict(db.session.query(
                SalesOrder.customer, func.coalesce(func.sum(SalesOrder.total_amount), 0)
            ).group_by(SalesOrder.customer).all())
            return {'rows': [
                {'name': r.customer, 'orders': r.orders, 'amount': _money(r.amount),
                 'ordered_amount': _money(ordered.get(r.customer, 0))} for r in rows
            ]}

        if report_type == 'abc':
            rows = db.session.query(
                Material.name, Material.code,
                func.coalesce(func.sum(Inventory.quantity), 0).label('quantity'),
                func.coalesce(func.sum(Inventory.total_cost), 0).label('value'),
            ).join(Inventory, Inventory.material_id == Material.id) \
                .group_by(Material.id).order_by(func.sum(Inventory.total_cost).desc()).all()
            total = sum(_num(r.value) for r in rows) or 1
            cumulative, result = 0.0, []
            for index, row in enumerate(rows):
                value = _num(row.value)
                cumulative_before = cumulative
                cumulative += value
                # 按累计贡献划档：首个物料必定为 A，跨过 70%/90% 界线前的物料归入对应档位
                if index == 0 or cumulative_before < 0.7 * total:
                    grade = 'A'
                elif cumulative_before < 0.9 * total:
                    grade = 'B'
                else:
                    grade = 'C'
                result.append({'name': row.name, 'code': row.code,
                               'value': _money(value),
                               'quantity': round(_num(row.quantity), 2),
                               'ratio': round(value / total * 100, 2),
                               'grade': grade})
            return {'rows': result}

        if report_type == 'aging':
            now = now_china().replace(tzinfo=None)
            buckets = [
                ('0-30天', 30, None), ('31-60天', 60, 30),
                ('61-90天', 90, 60), ('90天以上', None, 90),
            ]
            stock = dict(db.session.query(
                Inventory.material_id, func.coalesce(func.sum(Inventory.quantity), 0)
            ).group_by(Inventory.material_id).all())
            stock = {mid: _num(qty) for mid, qty in stock.items() if _num(qty) > 0}

            # 先进先出：按入库日期形成库存层，出库逐层消耗，剩余层按入库天数分桶
            layers = defaultdict(list)
            transactions = db.session.query(
                InventoryTransaction.material_id,
                InventoryTransaction.transaction_date,
                InventoryTransaction.transaction_type,
                InventoryTransaction.quantity,
            ).filter(InventoryTransaction.transaction_type.in_(('in', 'out'))) \
                .order_by(InventoryTransaction.transaction_date,
                          InventoryTransaction.id).all()
            for tx in transactions:
                qty = _qty(tx.quantity)
                if tx.material_id not in stock or qty <= 0:
                    continue
                date = tx.transaction_date.replace(tzinfo=None) if tx.transaction_date else now
                if tx.transaction_type == 'in':
                    layers[tx.material_id].append([date, qty])
                else:
                    need = qty
                    for layer in layers[tx.material_id]:
                        if need <= 0:
                            break
                        take = min(need, layer[1])
                        layer[1] = _qty(max(0.0, layer[1] - take))
                        need = _qty(max(0.0, need - take))

            result = []
            for label, upper, lower in buckets:
                value, count = 0.0, 0
                for material_id, total in stock.items():
                    remaining = total
                    material_counted = False
                    for date, qty in layers.get(material_id, []):
                        if remaining <= 0 or qty <= 0:
                            continue
                        take = min(remaining, qty)
                        days = max(0, (now - date).days)
                        if (lower is None or days > lower) and (upper is None or days <= upper):
                            value += take
                            if not material_counted:
                                count += 1
                                material_counted = True
                        remaining = _qty(max(0.0, remaining - take))
                result.append({'name': label, 'quantity': round(value, 2), 'count': count})
            return {'rows': result}

        return {'error': '不支持的报表类型'}, 400


# ---------------------------------------------------------------------------
# 路由注册
# ---------------------------------------------------------------------------
materials_erp_api.add_resource(UnitListResource, '/units')
materials_erp_api.add_resource(UnitResource, '/units/<int:unit_id>')
materials_erp_api.add_resource(UnitConversionListResource, '/unit-conversions')
materials_erp_api.add_resource(UnitConversionResource, '/unit-conversions/<int:conversion_id>')

materials_erp_api.add_resource(SupplierListResource, '/suppliers')
materials_erp_api.add_resource(SupplierResource, '/suppliers/<int:supplier_id>')
materials_erp_api.add_resource(SupplierMaterialListResource, '/supplier-materials')
materials_erp_api.add_resource(SupplierMaterialResource, '/supplier-materials/<int:link_id>')

materials_erp_api.add_resource(RequisitionListResource, '/requisitions')
materials_erp_api.add_resource(RequisitionResource, '/requisitions/<int:req_id>')
materials_erp_api.add_resource(RequisitionActionResource,
                               '/requisitions/<int:req_id>/<string:action>')

materials_erp_api.add_resource(PurchaseOrderListResource, '/purchase-orders')
materials_erp_api.add_resource(PurchaseOrderResource, '/purchase-orders/<int:order_id>')
materials_erp_api.add_resource(PurchaseReceiveResource,
                               '/purchase-orders/<int:order_id>/receive')
materials_erp_api.add_resource(PurchaseOrderActionResource,
                               '/purchase-orders/<int:order_id>/<string:action>')
materials_erp_api.add_resource(GoodsReceiptListResource, '/goods-receipts')
materials_erp_api.add_resource(GoodsReceiptResource, '/goods-receipts/<int:receipt_id>')

materials_erp_api.add_resource(SalesOrderListResource, '/sales-orders')
materials_erp_api.add_resource(SalesOrderResource, '/sales-orders/<int:order_id>')
materials_erp_api.add_resource(SalesShipResource, '/sales-orders/<int:order_id>/ship')
materials_erp_api.add_resource(SalesOrderActionResource,
                               '/sales-orders/<int:order_id>/<string:action>')
materials_erp_api.add_resource(DeliveryNoteListResource, '/delivery-notes')
materials_erp_api.add_resource(DeliveryNoteResource, '/delivery-notes/<int:delivery_id>')

materials_erp_api.add_resource(BatchListResource, '/batches')
materials_erp_api.add_resource(BatchResource, '/batches/<int:batch_id>')
materials_erp_api.add_resource(ReservationListResource, '/reservations')
materials_erp_api.add_resource(ReservationActionResource,
                               '/reservations/<int:reservation_id>/<string:action>')
materials_erp_api.add_resource(BomListResource, '/boms')
materials_erp_api.add_resource(BomResource, '/boms/<int:bom_id>')

materials_erp_api.add_resource(ErpDashboardResource, '/erp/dashboard')
materials_erp_api.add_resource(ErpReportResource, '/erp/reports/<string:report_type>')
