# -*- coding: utf-8 -*-
"""
唯一库存过账服务 post_stock()
=============================
对应 docs/material_system_comprehensive_plan.md v2.0 §9.3、§10、§11、§17.2。

所有影响库存的操作（旧 API / ERP API / 新单据 / 盘点调整 / 报废 / 冲销）
必须经由本服务，在单个事务内完成：
  幂等校验 → 字段/主数据/质检/SN/批次校验 → 库存更新与移动加权成本 →
  不可变流水 → 批次与 SN 事件 → 可用量重算 → 审计日志 → commit。
"""

from datetime import datetime, timedelta

from sqlalchemy import func

from config.extensions import db
from services.material_support import (
    MaterialError, fail, qty as _qty, price as _price, money as _money,
    num as _num, as_bool, parse_dt, json_dumps, json_loads, next_doc_no,
    current_user_id, audit_log, snapshot,
)
from utils.time_utils import naive_now

INVALID_OUT_LOCATION_TYPES = {'inspection', 'quarantine', 'nonconforming', 'scrap'}
RESTRICTED_QC_STATUS = {'pending', 'blocked', 'nonconforming'}


def _get_models():
    from enhanced_app import (
        Material, Warehouse, Location, Inventory, SerialNumber, InventoryTransaction,
    )
    from models.materials_erp import MaterialBatch, StockReservation
    from models.materials_flow import StockDocument, StockDocumentItem, SnEvent
    return dict(
        Material=Material, Warehouse=Warehouse, Location=Location,
        Inventory=Inventory, SerialNumber=SerialNumber,
        InventoryTransaction=InventoryTransaction, MaterialBatch=MaterialBatch,
        StockReservation=StockReservation, StockDocument=StockDocument,
        StockDocumentItem=StockDocumentItem, SnEvent=SnEvent,
    )


def reserved_qty(material_id, warehouse_id=None):
    """有效预留量 = SUM(erp_stock_reservations.quantity WHERE status='active')。"""
    StockReservation = _get_models()['StockReservation']
    query = db.session.query(func.coalesce(func.sum(StockReservation.quantity), 0)).filter(
        StockReservation.material_id == material_id,
        StockReservation.status == 'active',
    )
    if warehouse_id:
        query = query.filter(StockReservation.warehouse_id == warehouse_id)
    return _num(query.scalar())


def frozen_qty(material_id, warehouse_id=None):
    """冻结量 = 合格放行库存行的 SUM(inventories.frozen_quantity)。

    非合格行（待检/冻结/不合格）本身已全量排除在可用量之外，
    其冻结量不再重复扣减，避免双计。
    """
    Inventory = _get_models()['Inventory']
    query = db.session.query(func.coalesce(func.sum(Inventory.frozen_quantity), 0)).filter(
        Inventory.material_id == material_id,
        (Inventory.qc_status == 'released') | (Inventory.qc_status.is_(None)),
    )
    if warehouse_id:
        query = query.filter(Inventory.warehouse_id == warehouse_id)
    return _num(query.scalar())


def on_hand_qty(material_id, warehouse_id=None, released_only=False):
    """现有量 = SUM(inventories.quantity)，可选仅统计合格放行行。"""
    Inventory = _get_models()['Inventory']
    query = db.session.query(func.coalesce(func.sum(Inventory.quantity), 0)).filter(
        Inventory.material_id == material_id,
    )
    if warehouse_id:
        query = query.filter(Inventory.warehouse_id == warehouse_id)
    if released_only:
        query = query.filter((Inventory.qc_status == 'released') | (Inventory.qc_status.is_(None)))
    return _num(query.scalar())


def available_qty(material_id, warehouse_id=None):
    """统一权威口径：max(0, 合格现有量 - 有效预留 - 冻结)。"""
    return max(0.0, _qty(on_hand_qty(material_id, warehouse_id, released_only=True)
                         - reserved_qty(material_id, warehouse_id)
                         - frozen_qty(material_id, warehouse_id)))


def refresh_available(material_id, warehouse_id=None):
    """重算 Inventory.available_quantity / locked_quantity（按物料+仓库分配锁定量）。"""
    Inventory = _get_models()['Inventory']
    query = db.session.query(Inventory).filter(Inventory.material_id == material_id)
    if warehouse_id:
        query = query.filter(Inventory.warehouse_id == warehouse_id)
    rows = query.all()
    reserved = reserved_qty(material_id, warehouse_id)
    # 仅合格放行库存参与可用量分配；不合格/待检行全量锁定
    eligible = [r for r in rows if (r.qc_status or 'released') == 'released']
    eligible_qty = sum(_num(r.quantity) for r in eligible)
    # 预留量按合格行数量占比分摊；冻结量按行归属直接扣减，避免重复计算
    allocated = 0.0
    remain_reserved = max(0.0, reserved)
    for row in rows:
        q = _num(row.quantity)
        if (row.qc_status or 'released') != 'released':
            locked = q
        else:
            if eligible_qty > 0 and remain_reserved > 0:
                share = min(max(0.0, q), remain_reserved * (q / eligible_qty))
                share = min(share, remain_reserved)
                allocated += share
                remain_reserved = max(0.0, remain_reserved - share)
            else:
                share = 0.0
            row_frozen = min(max(0.0, q), max(0.0, _num(row.frozen_quantity)))
            locked = min(q, share + row_frozen)
        row.locked_quantity = _qty(locked)
        row.available_quantity = _qty(max(0.0, q - locked))
    return rows


def pick_fefo(material_id, warehouse_id, quantity, location_id=None, batch_no=None):
    """FEFO（临期先出）+ FIFO 拣配，返回 [(inventory, take_qty), ...]。

    仅允许合格放行库存行；过期或冻结批次跳过。
    """
    m = _get_models()
    Inventory, MaterialBatch = m['Inventory'], m['MaterialBatch']
    now = naive_now()
    query = db.session.query(Inventory).filter(
        Inventory.material_id == material_id,
        Inventory.warehouse_id == warehouse_id,
        (Inventory.qc_status == 'released') | (Inventory.qc_status.is_(None)),
        Inventory.available_quantity > 0,
    )
    if location_id:
        query = query.filter(Inventory.location_id == location_id)
    if batch_no:
        query = query.filter(Inventory.batch_no == (batch_no or ''))
    rows = query.all()

    batches = {}
    if rows:
        batch_rows = db.session.query(MaterialBatch).filter(
            MaterialBatch.material_id == material_id,
            MaterialBatch.batch_no.in_([r.batch_no or '' for r in rows]),
        ).all()
        batches = {b.batch_no: b for b in batch_rows}

    def sort_key(row):
        b = batches.get(row.batch_no or '')
        expiry = b.expiry_date if b else None
        expired = 1 if (expiry and expiry < now) else 0
        return (expired, expiry or datetime.max, row.id)

    rows.sort(key=sort_key)
    plan = []
    remaining = _qty(quantity)
    for row in rows:
        if remaining <= 0:
            break
        b = batches.get(row.batch_no or '')
        if b and (b.lock_status in ('quality_hold', 'recall', 'expiry_hold')
                  or b.qc_status in RESTRICTED_QC_STATUS or b.status in ('blocked', 'scrapped', 'recalled')):
            continue
        if b and b.expiry_date and b.expiry_date < now:
            continue
        take = min(remaining, _num(row.available_quantity))
        if take > 0:
            plan.append((row, _qty(take), b))
            remaining = _qty(remaining - take)
    if remaining > 0.0001:
        fail(f'可用库存不足，缺口 {remaining:g}',
             'INSUFFICIENT_STOCK', {'material_id': material_id, 'shortage': remaining})
    return plan


def _sync_batch(m, material_id, warehouse_id, location_id, batch_no, quantity, direction, **attrs):
    """同步 erp_material_batches 数量与质量属性。"""
    MaterialBatch = m['MaterialBatch']
    if not batch_no:
        return None
    batch = db.session.query(MaterialBatch).filter_by(
        material_id=material_id, batch_no=batch_no,
        warehouse_id=warehouse_id, location_id=location_id,
    ).first()
    if direction == 'in':
        if batch:
            batch.quantity = _qty(_num(batch.quantity) + quantity)
            for key, value in attrs.items():
                if value is not None and hasattr(batch, key):
                    setattr(batch, key, value)
            if batch.status == 'expired':
                batch.status = 'active'
        else:
            batch = MaterialBatch(
                material_id=material_id, batch_no=batch_no,
                warehouse_id=warehouse_id, location_id=location_id,
                quantity=_qty(quantity), status='active',
                qc_status=attrs.get('qc_status') or 'released',
                lock_status=attrs.get('lock_status') or 'none',
                supplier_id=attrs.get('supplier_id'),
                supplier_lot_no=attrs.get('supplier_lot_no'),
                expiry_date=attrs.get('expiry_date'),
                manufacture_date=attrs.get('manufacture_date'),
                msl_level=attrs.get('msl_level'),
                inspection_id=attrs.get('inspection_id'),
            )
            db.session.add(batch)
    else:
        if not batch:
            fail(f'批次 {batch_no} 不存在于指定仓库/库位', 'INSUFFICIENT_STOCK')
        if _num(batch.quantity) + 1e-6 < quantity:
            fail(f'批次 {batch_no} 余量不足，当前 {_num(batch.quantity):g}', 'INSUFFICIENT_STOCK',
                 {'batch_no': batch_no, 'available': _num(batch.quantity), 'required': quantity})
        batch.quantity = _qty(max(0.0, _num(batch.quantity) - quantity))
    return batch


def _write_sn_event(m, serial_number, event_type, doc_type, doc_no, from_status, to_status,
                    from_location, to_location, operator_id, detail=None):
    """写入不可变 SN 事件。"""
    event = m['SnEvent'](
        serial_number=serial_number, event_type=event_type,
        doc_type=doc_type, doc_no=doc_no,
        from_status=from_status, to_status=to_status,
        from_location=from_location, to_location=to_location,
        operator_id=operator_id, event_time=naive_now(),
        detail=json_dumps(detail),
    )
    db.session.add(event)
    return event


def _validate_line(m, line, direction, doc_type, doc_no):
    """逐行校验主数据、库位、质检与 SN。"""
    material_id = line.get('material_id')
    warehouse_id = line.get('warehouse_id')
    location_id = line.get('location_id')
    quantity = _qty(line.get('quantity'))
    batch_no = line.get('batch_no') or ''
    qc_status = line.get('qc_status') or 'released'

    if not material_id or quantity <= 0:
        fail('过账明细缺少物料或数量必须大于 0', 'VALIDATION_ERROR', line)
    material = db.session.get(m['Material'], material_id)
    if not material:
        fail(f'物料 {material_id} 不存在', 'MASTER_DATA_CONFLICT')
    if material.status and material.status not in ('active',):
        fail(f'物料 {material.code} 状态为 {material.status}，禁止过账', 'MASTER_DATA_CONFLICT')
    if not warehouse_id:
        fail('过账明细缺少仓库', 'VALIDATION_ERROR')
    warehouse = db.session.get(m['Warehouse'], warehouse_id)
    if not warehouse:
        fail(f'仓库 {warehouse_id} 不存在', 'MASTER_DATA_CONFLICT')
    if warehouse.status == 'frozen':
        fail(f'仓库 {warehouse.code} 已冻结，禁止过账', 'SCOPE_FROZEN')
    if location_id:
        location = db.session.get(m['Location'], location_id)
        if not location:
            fail(f'库位 {location_id} 不存在', 'MASTER_DATA_CONFLICT')
        if location.warehouse_id != warehouse_id:
            fail(f'库位 {location.code} 不属于仓库 {warehouse.code}', 'VALIDATION_ERROR')
        if location.status and location.status != 'active':
            fail(f'库位 {location.code} 状态为 {location.status}，禁止过账', 'SCOPE_FROZEN')
        if direction == 'out' and (location.type or '') in INVALID_OUT_LOCATION_TYPES:
            fail(f'库位类型 {location.type} 禁止发料/出库', 'QC_BLOCKED',
                 {'location_id': location_id, 'type': location.type})
    elif direction == 'in':
        fail('入库必须指定库位', 'VALIDATION_ERROR')

    if direction == 'out' and qc_status in RESTRICTED_QC_STATUS:
        fail(f'质检状态 {qc_status} 的库存不可发出', 'QC_BLOCKED')

    # 出库批次冻结/过期/质检状态校验（§9.3 / §11.1 / §17.1）
    if direction == 'out' and batch_no:
        batch = db.session.query(m['MaterialBatch']).filter_by(
            material_id=material_id, batch_no=batch_no).first()
        if batch:
            if batch.lock_status in ('quality_hold', 'recall', 'expiry_hold'):
                fail(f'批次 {batch_no} 处于锁定状态 {batch.lock_status}，禁止发料',
                     'QC_BLOCKED', {'batch_no': batch_no, 'lock_status': batch.lock_status})
            if batch.qc_status in RESTRICTED_QC_STATUS or batch.status in ('blocked', 'scrapped', 'recalled'):
                fail(f'批次 {batch_no} 质检/状态为 {batch.qc_status or batch.status}，禁止发料',
                     'QC_BLOCKED', {'batch_no': batch_no})
            if batch.expiry_date and batch.expiry_date < naive_now():
                fail(f'批次 {batch_no} 已过期，禁止发料', 'QC_BLOCKED',
                     {'batch_no': batch_no, 'expiry_date': batch.expiry_date.isoformat(sep=' ')})

    # SN 物料逐件校验
    sn_list = line.get('serial_numbers') or []
    if isinstance(sn_list, str):
        sn_list = json_loads(sn_list) or []
    sn_list = [str(x).strip() for x in sn_list if str(x).strip()]
    trace_mode = material.trace_mode or 'batch'
    if trace_mode in ('serial', 'both'):
        if not sn_list:
            fail(f'物料 {material.code} 为序列号追溯，必须录入 SN', 'SN_MISMATCH',
                 {'material_id': material_id, 'required': quantity})
        if abs(len(sn_list) - quantity) > 1e-6:
            fail(f'物料 {material.code} 的 SN 数量({len(sn_list)})与过账数量({quantity:g})不一致',
                 'SN_MISMATCH', {'material_id': material_id, 'sn_count': len(sn_list), 'quantity': quantity})
        if len(set(sn_list)) != len(sn_list):
            fail('同一单据内存在重复序列号', 'SN_MISMATCH', {'serial_numbers': sn_list})
        for sn in sn_list:
            row = db.session.query(m['SerialNumber']).filter_by(serial_number=sn).first()
            if direction == 'in':
                if row and row.material_id != material_id:
                    fail(f'序列号 {sn} 归属其他物料', 'SN_MISMATCH', {'serial_number': sn})
                if row and row.status == 'scrapped':
                    fail(f'序列号 {sn} 已报废，终身不可复用', 'SN_MISMATCH',
                         {'serial_number': sn, 'status': row.status})
                if row and row.status == 'shipped' and doc_type not in ('return', 'inbound'):
                    fail(f'序列号 {sn} 已发运客户，仅退货/RMA 检测后可回库', 'SN_MISMATCH',
                         {'serial_number': sn, 'status': row.status})
            else:
                if not row:
                    fail(f'序列号 {sn} 不存在', 'SN_MISMATCH', {'serial_number': sn})
                if row.material_id != material_id:
                    fail(f'序列号 {sn} 与物料不匹配', 'SN_MISMATCH', {'serial_number': sn})
                if row.status not in ('in_stock', 'reserved', 'available'):
                    fail(f'序列号 {sn} 状态为 {row.status}，不可出库', 'SN_MISMATCH',
                         {'serial_number': sn, 'status': row.status})
                if batch_no and row.batch_no and row.batch_no != batch_no:
                    fail(f'序列号 {sn} 不属于批次 {batch_no}', 'SN_MISMATCH',
                         {'serial_number': sn, 'batch_no': row.batch_no})
    return material, warehouse, qc_status, sn_list


def post_stock(doc_no, doc_type, lines, operator_id=None, idempotency_key=None,
               remark='', commit=True, expected_versions=None, trigger_alerts=True):
    """唯一库存过账入口。

    Args:
        doc_no: 单据编号（同时写入 inventory_transactions.reference_no）
        doc_type: inbound/issue/outbound/return/transfer/adjustment/scrap/in/out
        lines: 明细列表，每项含 material_id, warehouse_id, location_id,
               direction('in'|'out'), quantity(>0), unit_cost, batch_no,
               serial_numbers, qc_status 等
        operator_id: 操作人
        idempotency_key: 幂等键（24h 内同键返回原结果，不重复过账）
        remark: 备注
        commit: 是否提交事务（批量流程可传 False 由外层统一提交）
        expected_versions: {inventory_id: version} 乐观锁校验
    Returns:
        {'doc_no', 'transactions': [...], 'idempotent': False, 'lines': ...}
    """
    m = _get_models()
    operator_id = operator_id if operator_id is not None else current_user_id()
    expected_versions = expected_versions or {}

    # 1. 幂等校验（24h 内同键返回原结果；兼容复用原单据头不另建单据的场景）
    if idempotency_key:
        existing = db.session.query(m['StockDocument']).filter_by(
            idempotency_key=idempotency_key).first()
        if existing:
            return {'doc_no': existing.doc_no, 'document_id': existing.id,
                    'idempotent': True, 'transactions': [], 'transaction_ids': [],
                    'status': existing.status}
        from enhanced_app import AuditLog
        cut_off = naive_now() - timedelta(hours=24)
        hit = db.session.query(AuditLog.id).filter(
            AuditLog.action == 'post_stock',
            AuditLog.created_at >= cut_off,
            AuditLog.details.like(f'%"idempotency_key": "{idempotency_key}"%'),
        ).first()
        if hit:
            doc = db.session.query(m['StockDocument']).filter_by(doc_no=doc_no).first()
            return {'doc_no': doc_no, 'document_id': doc.id if doc else None,
                    'idempotent': True, 'transactions': [], 'transaction_ids': [],
                    'status': 'completed'}

    if not lines:
        fail('过账明细不能为空', 'VALIDATION_ERROR')

    # 2. 确保存在统一单据头（兼容旧接口直接过账）
    document = None
    is_new_document = False
    if idempotency_key or doc_type not in ('in', 'out'):
        document = db.session.query(m['StockDocument']).filter_by(doc_no=doc_no).first()
        if not document:
            is_new_document = True
            document = m['StockDocument'](
                doc_no=doc_no,
                doc_type=doc_type if doc_type not in ('in', 'out') else
                         ('inbound' if doc_type == 'in' else 'outbound'),
                biz_type=doc_type,
                status='completed',
                handler_id=operator_id,
                created_by=operator_id,
                completed_at=naive_now(),
                idempotency_key=idempotency_key,
                remark=remark,
            )
            db.session.add(document)
            db.session.flush()

    created_tx = []
    before_snapshots = {}
    after_snapshots = {}

    for idx, line in enumerate(lines):
        direction = line.get('direction')
        if direction not in ('in', 'out'):
            q = _num(line.get('quantity'))
            direction = 'in' if q >= 0 else 'out'
        quantity = _qty(abs(_num(line.get('quantity'))))
        material, warehouse, qc_status, sn_list = _validate_line(
            m, dict(line, quantity=quantity), direction, doc_type, doc_no)
        location_id = line.get('location_id')
        batch_no = line.get('batch_no') or ''
        unit_cost = _price(line.get('unit_cost') or material.unit_cost or 0)
        now = naive_now()
        location = db.session.get(m['Location'], location_id) if location_id else None
        location_name = location.code if location else ''

        # 3. 定位/创建库存行（material + warehouse + location + batch_no）
        inv_query = db.session.query(m['Inventory']).filter_by(
            material_id=material.id, warehouse_id=warehouse.id,
            location_id=location_id, batch_no=batch_no,
        )
        inventory = inv_query.first()
        if inventory and inventory.id in expected_versions:
            if int(inventory.version or 1) != int(expected_versions[inventory.id]):
                fail(f'库存行 {inventory.id} 发生并发变更，请刷新后重试', 'CONCURRENCY_CONFLICT',
                     {'inventory_id': inventory.id, 'expected': expected_versions[inventory.id],
                      'actual': inventory.version})

        before_snapshots[f'line_{idx}'] = snapshot(inventory)

        if direction == 'in':
            if inventory:
                old_qty, old_cost = _num(inventory.quantity), _num(inventory.unit_cost)
                new_qty = _qty(old_qty + quantity)
                inventory.unit_cost = _price(
                    (old_qty * old_cost + quantity * unit_cost) / new_qty if new_qty else unit_cost)
                inventory.quantity = new_qty
                inventory.qc_status = qc_status
                inventory.last_in_date = now
            else:
                inventory = m['Inventory'](
                    material_id=material.id, warehouse_id=warehouse.id,
                    location_id=location_id, batch_no=batch_no,
                    quantity=quantity, unit_cost=unit_cost,
                    total_cost=_money(quantity * unit_cost),
                    available_quantity=0, locked_quantity=0,
                    qc_status=qc_status, frozen_quantity=0,
                    last_in_date=now, version=1,
                )
                db.session.add(inventory)
                db.session.flush()
            effective_cost = _num(inventory.unit_cost)
        else:
            if not inventory:
                fail(f'物料 {material.code} 在指定仓库/库位/批次无库存记录，无法出库',
                     'INSUFFICIENT_STOCK', {'material_id': material.id, 'batch_no': batch_no})
            if (inventory.qc_status or 'released') in RESTRICTED_QC_STATUS:
                fail(f'库存质检状态为 {inventory.qc_status}，禁止出库', 'QC_BLOCKED',
                     {'inventory_id': inventory.id})
            available = available_qty(material.id, warehouse.id)
            if available + 1e-6 < quantity:
                fail(f'物料 {material.code} 可用库存不足，当前可用 {available:g}，需要 {quantity:g}',
                     'INSUFFICIENT_STOCK',
                     {'material_id': material.id, 'available': available, 'required': quantity})
            if inventory.available_quantity + 1e-6 < quantity:
                fail(f'物料 {material.code} 在库位/批次 {batch_no or "-"} 可用量不足'
                     f'（{_num(inventory.available_quantity):g} < {quantity:g}）',
                     'INSUFFICIENT_STOCK',
                     {'inventory_id': inventory.id, 'available': _num(inventory.available_quantity),
                      'required': quantity})
            effective_cost = _num(inventory.unit_cost)
            inventory.quantity = _qty(max(0.0, _num(inventory.quantity) - quantity))
            inventory.last_out_date = now

        inventory.total_cost = _money(_num(inventory.quantity) * _num(inventory.unit_cost))
        inventory.version = (int(inventory.version or 1) + 1)
        after_snapshots[f'line_{idx}'] = snapshot(inventory)

        # 4. 不可变流水
        tx_type = 'in' if direction == 'in' else ('transfer' if doc_type == 'transfer' else 'out')
        tx = m['InventoryTransaction'](
            transaction_date=now, transaction_type=tx_type,
            reference_no=doc_no, material_id=material.id,
            warehouse_id=warehouse.id, location_id=location_id,
            quantity=quantity, unit_cost=effective_cost,
            total_cost=_money(quantity * effective_cost),
            status='completed',
            remarks=line.get('reason') or remark or None,
            created_by=operator_id, created_at=now,
        )
        db.session.add(tx)
        db.session.flush()
        created_tx.append(tx.id)

        # 5. 批次与 SN 联动
        if batch_no:
            expiry = parse_dt(line.get('expiry_date'))
            mfg = parse_dt(line.get('manufacture_date'))
            if not expiry and mfg and material.shelf_life_days:
                expiry = mfg + timedelta(days=int(material.shelf_life_days))
            _sync_batch(m, material.id, warehouse.id, location_id, batch_no, quantity,
                        direction, qc_status=qc_status, supplier_id=line.get('supplier_id'),
                        supplier_lot_no=line.get('supplier_lot_no'),
                        expiry_date=expiry, manufacture_date=mfg,
                        msl_level=line.get('msl_level'),
                        inspection_id=line.get('inspection_id'),
                        lock_status=line.get('lock_status'))

        for sn in sn_list:
            row = db.session.query(m['SerialNumber']).filter_by(serial_number=sn).first()
            from_status = row.status if row else None
            if direction == 'in':
                to_status = 'quarantined' if qc_status != 'released' else 'in_stock'
                if row:
                    row.status = to_status
                    row.material_id = material.id
                    row.batch_no = batch_no or None
                    row.warehouse_id = warehouse.id
                    row.location_id = location_id
                    row.transaction_id = tx.id
                else:
                    db.session.add(m['SerialNumber'](
                        material_id=material.id, serial_number=sn, status=to_status,
                        warehouse_id=warehouse.id, location_id=location_id,
                        transaction_id=tx.id, batch_no=batch_no or None,
                    ))
            else:
                to_status = line.get('sn_to_status') or ('scrapped' if doc_type == 'scrap'
                            else ('shipped' if doc_type in ('outbound', 'sales') else 'in_use'))
                if row:
                    row.status = to_status
                    row.transaction_id = tx.id
                    if line.get('work_order_no'):
                        row.work_order_no = line['work_order_no']
                    if line.get('project_id'):
                        row.project_id = line['project_id']
            _write_sn_event(m, sn,
                            'inbound' if direction == 'in' else 'outbound',
                            doc_type, doc_no, from_status, to_status,
                            None if direction == 'in' else location_name,
                            location_name if direction == 'in' else None,
                            operator_id, {'material_id': material.id, 'quantity': quantity})

        # 6. 重算可用量（按物料+仓库）
        refresh_available(material.id, warehouse.id)

        # 7. 记录单据明细（仅新建单据头时写入，避免已存在明细的单据重复追加）
        if document and is_new_document:
            db.session.add(m['StockDocumentItem'](
                document_id=document.id, line_no=idx + 1,
                material_id=material.id,
                requested_material_id=line.get('requested_material_id'),
                from_location_id=location_id if direction == 'out' else None,
                to_location_id=location_id if direction == 'in' else None,
                batch_no=batch_no or None,
                serial_numbers=json_dumps(sn_list) if sn_list else None,
                quantity=quantity, done_quantity=quantity,
                unit_cost=effective_cost, amount=_money(quantity * effective_cost),
                reason=line.get('reason'), remark=line.get('remark'),
            ))

    audit_log('post_stock', 'inventory_transaction', document.id if document else None,
              before=before_snapshots, after=after_snapshots,
              details={'doc_no': doc_no, 'doc_type': doc_type, 'transaction_ids': created_tx,
                       'line_count': len(lines), 'idempotency_key': idempotency_key},
              user_id=operator_id)

    # 8. 过账后自动触发库存类预警（§9.3 第 8 步），与过账同事务
    if trigger_alerts:
        from services.material_flow_service import scan_alerts
        scan_alerts(rule_types={'low_stock', 'reorder_point', 'over_stock',
                                'stagnant', 'expiry', 'sn_anomaly'}, commit=False)

    if commit:
        db.session.commit()
    else:
        db.session.flush()
    return {'doc_no': doc_no, 'document_id': document.id if document else None,
            'idempotent': False, 'transaction_ids': created_tx, 'lines': len(lines)}


def reverse_stock(document_id, operator_id=None, reason=''):
    """红字冲销：生成原单据的反向单据并调用 post_stock 过账。

    原单据与冲销单均不可删除/修改，SN 沿原路径逆向回退并写事件。
    """
    m = _get_models()
    operator_id = operator_id if operator_id is not None else current_user_id()
    doc = db.session.get(m['StockDocument'], document_id)
    if not doc:
        fail('原单据不存在', 'NOT_FOUND')
    if doc.status not in ('completed', 'partial'):
        fail('仅已过账完成的单据可冲销', 'DOC_STATE_INVALID', {'status': doc.status})
    if doc.reversal_of:
        fail('冲销单不可再次冲销', 'DOC_STATE_INVALID')
    existing = db.session.query(m['StockDocument']).filter_by(reversal_of=doc.id).first()
    if existing:
        fail(f'该单据已生成冲销单 {existing.doc_no}', 'DOC_STATE_INVALID',
             {'reversal_doc_no': existing.doc_no})

    prefix = {'inbound': 'IN', 'issue': 'MR', 'outbound': 'OUT', 'return': 'RET',
              'transfer': 'TRF', 'adjustment': 'CHK', 'scrap': 'SCR'}.get(doc.doc_type, 'REV')
    rev_no = next_doc_no(m['StockDocument'], m['StockDocument'].doc_no, prefix)
    lines = []
    for item in doc.items:
        base_line = {
            'material_id': item.material_id,
            'quantity': _num(item.done_quantity or item.quantity),
            'unit_cost': _num(item.unit_cost),
            'batch_no': item.batch_no or '',
            'serial_numbers': item.serial_numbers,
            'reason': reason or '红字冲销',
        }
        if doc.doc_type == 'inbound':
            # 原入库 → 冲销出库（沿原目标仓/库位）
            lines.append(dict(base_line, direction='out',
                              warehouse_id=doc.to_warehouse_id or doc.from_warehouse_id,
                              location_id=item.to_location_id or item.from_location_id))
        elif doc.doc_type == 'transfer' and doc.from_warehouse_id and doc.to_warehouse_id:
            # 原两段调拨 → 对冲两段
            lines.append(dict(base_line, direction='out',
                              warehouse_id=doc.to_warehouse_id,
                              location_id=item.to_location_id or item.from_location_id))
            lines.append(dict(base_line, direction='in',
                              warehouse_id=doc.from_warehouse_id,
                              location_id=item.from_location_id or item.to_location_id))
        elif doc.doc_type == 'return' and doc.biz_type not in ('production_return', 'issue_return', 'issue'):
            # 原不良/客户退货出库 → 冲销回库
            lines.append(dict(base_line, direction='in',
                              warehouse_id=doc.from_warehouse_id or doc.to_warehouse_id,
                              location_id=item.from_location_id or item.to_location_id))
        else:
            # 原领用/出库/退料入库/报废 → 冲销回原来源仓/库位
            lines.append(dict(base_line, direction='in',
                              warehouse_id=doc.from_warehouse_id or doc.to_warehouse_id,
                              location_id=item.from_location_id or item.to_location_id))

    # 先创建带 reversal_of 的单据头，post_stock 识别 doc_no 复用该头
    rev_doc = m['StockDocument'](
        doc_no=rev_no, doc_type=doc.doc_type, biz_type='reversal',
        status='completed', source_type='reversal', source_no=doc.doc_no,
        from_warehouse_id=doc.from_warehouse_id, to_warehouse_id=doc.to_warehouse_id,
        handler_id=operator_id, created_by=operator_id,
        completed_at=naive_now(), reversal_of=doc.id,
        remark=reason or f'冲销 {doc.doc_no}',
    )
    db.session.add(rev_doc)
    db.session.flush()
    result = post_stock(rev_no, doc.doc_type, lines, operator_id=operator_id,
                        remark=reason or '红字冲销', commit=False)
    audit_log('reverse_stock', 'inventory_transaction', rev_doc.id,
              details={'reversal_of': doc.id, 'original_doc_no': doc.doc_no,
                       'reason': reason}, user_id=operator_id)
    db.session.commit()
    return {'document_id': rev_doc.id, 'doc_no': rev_no, 'reversal_of': doc.id,
            'transaction_ids': result['transaction_ids']}
