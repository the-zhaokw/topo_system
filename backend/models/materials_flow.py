# -*- coding: utf-8 -*-
"""
物料全链路扩展模型（主数据 / 版本替代 / 库存单据 / 报废 / 追溯 / 预警 / 审批）
============================================================================
对应 docs/material_system_comprehensive_plan.md v2.0 §4–§11、§13–§14、§17。

设计约束：
- 与既有 28 张物料表并存，全部使用 erp_ 前缀；
- 字段口径：数量 Numeric(18,3)、单价 Numeric(18,4)、金额 Numeric(18,2)、
  时间统一北京日历 naive DATETIME；
- 不使用 SQLite 专有语法，兼容 MySQL 8.0 InnoDB + utf8mb4。
"""

import json
from datetime import datetime

from sqlalchemy import (
    Boolean, Column, DateTime, ForeignKey, Index, Integer, Numeric, String, Text,
    UniqueConstraint,
)

from config.extensions import db
from utils.time_utils import to_utc_iso, naive_now


def _iso(value):
    return to_utc_iso(value) if value else None


def _float(value):
    return float(value) if value is not None else 0.0


def _json_loads(value):
    if value is None or value == '':
        return None
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return value


class MaterialModelMixin:
    """通用序列化：自动输出全部列，DATETIME 统一 to_utc_iso，Numeric 转 float。"""

    def to_dict(self):
        result = {}
        for col in self.__table__.columns:
            value = getattr(self, col.name)
            if isinstance(value, datetime):
                value = _iso(value)
            elif hasattr(value, 'quantize'):
                value = float(value)
            result[col.name] = value
        return result


# ===========================================================================
# 模块一/二：分类编码、规格参数模板与物料参数值
# ===========================================================================
class SpecTemplate(MaterialModelMixin, db.Model):
    __tablename__ = 'erp_spec_templates'
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True)
    code = Column(String(50), unique=True, nullable=False)
    name = Column(String(100), nullable=False)
    category_id = Column(Integer, ForeignKey('material_categories.id'))
    status = Column(String(20), default='active', nullable=False)
    description = Column(Text)
    created_at = Column(DateTime, default=naive_now)
    updated_at = Column(DateTime, default=naive_now, onupdate=naive_now)

    fields = db.relationship('SpecField', backref='template', cascade='all, delete-orphan')


class SpecField(MaterialModelMixin, db.Model):
    __tablename__ = 'erp_spec_fields'
    __table_args__ = (
        UniqueConstraint('template_id', 'field_code', name='uq_erp_spec_field_code'),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True)
    template_id = Column(Integer, ForeignKey('erp_spec_templates.id'), nullable=False)
    field_code = Column(String(50), nullable=False)
    field_name = Column(String(100), nullable=False)
    data_type = Column(String(20), default='string', nullable=False)  # number/string/boolean/enum/range
    unit = Column(String(30))
    tolerance = Column(String(50))
    required = Column(Boolean, default=False)
    is_key = Column(Boolean, default=False)
    check_method = Column(String(100))
    enum_options = Column(Text)  # JSON 数组
    sort_order = Column(Integer, default=0)
    status = Column(String(20), default='active')
    created_at = Column(DateTime, default=naive_now)
    updated_at = Column(DateTime, default=naive_now, onupdate=naive_now)


class SpecValue(MaterialModelMixin, db.Model):
    __tablename__ = 'erp_spec_values'
    __table_args__ = (
        UniqueConstraint('material_id', 'field_id', 'version_id',
                         name='uq_erp_spec_value_scope'),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True)
    material_id = Column(Integer, ForeignKey('materials.id'), nullable=False)
    field_id = Column(Integer, ForeignKey('erp_spec_fields.id'), nullable=False)
    value_text = Column(String(500))
    value_num = Column(Numeric(18, 4))
    value_min = Column(Numeric(18, 4))
    value_max = Column(Numeric(18, 4))
    unit = Column(String(30))
    # 0 表示物料级通用参数，非 0 时逻辑指向 erp_material_versions.id（不设数据库级 FK 以支持 0 哨兵值）
    version_id = Column(Integer, default=0, nullable=False)
    effective_from = Column(DateTime, default=naive_now)
    created_at = Column(DateTime, default=naive_now)
    updated_at = Column(DateTime, default=naive_now, onupdate=naive_now)

    field = db.relationship('SpecField')


# ===========================================================================
# 模块三：版本与替代关系
# ===========================================================================
class MaterialVersion(MaterialModelMixin, db.Model):
    __tablename__ = 'erp_material_versions'
    __table_args__ = (
        UniqueConstraint('material_id', 'version_no', name='uq_erp_material_version_no'),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True)
    material_id = Column(Integer, ForeignKey('materials.id'), nullable=False)
    version_no = Column(String(20), nullable=False)
    ecn_no = Column(String(50))
    change_reason = Column(Text)
    spec_snapshot = Column(Text)  # JSON
    effective_from = Column(DateTime, default=naive_now, nullable=False)
    effective_to = Column(DateTime)
    status = Column(String(20), default='draft', nullable=False)
    approved_by = Column(Integer, ForeignKey('users.id'))
    approved_at = Column(DateTime)
    created_by = Column(Integer, ForeignKey('users.id'))
    created_at = Column(DateTime, default=naive_now)
    updated_at = Column(DateTime, default=naive_now, onupdate=naive_now)

    def to_dict(self):
        data = super().to_dict()
        data['spec_snapshot'] = _json_loads(self.spec_snapshot)
        return data


class MaterialSubstitute(MaterialModelMixin, db.Model):
    __tablename__ = 'erp_material_substitutes'
    __table_args__ = (
        UniqueConstraint('source_material_id', 'target_material_id',
                         'source_version_id', 'effective_from',
                         name='uq_erp_material_substitute'),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True)
    source_material_id = Column(Integer, ForeignKey('materials.id'), nullable=False)
    source_version_id = Column(Integer, ForeignKey('erp_material_versions.id'))
    target_material_id = Column(Integer, ForeignKey('materials.id'), nullable=False)
    target_version_id = Column(Integer, ForeignKey('erp_material_versions.id'))
    substitute_type = Column(String(20), default='full', nullable=False)
    replace_ratio = Column(Numeric(18, 6), default=1, nullable=False)
    priority = Column(Integer, default=1)
    condition_desc = Column(Text)
    effective_from = Column(DateTime, default=naive_now, nullable=False)
    effective_to = Column(DateTime)
    status = Column(String(20), default='draft', nullable=False)
    approved_by = Column(Integer, ForeignKey('users.id'))
    approved_at = Column(DateTime)
    created_by = Column(Integer, ForeignKey('users.id'))
    created_at = Column(DateTime, default=naive_now)
    updated_at = Column(DateTime, default=naive_now, onupdate=naive_now)


# ===========================================================================
# 模块五：供应商资质、阶梯价、采购订单变更
# ===========================================================================
class SupplierQualification(MaterialModelMixin, db.Model):
    __tablename__ = 'erp_supplier_qualifications'
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True)
    supplier_id = Column(Integer, ForeignKey('erp_suppliers.id'), nullable=False)
    cert_type = Column(String(50), nullable=False)
    cert_no = Column(String(100))
    issuer = Column(String(150))
    issued_at = Column(DateTime)
    expiry_at = Column(DateTime)
    attachment_url = Column(String(500))
    status = Column(String(20), default='valid', nullable=False)
    created_at = Column(DateTime, default=naive_now)
    updated_at = Column(DateTime, default=naive_now, onupdate=naive_now)


class SupplierPriceTier(MaterialModelMixin, db.Model):
    __tablename__ = 'erp_supplier_price_tiers'
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True)
    supplier_material_id = Column(Integer, ForeignKey('erp_supplier_materials.id'), nullable=False)
    min_qty = Column(Numeric(18, 3), default=0, nullable=False)
    max_qty = Column(Numeric(18, 3))
    unit_price = Column(Numeric(18, 4), nullable=False)
    effective_from = Column(DateTime, default=naive_now)
    effective_to = Column(DateTime)
    status = Column(String(20), default='active')
    created_at = Column(DateTime, default=naive_now)
    updated_at = Column(DateTime, default=naive_now, onupdate=naive_now)


class PurchaseOrderChange(MaterialModelMixin, db.Model):
    __tablename__ = 'erp_purchase_order_changes'
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True)
    order_id = Column(Integer, ForeignKey('erp_purchase_orders.id'), nullable=False)
    change_no = Column(String(50), unique=True, nullable=False)
    change_type = Column(String(30), nullable=False)  # quantity/price/delivery
    before_json = Column(Text)
    after_json = Column(Text)
    reason = Column(Text)
    status = Column(String(20), default='pending')
    approved_by = Column(Integer, ForeignKey('users.id'))
    approved_at = Column(DateTime)
    created_by = Column(Integer, ForeignKey('users.id'))
    created_at = Column(DateTime, default=naive_now)

    def to_dict(self):
        data = super().to_dict()
        data['before_json'] = _json_loads(self.before_json)
        data['after_json'] = _json_loads(self.after_json)
        return data


# ===========================================================================
# 模块七：统一库存单据（入库/领用/出库/退料/调拨/盘点调整）
# ===========================================================================
class StockDocument(MaterialModelMixin, db.Model):
    __tablename__ = 'erp_stock_documents'
    __table_args__ = (
        Index('ix_erp_stock_doc_type_status', 'doc_type', 'status'),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True)
    doc_no = Column(String(50), unique=True, nullable=False)
    doc_type = Column(String(20), nullable=False)   # inbound/issue/outbound/return/transfer/adjustment/scrap
    biz_type = Column(String(30), nullable=False)
    status = Column(String(20), default='draft', nullable=False)
    source_type = Column(String(50))
    source_no = Column(String(100))
    from_warehouse_id = Column(Integer, ForeignKey('warehouses.id'))
    to_warehouse_id = Column(Integer, ForeignKey('warehouses.id'))
    department = Column(String(100))
    project_id = Column(Integer)
    work_order_no = Column(String(100))
    handler_id = Column(Integer, ForeignKey('users.id'))
    approved_by = Column(Integer, ForeignKey('users.id'))
    approved_at = Column(DateTime)
    completed_at = Column(DateTime)
    reversal_of = Column(Integer, ForeignKey('erp_stock_documents.id'))
    idempotency_key = Column(String(100), unique=True)
    remark = Column(Text)
    created_by = Column(Integer, ForeignKey('users.id'))
    created_at = Column(DateTime, default=naive_now)
    updated_at = Column(DateTime, default=naive_now, onupdate=naive_now)

    items = db.relationship('StockDocumentItem', backref='document', cascade='all, delete-orphan')


class StockDocumentItem(MaterialModelMixin, db.Model):
    __tablename__ = 'erp_stock_document_items'
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True)
    document_id = Column(Integer, ForeignKey('erp_stock_documents.id'), nullable=False)
    line_no = Column(Integer, default=1)
    material_id = Column(Integer, ForeignKey('materials.id'), nullable=False)
    requested_material_id = Column(Integer, ForeignKey('materials.id'))
    from_location_id = Column(Integer, ForeignKey('locations.id'))
    to_location_id = Column(Integer, ForeignKey('locations.id'))
    batch_no = Column(String(100))
    serial_numbers = Column(Text)  # JSON 数组
    quantity = Column(Numeric(18, 3), nullable=False)
    done_quantity = Column(Numeric(18, 3), default=0)
    unit_cost = Column(Numeric(18, 4), default=0)
    amount = Column(Numeric(18, 2), default=0)
    inspection_id = Column(Integer)
    qc_result = Column(String(20))
    reason = Column(Text)
    remark = Column(Text)
    created_at = Column(DateTime, default=naive_now)
    updated_at = Column(DateTime, default=naive_now, onupdate=naive_now)

    def to_dict(self):
        data = super().to_dict()
        data['serial_numbers'] = _json_loads(self.serial_numbers) or []
        return data


# ===========================================================================
# 模块七：报废单
# ===========================================================================
class ScrapOrder(MaterialModelMixin, db.Model):
    __tablename__ = 'erp_scrap_orders'
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True)
    scrap_no = Column(String(50), unique=True, nullable=False)
    reason_type = Column(String(30), nullable=False)
    source_type = Column(String(50))
    source_no = Column(String(100))
    status = Column(String(20), default='draft', nullable=False)
    technical_assessment = Column(Text)
    assessor_id = Column(Integer, ForeignKey('users.id'))
    assessed_at = Column(DateTime)
    recovery_value = Column(Numeric(18, 2), default=0)
    disposal_method = Column(String(30))
    approved_by = Column(Integer, ForeignKey('users.id'))
    approved_at = Column(DateTime)
    disposed_by = Column(Integer, ForeignKey('users.id'))
    disposed_at = Column(DateTime)
    financial_posted = Column(Boolean, default=False)
    remark = Column(Text)
    created_by = Column(Integer, ForeignKey('users.id'))
    created_at = Column(DateTime, default=naive_now)
    updated_at = Column(DateTime, default=naive_now, onupdate=naive_now)

    items = db.relationship('ScrapItem', backref='scrap_order', cascade='all, delete-orphan')


class ScrapItem(MaterialModelMixin, db.Model):
    __tablename__ = 'erp_scrap_items'
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True)
    scrap_id = Column(Integer, ForeignKey('erp_scrap_orders.id'), nullable=False)
    material_id = Column(Integer, ForeignKey('materials.id'), nullable=False)
    warehouse_id = Column(Integer, ForeignKey('warehouses.id'))
    location_id = Column(Integer, ForeignKey('locations.id'))
    batch_no = Column(String(100))
    serial_numbers = Column(Text)
    quantity = Column(Numeric(18, 3), nullable=False)
    unit_cost = Column(Numeric(18, 4), default=0)
    total_cost = Column(Numeric(18, 2), default=0)
    reason = Column(Text)

    def to_dict(self):
        data = super().to_dict()
        data['serial_numbers'] = _json_loads(self.serial_numbers) or []
        return data


# ===========================================================================
# 模块八：SN 绑定与不可变事件流水
# ===========================================================================
class SnBinding(MaterialModelMixin, db.Model):
    __tablename__ = 'erp_sn_bindings'
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True)
    serial_number = Column(String(100), nullable=False, index=True)
    parent_sn = Column(String(100))
    binding_type = Column(String(30), default='assembly')  # assembly/order/project/customer/rma
    related_type = Column(String(50))
    related_no = Column(String(100))
    status = Column(String(20), default='active', nullable=False)
    created_at = Column(DateTime, default=naive_now)
    released_at = Column(DateTime)


class SnEvent(MaterialModelMixin, db.Model):
    __tablename__ = 'erp_sn_events'
    __table_args__ = (
        Index('ix_erp_sn_events_sn_time', 'serial_number', 'event_time'),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True)
    serial_number = Column(String(100), nullable=False, index=True)
    event_type = Column(String(30), nullable=False)
    doc_type = Column(String(30))
    doc_no = Column(String(100))
    from_status = Column(String(20))
    to_status = Column(String(20))
    from_location = Column(String(100))
    to_location = Column(String(100))
    operator_id = Column(Integer, ForeignKey('users.id'))
    event_time = Column(DateTime, default=naive_now, nullable=False)
    detail = Column(Text)


# ===========================================================================
# 模块十：预警规则与预警实例
# ===========================================================================
class AlertRule(MaterialModelMixin, db.Model):
    __tablename__ = 'erp_alert_rules'
    __table_args__ = (
        UniqueConstraint('rule_code', 'scope_type', 'scope_id',
                         name='uq_erp_alert_rule_scope'),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True)
    rule_code = Column(String(50), nullable=False)
    rule_name = Column(String(100), nullable=False)
    scope_type = Column(String(20), default='global', nullable=False)  # global/category/material/warehouse
    scope_id = Column(Integer, default=0)
    threshold_json = Column(Text)  # JSON
    severity = Column(String(20), default='warning')
    enabled = Column(Boolean, default=True)
    notify_roles = Column(Text)  # JSON 数组
    cooldown_hours = Column(Integer, default=24)
    created_at = Column(DateTime, default=naive_now)
    updated_at = Column(DateTime, default=naive_now, onupdate=naive_now)

    def to_dict(self):
        data = super().to_dict()
        data['threshold_json'] = _json_loads(self.threshold_json) or {}
        data['notify_roles'] = _json_loads(self.notify_roles) or []
        return data


class InventoryAlert(MaterialModelMixin, db.Model):
    __tablename__ = 'erp_inventory_alerts'
    __table_args__ = (
        Index('ix_erp_inventory_alerts_status_type', 'status', 'alert_type'),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True)
    rule_code = Column(String(50), nullable=False)
    alert_type = Column(String(30), nullable=False)
    severity = Column(String(20), default='warning', nullable=False)
    material_id = Column(Integer, ForeignKey('materials.id'))
    warehouse_id = Column(Integer, ForeignKey('warehouses.id'))
    location_id = Column(Integer, ForeignKey('locations.id'))
    batch_no = Column(String(100))
    current_value = Column(Numeric(18, 3))
    threshold_value = Column(Numeric(18, 3))
    status = Column(String(20), default='active', nullable=False)
    title = Column(String(255))
    message = Column(Text)
    first_triggered_at = Column(DateTime, default=naive_now)
    last_triggered_at = Column(DateTime, default=naive_now)
    acknowledged_by = Column(Integer, ForeignKey('users.id'))
    acknowledged_at = Column(DateTime)
    resolved_by = Column(Integer, ForeignKey('users.id'))
    resolved_at = Column(DateTime)
    resolve_note = Column(Text)
    doc_no = Column(String(100))


# ===========================================================================
# 模块十一：分级审批流引擎
# ===========================================================================
class ApprovalFlow(MaterialModelMixin, db.Model):
    __tablename__ = 'erp_approval_flows'
    __table_args__ = (
        UniqueConstraint('flow_code', 'version', name='uq_erp_approval_flow_version'),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True)
    flow_code = Column(String(50), nullable=False)
    doc_type = Column(String(50), nullable=False)
    name = Column(String(100))
    conditions_json = Column(Text)  # JSON: steps + amount_rules
    enabled = Column(Boolean, default=True)
    version = Column(Integer, default=1)
    created_at = Column(DateTime, default=naive_now)
    updated_at = Column(DateTime, default=naive_now, onupdate=naive_now)

    def to_dict(self):
        data = super().to_dict()
        data['conditions_json'] = _json_loads(self.conditions_json) or {}
        return data


class ApprovalInstance(MaterialModelMixin, db.Model):
    __tablename__ = 'erp_approval_instances'
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True)
    flow_id = Column(Integer, ForeignKey('erp_approval_flows.id'))
    doc_type = Column(String(50), nullable=False)
    doc_id = Column(Integer, nullable=False)
    doc_no = Column(String(100))
    amount = Column(Numeric(18, 2), default=0)
    initiator_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    current_step = Column(Integer, default=1)
    status = Column(String(20), default='running', nullable=False)
    started_at = Column(DateTime, default=naive_now)
    finished_at = Column(DateTime)

    steps = db.relationship('ApprovalStep', backref='instance', cascade='all, delete-orphan')


class ApprovalStep(MaterialModelMixin, db.Model):
    __tablename__ = 'erp_approval_steps'
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True)
    instance_id = Column(Integer, ForeignKey('erp_approval_instances.id'), nullable=False)
    step_no = Column(Integer, nullable=False)
    approver_role = Column(String(50))
    approver_id = Column(Integer, ForeignKey('users.id'))
    delegate_from = Column(Integer, ForeignKey('users.id'))
    mode = Column(String(20), default='single')  # single/any/all
    status = Column(String(20), default='waiting', nullable=False)
    comment = Column(Text)
    acted_at = Column(DateTime)
    deadline_at = Column(DateTime)


class UserWarehouseScope(db.Model):
    """用户仓库行级授权范围（§15.3）：无记录表示不启用行级限制（向后兼容）。"""
    __tablename__ = 'erp_user_warehouse_scopes'
    __table_args__ = (
        UniqueConstraint('user_id', 'warehouse_id', name='uq_erp_user_warehouse_scope'),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'), nullable=False)
    warehouse_id = Column(Integer, ForeignKey('warehouses.id'), nullable=False)
    scope_type = Column(String(20), default='all')  # view / operate / all
    created_at = Column(DateTime, default=naive_now)

    def to_dict(self):
        return {
            'id': self.id, 'user_id': self.user_id,
            'warehouse_id': self.warehouse_id, 'scope_type': self.scope_type,
        }
