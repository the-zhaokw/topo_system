"""
ERP 物料管理扩展模型
====================
在原有物料主数据 / 库存模型基础上，补齐企业 ERP 常用的：
计量单位与换算、供应商主数据、采购申请、采购订单、采购收货、
销售订单、销售发货、批次效期、库存预留、物料 BOM。

所有模型使用独立的 erp_ 前缀表名，避免与历史表冲突。
"""

from datetime import datetime
from utils.time_utils import to_utc_iso, naive_now

from config.extensions import db
from sqlalchemy import (
    Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship


def _iso(value):
    return to_utc_iso(value) if value else None


class MeasurementUnit(db.Model):
    """计量单位主数据"""
    __tablename__ = 'erp_measurement_units'
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True)
    code = Column(String(50), unique=True, nullable=False)
    name = Column(String(100), nullable=False)
    symbol = Column(String(20))
    category = Column(String(50), default='通用')
    precision = Column(Integer, default=2)
    is_base = Column(Boolean, default=False)
    status = Column(String(20), default='active')
    description = Column(Text)
    created_at = Column(DateTime, default=naive_now)
    updated_at = Column(DateTime, default=naive_now, onupdate=naive_now)

    def to_dict(self):
        return {
            'id': self.id, 'code': self.code, 'name': self.name,
            'symbol': self.symbol, 'category': self.category,
            'precision': self.precision, 'is_base': bool(self.is_base),
            'status': self.status, 'description': self.description,
            'created_at': _iso(self.created_at), 'updated_at': _iso(self.updated_at),
        }


class UnitConversion(db.Model):
    """计量单位换算：from * factor = to"""
    __tablename__ = 'erp_unit_conversions'
    __table_args__ = (
        UniqueConstraint('from_unit_id', 'to_unit_id', name='uq_erp_unit_conversion'),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True)
    from_unit_id = Column(Integer, ForeignKey('erp_measurement_units.id'), nullable=False)
    to_unit_id = Column(Integer, ForeignKey('erp_measurement_units.id'), nullable=False)
    factor = Column(Float, nullable=False, default=1.0)
    status = Column(String(20), default='active')
    remark = Column(Text)
    created_at = Column(DateTime, default=naive_now)

    from_unit = relationship('MeasurementUnit', foreign_keys=[from_unit_id])
    to_unit = relationship('MeasurementUnit', foreign_keys=[to_unit_id])

    def to_dict(self):
        return {
            'id': self.id,
            'from_unit_id': self.from_unit_id,
            'to_unit_id': self.to_unit_id,
            'from_unit_name': self.from_unit.name if self.from_unit else None,
            'to_unit_name': self.to_unit.name if self.to_unit else None,
            'factor': self.factor, 'status': self.status, 'remark': self.remark,
            'created_at': _iso(self.created_at),
        }


class Supplier(db.Model):
    """供应商主数据"""
    __tablename__ = 'erp_suppliers'
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True)
    code = Column(String(50), unique=True, nullable=False)
    name = Column(String(255), nullable=False)
    short_name = Column(String(100))
    supplier_type = Column(String(50), default='production')
    contact = Column(String(100))
    phone = Column(String(50))
    email = Column(String(100))
    address = Column(String(500))
    tax_no = Column(String(100))
    bank = Column(String(100))
    bank_account = Column(String(100))
    payment_terms = Column(String(100))
    lead_time_days = Column(Integer, default=0)
    rating = Column(Integer, default=3)
    status = Column(String(20), default='active')
    qualification_status = Column(String(20), default='none')
    qualified_category_ids = Column(Text)
    business_license_no = Column(String(100))
    license_expiry = Column(DateTime)
    on_time_rate = Column(Float, default=100.0)
    quality_pass_rate = Column(Float, default=100.0)
    remark = Column(Text)
    created_by = Column(Integer, ForeignKey('users.id'))
    created_at = Column(DateTime, default=naive_now)
    updated_at = Column(DateTime, default=naive_now, onupdate=naive_now)

    materials = relationship('SupplierMaterial', backref='supplier', cascade='all, delete-orphan')

    def to_dict(self):
        return {
            'id': self.id, 'code': self.code, 'name': self.name,
            'short_name': self.short_name, 'supplier_type': self.supplier_type,
            'contact': self.contact, 'phone': self.phone, 'email': self.email,
            'address': self.address, 'tax_no': self.tax_no, 'bank': self.bank,
            'bank_account': self.bank_account, 'payment_terms': self.payment_terms,
            'lead_time_days': self.lead_time_days, 'rating': self.rating,
            'status': self.status,
            'qualification_status': self.qualification_status,
            'qualified_category_ids': self.qualified_category_ids,
            'business_license_no': self.business_license_no,
            'license_expiry': _iso(self.license_expiry),
            'on_time_rate': self.on_time_rate,
            'quality_pass_rate': self.quality_pass_rate,
            'remark': self.remark,
            'created_by': self.created_by,
            'created_at': _iso(self.created_at), 'updated_at': _iso(self.updated_at),
        }


class SupplierMaterial(db.Model):
    """供应商供货清单 / 采购价格"""
    __tablename__ = 'erp_supplier_materials'
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True)
    supplier_id = Column(Integer, ForeignKey('erp_suppliers.id'), nullable=False)
    material_id = Column(Integer, ForeignKey('materials.id'), nullable=False)
    supplier_sku = Column(String(100))
    price = Column(Float, default=0.0)
    currency = Column(String(10), default='CNY')
    moq = Column(Float, default=1.0)
    lead_time_days = Column(Integer, default=0)
    effective_from = Column(DateTime, default=naive_now)
    effective_to = Column(DateTime)
    is_preferred = Column(Boolean, default=False)
    status = Column(String(20), default='active')
    remark = Column(Text)
    created_at = Column(DateTime, default=naive_now)
    updated_at = Column(DateTime, default=naive_now, onupdate=naive_now)

    material = relationship('Material')

    def to_dict(self):
        return {
            'id': self.id, 'supplier_id': self.supplier_id,
            'material_id': self.material_id,
            'material_name': self.material.name if self.material else None,
            'material_code': self.material.code if self.material else None,
            'supplier_sku': self.supplier_sku, 'price': self.price,
            'currency': self.currency, 'moq': self.moq,
            'lead_time_days': self.lead_time_days,
            'effective_from': _iso(self.effective_from),
            'effective_to': _iso(self.effective_to),
            'is_preferred': bool(self.is_preferred),
            'status': self.status, 'remark': self.remark,
            'created_at': _iso(self.created_at), 'updated_at': _iso(self.updated_at),
        }


class PurchaseRequisition(db.Model):
    """采购申请单"""
    __tablename__ = 'erp_purchase_requisitions'
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True)
    req_no = Column(String(50), unique=True, nullable=False)
    title = Column(String(255), nullable=False)
    department = Column(String(100))
    requester_id = Column(Integer, ForeignKey('users.id'))
    needed_date = Column(DateTime)
    status = Column(String(20), default='draft')  # draft/pending/approved/rejected/cancelled
    total_amount = Column(Float, default=0.0)
    approved_by = Column(Integer, ForeignKey('users.id'))
    approved_at = Column(DateTime)
    remark = Column(Text)
    created_by = Column(Integer, ForeignKey('users.id'))
    created_at = Column(DateTime, default=naive_now)
    updated_at = Column(DateTime, default=naive_now, onupdate=naive_now)

    items = relationship('PurchaseRequisitionItem', backref='requisition', cascade='all, delete-orphan')

    def to_dict(self, with_items=False):
        data = {
            'id': self.id, 'req_no': self.req_no, 'title': self.title,
            'department': self.department, 'requester_id': self.requester_id,
            'needed_date': _iso(self.needed_date), 'status': self.status,
            'total_amount': self.total_amount, 'approved_by': self.approved_by,
            'approved_at': _iso(self.approved_at), 'remark': self.remark,
            'created_by': self.created_by,
            'created_at': _iso(self.created_at), 'updated_at': _iso(self.updated_at),
        }
        if with_items:
            data['items'] = [i.to_dict() for i in self.items]
        return data


class PurchaseRequisitionItem(db.Model):
    """采购申请明细"""
    __tablename__ = 'erp_purchase_requisition_items'
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True)
    requisition_id = Column(Integer, ForeignKey('erp_purchase_requisitions.id'), nullable=False)
    material_id = Column(Integer, ForeignKey('materials.id'), nullable=False)
    quantity = Column(Float, nullable=False, default=0.0)
    unit_price = Column(Float, default=0.0)
    amount = Column(Float, default=0.0)
    remark = Column(Text)

    material = relationship('Material')

    def to_dict(self):
        return {
            'id': self.id, 'requisition_id': self.requisition_id,
            'material_id': self.material_id,
            'material_name': self.material.name if self.material else None,
            'material_code': self.material.code if self.material else None,
            'unit': self.material.unit if self.material else None,
            'quantity': self.quantity, 'unit_price': self.unit_price,
            'amount': self.amount, 'remark': self.remark,
        }


class PurchaseOrder(db.Model):
    """采购订单"""
    __tablename__ = 'erp_purchase_orders'
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True)
    po_no = Column(String(50), unique=True, nullable=False)
    supplier_id = Column(Integer, ForeignKey('erp_suppliers.id'), nullable=False)
    requisition_id = Column(Integer, ForeignKey('erp_purchase_requisitions.id'))
    order_date = Column(DateTime, default=naive_now)
    expected_date = Column(DateTime)
    status = Column(String(20), default='draft')  # draft/pending/approved/partial/received/rejected/cancelled
    total_amount = Column(Float, default=0.0)
    contract_no = Column(String(100))
    payment_terms = Column(String(100))
    incoterm = Column(String(30))
    buyer_id = Column(Integer, ForeignKey('users.id'))
    confirmed_date = Column(DateTime)
    approved_by = Column(Integer, ForeignKey('users.id'))
    approved_at = Column(DateTime)
    remark = Column(Text)
    created_by = Column(Integer, ForeignKey('users.id'))
    created_at = Column(DateTime, default=naive_now)
    updated_at = Column(DateTime, default=naive_now, onupdate=naive_now)

    supplier = relationship('Supplier')
    items = relationship('PurchaseOrderItem', backref='order', cascade='all, delete-orphan')

    def to_dict(self, with_items=False):
        data = {
            'id': self.id, 'po_no': self.po_no, 'supplier_id': self.supplier_id,
            'supplier_name': self.supplier.name if self.supplier else None,
            'requisition_id': self.requisition_id,
            'order_date': _iso(self.order_date), 'expected_date': _iso(self.expected_date),
            'status': self.status, 'total_amount': self.total_amount,
            'contract_no': self.contract_no, 'payment_terms': self.payment_terms,
            'incoterm': self.incoterm, 'buyer_id': self.buyer_id,
            'confirmed_date': _iso(self.confirmed_date),
            'approved_by': self.approved_by, 'approved_at': _iso(self.approved_at),
            'remark': self.remark, 'created_by': self.created_by,
            'created_at': _iso(self.created_at), 'updated_at': _iso(self.updated_at),
        }
        if with_items:
            data['items'] = [i.to_dict() for i in self.items]
        return data


class PurchaseOrderItem(db.Model):
    """采购订单明细"""
    __tablename__ = 'erp_purchase_order_items'
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True)
    order_id = Column(Integer, ForeignKey('erp_purchase_orders.id'), nullable=False)
    material_id = Column(Integer, ForeignKey('materials.id'), nullable=False)
    quantity = Column(Float, nullable=False, default=0.0)
    received_quantity = Column(Float, default=0.0)
    inspected_quantity = Column(Float, default=0.0)
    rejected_quantity = Column(Float, default=0.0)
    unit_price = Column(Float, default=0.0)
    tax_rate = Column(Float, default=0.0)
    amount = Column(Float, default=0.0)
    remark = Column(Text)

    material = relationship('Material')

    def to_dict(self):
        return {
            'id': self.id, 'order_id': self.order_id, 'material_id': self.material_id,
            'material_name': self.material.name if self.material else None,
            'material_code': self.material.code if self.material else None,
            'unit': self.material.unit if self.material else None,
            'quantity': self.quantity, 'received_quantity': self.received_quantity,
            'inspected_quantity': self.inspected_quantity,
            'rejected_quantity': self.rejected_quantity,
            'unit_price': self.unit_price, 'tax_rate': self.tax_rate,
            'amount': self.amount, 'remark': self.remark,
        }


class GoodsReceipt(db.Model):
    """采购收货单"""
    __tablename__ = 'erp_goods_receipts'
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True)
    gr_no = Column(String(50), unique=True, nullable=False)
    order_id = Column(Integer, ForeignKey('erp_purchase_orders.id'), nullable=False)
    supplier_id = Column(Integer, ForeignKey('erp_suppliers.id'))
    warehouse_id = Column(Integer, ForeignKey('warehouses.id'), nullable=False)
    receipt_date = Column(DateTime, default=naive_now)
    status = Column(String(20), default='confirmed')
    total_amount = Column(Float, default=0.0)
    remark = Column(Text)
    created_by = Column(Integer, ForeignKey('users.id'))
    created_at = Column(DateTime, default=naive_now)

    items = relationship('GoodsReceiptItem', backref='receipt', cascade='all, delete-orphan')

    def to_dict(self, with_items=False):
        data = {
            'id': self.id, 'gr_no': self.gr_no, 'order_id': self.order_id,
            'supplier_id': self.supplier_id, 'warehouse_id': self.warehouse_id,
            'receipt_date': _iso(self.receipt_date), 'status': self.status,
            'total_amount': self.total_amount, 'remark': self.remark,
            'created_by': self.created_by, 'created_at': _iso(self.created_at),
        }
        if with_items:
            data['items'] = [i.to_dict() for i in self.items]
        return data


class GoodsReceiptItem(db.Model):
    """采购收货明细"""
    __tablename__ = 'erp_goods_receipt_items'
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True)
    receipt_id = Column(Integer, ForeignKey('erp_goods_receipts.id'), nullable=False)
    order_item_id = Column(Integer, ForeignKey('erp_purchase_order_items.id'))
    material_id = Column(Integer, ForeignKey('materials.id'), nullable=False)
    location_id = Column(Integer, ForeignKey('locations.id'))
    batch_no = Column(String(100))
    quantity = Column(Float, nullable=False, default=0.0)
    unit_cost = Column(Float, default=0.0)
    amount = Column(Float, default=0.0)

    material = relationship('Material')
    location = relationship('Location')

    def to_dict(self):
        return {
            'id': self.id, 'receipt_id': self.receipt_id,
            'order_item_id': self.order_item_id, 'material_id': self.material_id,
            'material_name': self.material.name if self.material else None,
            'material_code': self.material.code if self.material else None,
            'location_id': self.location_id,
            'location_name': self.location.name if self.location else None,
            'batch_no': self.batch_no, 'quantity': self.quantity,
            'unit_cost': self.unit_cost, 'amount': self.amount,
        }


class SalesOrder(db.Model):
    """销售订单"""
    __tablename__ = 'erp_sales_orders'
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True)
    so_no = Column(String(50), unique=True, nullable=False)
    customer = Column(String(255), nullable=False)
    customer_contact = Column(String(100))
    warehouse_id = Column(Integer, ForeignKey('warehouses.id'))
    order_date = Column(DateTime, default=naive_now)
    delivery_date = Column(DateTime)
    status = Column(String(20), default='draft')  # draft/pending/approved/partial/shipped/rejected/cancelled
    total_amount = Column(Float, default=0.0)
    approved_by = Column(Integer, ForeignKey('users.id'))
    approved_at = Column(DateTime)
    remark = Column(Text)
    created_by = Column(Integer, ForeignKey('users.id'))
    created_at = Column(DateTime, default=naive_now)
    updated_at = Column(DateTime, default=naive_now, onupdate=naive_now)

    items = relationship('SalesOrderItem', backref='order', cascade='all, delete-orphan')

    def to_dict(self, with_items=False):
        data = {
            'id': self.id, 'so_no': self.so_no, 'customer': self.customer,
            'customer_contact': self.customer_contact,
            'warehouse_id': self.warehouse_id,
            'order_date': _iso(self.order_date), 'delivery_date': _iso(self.delivery_date),
            'status': self.status, 'total_amount': self.total_amount,
            'approved_by': self.approved_by, 'approved_at': _iso(self.approved_at),
            'remark': self.remark, 'created_by': self.created_by,
            'created_at': _iso(self.created_at), 'updated_at': _iso(self.updated_at),
        }
        if with_items:
            data['items'] = [i.to_dict() for i in self.items]
        return data


class SalesOrderItem(db.Model):
    """销售订单明细"""
    __tablename__ = 'erp_sales_order_items'
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True)
    order_id = Column(Integer, ForeignKey('erp_sales_orders.id'), nullable=False)
    material_id = Column(Integer, ForeignKey('materials.id'), nullable=False)
    quantity = Column(Float, nullable=False, default=0.0)
    shipped_quantity = Column(Float, default=0.0)
    unit_price = Column(Float, default=0.0)
    amount = Column(Float, default=0.0)
    remark = Column(Text)

    material = relationship('Material')

    def to_dict(self):
        return {
            'id': self.id, 'order_id': self.order_id, 'material_id': self.material_id,
            'material_name': self.material.name if self.material else None,
            'material_code': self.material.code if self.material else None,
            'unit': self.material.unit if self.material else None,
            'quantity': self.quantity, 'shipped_quantity': self.shipped_quantity,
            'unit_price': self.unit_price, 'amount': self.amount, 'remark': self.remark,
        }


class DeliveryNote(db.Model):
    """销售发货单"""
    __tablename__ = 'erp_delivery_notes'
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True)
    dn_no = Column(String(50), unique=True, nullable=False)
    order_id = Column(Integer, ForeignKey('erp_sales_orders.id'), nullable=False)
    warehouse_id = Column(Integer, ForeignKey('warehouses.id'), nullable=False)
    delivery_date = Column(DateTime, default=naive_now)
    status = Column(String(20), default='confirmed')
    total_amount = Column(Float, default=0.0)
    remark = Column(Text)
    created_by = Column(Integer, ForeignKey('users.id'))
    created_at = Column(DateTime, default=naive_now)

    items = relationship('DeliveryNoteItem', backref='delivery', cascade='all, delete-orphan')

    def to_dict(self, with_items=False):
        data = {
            'id': self.id, 'dn_no': self.dn_no, 'order_id': self.order_id,
            'warehouse_id': self.warehouse_id,
            'delivery_date': _iso(self.delivery_date), 'status': self.status,
            'total_amount': self.total_amount, 'remark': self.remark,
            'created_by': self.created_by, 'created_at': _iso(self.created_at),
        }
        if with_items:
            data['items'] = [i.to_dict() for i in self.items]
        return data


class DeliveryNoteItem(db.Model):
    """销售发货明细"""
    __tablename__ = 'erp_delivery_note_items'
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True)
    delivery_id = Column(Integer, ForeignKey('erp_delivery_notes.id'), nullable=False)
    order_item_id = Column(Integer, ForeignKey('erp_sales_order_items.id'))
    material_id = Column(Integer, ForeignKey('materials.id'), nullable=False)
    location_id = Column(Integer, ForeignKey('locations.id'))
    batch_no = Column(String(100))
    quantity = Column(Float, nullable=False, default=0.0)
    unit_cost = Column(Float, default=0.0)
    amount = Column(Float, default=0.0)

    material = relationship('Material')
    location = relationship('Location')

    def to_dict(self):
        return {
            'id': self.id, 'delivery_id': self.delivery_id,
            'order_item_id': self.order_item_id, 'material_id': self.material_id,
            'material_name': self.material.name if self.material else None,
            'material_code': self.material.code if self.material else None,
            'location_id': self.location_id,
            'location_name': self.location.name if self.location else None,
            'batch_no': self.batch_no, 'quantity': self.quantity,
            'unit_cost': self.unit_cost, 'amount': self.amount,
        }


class MaterialBatch(db.Model):
    """物料批次 / 效期管理"""
    __tablename__ = 'erp_material_batches'
    __table_args__ = (
        UniqueConstraint('material_id', 'batch_no', 'warehouse_id', 'location_id',
                         name='uq_erp_material_batch_loc'),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True)
    material_id = Column(Integer, ForeignKey('materials.id'), nullable=False)
    batch_no = Column(String(100), nullable=False)
    warehouse_id = Column(Integer, ForeignKey('warehouses.id'))
    location_id = Column(Integer, ForeignKey('locations.id'))
    quantity = Column(Float, default=0.0)
    manufacture_date = Column(DateTime)
    expiry_date = Column(DateTime)
    status = Column(String(20), default='active')  # active/expired/blocked/scrapped/recalled
    supplier_id = Column(Integer, ForeignKey('erp_suppliers.id'))
    supplier_lot_no = Column(String(100))
    qc_status = Column(String(20), default='released')  # pending/released/blocked/nonconforming
    lock_status = Column(String(20), default='none')  # none/quality_hold/recall/expiry_hold
    msl_level = Column(Integer)
    bake_hours = Column(Float)
    bake_expiry_at = Column(DateTime)
    coa_url = Column(String(500))
    rohs_report_url = Column(String(500))
    inspection_id = Column(Integer, ForeignKey('erp_inspections.id'))
    remark = Column(Text)
    created_at = Column(DateTime, default=naive_now)
    updated_at = Column(DateTime, default=naive_now, onupdate=naive_now)

    material = relationship('Material')
    warehouse = relationship('Warehouse')
    location = relationship('Location')

    def to_dict(self):
        days_left = None
        if self.expiry_date:
            days_left = (self.expiry_date - naive_now()).days
        return {
            'id': self.id, 'material_id': self.material_id,
            'material_name': self.material.name if self.material else None,
            'material_code': self.material.code if self.material else None,
            'batch_no': self.batch_no, 'warehouse_id': self.warehouse_id,
            'warehouse_name': self.warehouse.name if self.warehouse else None,
            'location_id': self.location_id, 'quantity': self.quantity,
            'manufacture_date': _iso(self.manufacture_date),
            'expiry_date': _iso(self.expiry_date), 'days_left': days_left,
            'status': self.status,
            'supplier_id': self.supplier_id, 'supplier_lot_no': self.supplier_lot_no,
            'qc_status': self.qc_status, 'lock_status': self.lock_status,
            'msl_level': self.msl_level, 'bake_hours': self.bake_hours,
            'bake_expiry_at': _iso(self.bake_expiry_at),
            'coa_url': self.coa_url, 'rohs_report_url': self.rohs_report_url,
            'inspection_id': self.inspection_id,
            'remark': self.remark,
            'created_at': _iso(self.created_at), 'updated_at': _iso(self.updated_at),
        }


class StockReservation(db.Model):
    """库存预留（订单锁定的可用量）"""
    __tablename__ = 'erp_stock_reservations'
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True)
    material_id = Column(Integer, ForeignKey('materials.id'), nullable=False)
    warehouse_id = Column(Integer, ForeignKey('warehouses.id'))
    location_id = Column(Integer, ForeignKey('locations.id'))
    quantity = Column(Float, nullable=False, default=0.0)
    reference_type = Column(String(50), default='sales_order')
    reference_no = Column(String(100))
    status = Column(String(20), default='active')  # active/fulfilled/released
    remark = Column(Text)
    created_by = Column(Integer, ForeignKey('users.id'))
    created_at = Column(DateTime, default=naive_now)
    updated_at = Column(DateTime, default=naive_now, onupdate=naive_now)

    material = relationship('Material')
    warehouse = relationship('Warehouse')

    def to_dict(self):
        return {
            'id': self.id, 'material_id': self.material_id,
            'material_name': self.material.name if self.material else None,
            'material_code': self.material.code if self.material else None,
            'warehouse_id': self.warehouse_id,
            'warehouse_name': self.warehouse.name if self.warehouse else None,
            'location_id': self.location_id, 'quantity': self.quantity,
            'reference_type': self.reference_type, 'reference_no': self.reference_no,
            'status': self.status, 'remark': self.remark,
            'created_by': self.created_by,
            'created_at': _iso(self.created_at), 'updated_at': _iso(self.updated_at),
        }


class MaterialBom(db.Model):
    """物料清单 BOM 头"""
    __tablename__ = 'erp_material_boms'
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True)
    bom_no = Column(String(50), unique=True, nullable=False)
    name = Column(String(255), nullable=False)
    product_material_id = Column(Integer, ForeignKey('materials.id'), nullable=False)
    version = Column(String(20), default='1.0')
    ecn_no = Column(String(50))
    effective_from = Column(DateTime, default=naive_now)
    effective_to = Column(DateTime)
    base_qty = Column(Float, default=1.0)
    bom_level = Column(Integer, default=1)
    status = Column(String(20), default='active')
    approved_by = Column(Integer, ForeignKey('users.id'))
    approved_at = Column(DateTime)
    remark = Column(Text)
    created_by = Column(Integer, ForeignKey('users.id'))
    created_at = Column(DateTime, default=naive_now)
    updated_at = Column(DateTime, default=naive_now, onupdate=naive_now)

    product_material = relationship('Material', foreign_keys=[product_material_id])
    items = relationship('MaterialBomItem', backref='bom', cascade='all, delete-orphan')

    def to_dict(self, with_items=False):
        data = {
            'id': self.id, 'bom_no': self.bom_no, 'name': self.name,
            'product_material_id': self.product_material_id,
            'product_material_name': self.product_material.name if self.product_material else None,
            'product_material_code': self.product_material.code if self.product_material else None,
            'version': self.version, 'ecn_no': self.ecn_no,
            'effective_from': _iso(self.effective_from),
            'effective_to': _iso(self.effective_to),
            'base_qty': self.base_qty, 'bom_level': self.bom_level,
            'status': self.status,
            'approved_by': self.approved_by, 'approved_at': _iso(self.approved_at),
            'remark': self.remark, 'created_by': self.created_by,
            'created_at': _iso(self.created_at), 'updated_at': _iso(self.updated_at),
        }
        if with_items:
            data['items'] = [i.to_dict() for i in self.items]
        return data


class MaterialBomItem(db.Model):
    """BOM 明细"""
    __tablename__ = 'erp_material_bom_items'
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True)
    bom_id = Column(Integer, ForeignKey('erp_material_boms.id'), nullable=False)
    material_id = Column(Integer, ForeignKey('materials.id'), nullable=False)
    quantity = Column(Float, nullable=False, default=1.0)
    unit = Column(String(20))
    loss_rate = Column(Float, default=0.0)
    position_no = Column(String(50))
    is_key = Column(Boolean, default=False)
    substitute_group = Column(String(50))
    phase_in_date = Column(DateTime)
    phase_out_date = Column(DateTime)
    version_id = Column(Integer, ForeignKey('erp_material_versions.id'))
    remark = Column(Text)

    material = relationship('Material')

    def to_dict(self):
        return {
            'id': self.id, 'bom_id': self.bom_id, 'material_id': self.material_id,
            'material_name': self.material.name if self.material else None,
            'material_code': self.material.code if self.material else None,
            'quantity': self.quantity, 'unit': self.unit,
            'loss_rate': self.loss_rate,
            'position_no': self.position_no, 'is_key': bool(self.is_key),
            'substitute_group': self.substitute_group,
            'phase_in_date': _iso(self.phase_in_date),
            'phase_out_date': _iso(self.phase_out_date),
            'version_id': self.version_id,
            'remark': self.remark,
        }
