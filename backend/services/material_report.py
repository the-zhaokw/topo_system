# -*- coding: utf-8 -*-
"""
物料报表统一口径与导出（§16.2）
===============================
- 统一筛选：start_date / end_date（北京自然日闭区间）、warehouse_id、
  category_id、material_id、department、project_id、分页 clamp_pagination。
- 统一导出：Excel 样式与 /materials/export 一致，文件名带导出时刻，
  强制写审计日志 export_material_report（筛选条件与行数）。
"""

from datetime import datetime, time

from utils.api_response import clamp_pagination
from utils.time_utils import naive_now
from services.material_support import audit_log, json_dumps


def parse_report_params(args=None):
    """解析报表查询参数。"""
    from flask import request
    args = args if args is not None else request.args
    page, per_page = clamp_pagination(args.get('page'), args.get('per_page'),
                                      default_per_page=20)
    params = {
        'start_date': args.get('start_date'),
        'end_date': args.get('end_date'),
        'warehouse_id': args.get('warehouse_id', type=int),
        'category_id': args.get('category_id', type=int),
        'material_id': args.get('material_id', type=int),
        'department': args.get('department'),
        'project_id': args.get('project_id'),
        'page': page,
        'per_page': per_page,
    }
    return params


def date_range(params):
    """返回 (start_datetime, end_datetime)，北京自然日闭区间。"""
    start = None
    end = None
    if params.get('start_date'):
        try:
            start = datetime.combine(
                datetime.strptime(params['start_date'], '%Y-%m-%d').date(), time.min)
        except ValueError:
            start = None
    if params.get('end_date'):
        try:
            end = datetime.combine(
                datetime.strptime(params['end_date'], '%Y-%m-%d').date(), time.max)
        except ValueError:
            end = None
    return start, end


def apply_date_filter(query, column, params):
    start, end = date_range(params)
    if start is not None:
        query = query.filter(column >= start)
    if end is not None:
        query = query.filter(column <= end)
    return query


def apply_dimension_filters(query, column_map, params):
    """按参数中配置的维度列过滤。column_map: {'warehouse_id': Model.warehouse_id, ...}。"""
    for key, column in column_map.items():
        value = params.get(key)
        if value not in (None, ''):
            query = query.filter(column == value)
    return query


def paginate_rows(items, params):
    page = params.get('page') or 1
    per_page = params.get('per_page') or 20
    start = (page - 1) * per_page
    return items[start:start + per_page], len(items)


def export_report_excel(report_type, headers, rows, params=None):
    """生成报表 Excel 字节流并写审计日志。"""
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, PatternFill
    from io import BytesIO

    params = params or {}
    wb = Workbook()
    ws = wb.active
    ws.title = str(report_type)[:31] or '物料报表'
    header_fill = PatternFill('solid', fgColor='D9EAF7')
    header_font = Font(bold=True)

    for idx, title in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=idx, value=title)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal='center', vertical='center')
    for row_idx, row in enumerate(rows, start=2):
        for col_idx, key in enumerate(headers, start=1):
            value = row.get(key) if isinstance(row, dict) else (
                row[col_idx - 1] if col_idx <= len(row) else None)
            if hasattr(value, 'isoformat'):
                value = value.isoformat(sep=' ')
            ws.cell(row=row_idx, column=col_idx, value=value)
    for col_idx in range(1, len(headers) + 1):
        ws.column_dimensions[chr(64 + col_idx) if col_idx <= 26 else 'AA'].width = 18

    output = BytesIO()
    wb.save(output)
    output.seek(0)
    ts = naive_now().strftime('%Y%m%d_%H%M%S')
    filename = f'material_report_{report_type}_{ts}.xlsx'
    audit_log('export_material_report', 'material_export', None,
              details={'report_type': report_type, 'filters': json_dumps(params),
                       'row_count': len(rows), 'filename': filename})
    return output.getvalue(), filename
