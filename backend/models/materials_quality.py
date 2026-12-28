# -*- coding: utf-8 -*-
"""
物料质量与不合格品处理模型（IQC / IPQC / OQC / NC / MRB）
=========================================================
对应 docs/material_system_comprehensive_plan.md v2.0 §12。
"""

import json
from datetime import datetime

from sqlalchemy import (
    Column, DateTime, ForeignKey, Index, Integer, Numeric, String, Text,
)

from config.extensions import db
from utils.time_utils import to_utc_iso, naive_now
from models.materials_flow import MaterialModelMixin


def _iso(value):
    return to_utc_iso(value) if value else None


def _json_loads(value):
    if value is None or value == '':
        return None
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return value


class Inspection(MaterialModelMixin, db.Model):
    __tablename__ = 'erp_inspections'
    __table_args__ = (
        Index('ix_erp_inspections_status_type', 'status', 'inspection_type'),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True)
    inspection_no = Column(String(50), unique=True, nullable=False)
    inspection_type = Column(String(20), default='iqc', nullable=False)  # iqc/ipqc/oqc/return/recheck
    source_type = Column(String(50))
    source_no = Column(String(100))
    supplier_id = Column(Integer, ForeignKey('erp_suppliers.id'))
    warehouse_id = Column(Integer, ForeignKey('warehouses.id'))
    location_id = Column(Integer, ForeignKey('locations.id'))
    sample_plan = Column(String(30), default='sampling', nullable=False)  # full/sampling/exempt
    sample_qty = Column(Numeric(18, 3), default=0)
    qty = Column(Numeric(18, 3), default=0, nullable=False)
    status = Column(String(20), default='pending', nullable=False)
    result = Column(String(20))
    inspector_id = Column(Integer, ForeignKey('users.id'))
    inspected_at = Column(DateTime)
    reviewer_id = Column(Integer, ForeignKey('users.id'))
    reviewed_at = Column(DateTime)
    remark = Column(Text)
    created_by = Column(Integer, ForeignKey('users.id'))
    created_at = Column(DateTime, default=naive_now)
    updated_at = Column(DateTime, default=naive_now, onupdate=naive_now)

    items = db.relationship('InspectionItem', backref='inspection', cascade='all, delete-orphan')


class InspectionItem(MaterialModelMixin, db.Model):
    __tablename__ = 'erp_inspection_items'
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True)
    inspection_id = Column(Integer, ForeignKey('erp_inspections.id'), nullable=False)
    material_id = Column(Integer, ForeignKey('materials.id'), nullable=False)
    batch_no = Column(String(100))
    serial_number = Column(String(100))
    spec_item = Column(String(100))
    qty_checked = Column(Numeric(18, 3), default=0)
    qty_pass = Column(Numeric(18, 3), default=0)
    qty_fail = Column(Numeric(18, 3), default=0)
    defect_code = Column(String(50))
    measure_value = Column(Numeric(18, 4))
    conclusion = Column(String(20))  # pass/fail/concession
    remark = Column(Text)


class Nonconformity(MaterialModelMixin, db.Model):
    __tablename__ = 'erp_nonconformities'
    __table_args__ = (
        Index('ix_erp_nc_status', 'status'),
        {'extend_existing': True},
    )

    id = Column(Integer, primary_key=True)
    nc_no = Column(String(50), unique=True, nullable=False)
    inspection_id = Column(Integer, ForeignKey('erp_inspections.id'))
    source_type = Column(String(50))
    source_no = Column(String(100))
    supplier_id = Column(Integer, ForeignKey('erp_suppliers.id'))
    material_id = Column(Integer, ForeignKey('materials.id'), nullable=False)
    batch_no = Column(String(100))
    serial_number = Column(String(100))
    qty = Column(Numeric(18, 3), nullable=False)
    defect_code = Column(String(50))
    defect_desc = Column(Text)
    severity = Column(String(20), default='major', nullable=False)  # critical/major/minor
    status = Column(String(20), default='open', nullable=False)
    quarantine_location_id = Column(Integer, ForeignKey('locations.id'))
    quarantined_at = Column(DateTime)
    created_by = Column(Integer, ForeignKey('users.id'))
    created_at = Column(DateTime, default=naive_now)
    updated_at = Column(DateTime, default=naive_now, onupdate=naive_now)

    decisions = db.relationship('MrbDecision', backref='nonconformity', cascade='all, delete-orphan')


class MrbDecision(MaterialModelMixin, db.Model):
    __tablename__ = 'erp_mrb_decisions'
    __table_args__ = {'extend_existing': True}

    id = Column(Integer, primary_key=True)
    nc_id = Column(Integer, ForeignKey('erp_nonconformities.id'), nullable=False)
    disposition = Column(String(30), nullable=False)
    # return_supplier/concession/sorting/rework/scrap/downgrade
    approved_qty = Column(Numeric(18, 3), nullable=False)
    condition_desc = Column(Text)
    claim_amount = Column(Numeric(18, 2), default=0)
    mrb_members = Column(Text)  # JSON 数组
    decision_reason = Column(Text)
    approved_by = Column(Integer, ForeignKey('users.id'))
    approved_at = Column(DateTime, default=naive_now)
    created_by = Column(Integer, ForeignKey('users.id'))
    created_at = Column(DateTime, default=naive_now)

    def to_dict(self):
        data = super().to_dict()
        data['mrb_members'] = _json_loads(self.mrb_members) or []
        return data
