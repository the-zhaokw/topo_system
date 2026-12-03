#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""数据库维护入口：结构巡检 + 高频索引维护（幂等）。

用法：
    python backend/scripts/db_maintenance.py           # 只巡检，不修改数据库
    python backend/scripts/db_maintenance.py --apply   # 补建缺失的高频索引

说明：
- 巡检对比 ORM 模型与实际库结构，输出缺失表/缺失列；
- 本脚本不执行历史列迁移，列缺失仍需按 migrations/ 下的迁移脚本处理；
- 补索引为幂等操作，可重复执行。
"""
import argparse
import os
import sys

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)


def main():
    parser = argparse.ArgumentParser(description='数据库结构巡检与索引维护')
    parser.add_argument('--apply', action='store_true', help='补建缺失的高频索引')
    parser.add_argument('--apply-unique', action='store_true', help='在无重复数据时补建联合唯一约束')
    args = parser.parse_args()

    from enhanced_app import app, db, init_extensions
    from utils.db_maintenance import (
        ensure_indexes,
        ensure_unique_constraints,
        get_missing_indexes,
        get_schema_drift,
        get_unique_constraint_status,
    )

    init_extensions(app)

    with app.app_context():
        engine = db.engine
        drift = get_schema_drift(db.metadata, engine)
        missing_indexes = get_missing_indexes(engine)
        unique_status = get_unique_constraint_status(engine)

        print('=== 数据库结构巡检 ===')
        print(f'模型表数量: {len(db.metadata.sorted_tables)}')
        print(f'缺失表数量: {len(drift["missing_tables"])}')
        for table in drift['missing_tables']:
            print(f'  - 缺失表: {table}')
        print(f'存在缺失列的表: {len(drift["missing_columns"])}')
        for table, columns in drift['missing_columns'].items():
            print(f'  - {table}: {", ".join(columns)}')
        print(f'缺失高频索引: {len(missing_indexes)}')
        for item in missing_indexes:
            columns = ', '.join(item['columns'])
            print(f'  - {item["name"]} ({item["table"]}: {columns})')

        print(f'联合唯一约束巡检: {len(unique_status)} 项')
        for item in unique_status:
            columns = ', '.join(item['columns'])
            detail = f' ({columns}) [{item["status"]}]'
            if item['status'] == 'has_duplicates':
                detail += f' 重复样例: {item["duplicates"]}'
            print(f'  - {item["name"]} @ {item["table"]}{detail}')

        if args.apply:
            created = ensure_indexes(engine)
            print(f'已补建索引: {created}')
        elif missing_indexes:
            print('提示: 使用 --apply 补建缺失索引')

        if args.apply_unique:
            created_unique = ensure_unique_constraints(engine)
            print(f'已补建联合唯一约束: {created_unique}')
        elif any(item['status'] == 'missing' for item in unique_status):
            print('提示: 使用 --apply-unique 补建联合唯一约束（存在重复数据时会自动跳过）')

    return 1 if drift['missing_tables'] or drift['missing_columns'] else 0


if __name__ == '__main__':
    sys.exit(main())
