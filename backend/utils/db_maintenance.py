"""数据库结构维护：结构漂移巡检与高频索引补齐（幂等）。

本模块只做「可安全自动执行」的维护动作（补索引、报告结构差异），
不替代 `run_app.py:ensure_columns` 与 `enhanced_app.migrate_database` 的历史迁移逻辑。
"""

from sqlalchemy import inspect, text

# 高频查询索引定义：字符串为单列索引，元组为复合索引（按最左前缀顺序）
# 表存在且所有列存在时才会创建，复合索引优先于其前缀单列索引。
PERFORMANCE_INDEXES = {
    'project_members': [('project_id', 'user_id')],
    'bugs': [('project_id', 'status', 'created_at'), 'assigned_to'],
    'tasks': [('project_id', 'assigned_to', 'status')],
    'notifications': [('user_id', 'is_read', 'created_at')],
    'comments': [('commentable_type', 'commentable_id')],
    'attachments': [('attachable_type', 'attachable_id')],
    'audit_logs': ['created_at', 'user_id'],
    'work_logs': ['user_id'],
    'project_logs': [('project_id', 'status', 'created_at'), 'created_by'],
    'risks': [('project_id', 'status', 'assigned_to'), 'risk_type'],
    'activities': [('target_type', 'target_id'), 'created_at'],
    'personal_tasks': [('user_id', 'status', 'scheduled_date'), 'due_date'],
    'rd_kanban_items': ['project_id', 'column', 'assignee_id', 'due_at'],
    'materials': ['category_id', 'status', 'name', 'created_at'],
    'contracts': ['project_id', 'status', 'contract_type', 'expiration_date', 'risk_level'],
    'projects': [('status', 'created_at'), 'owner_id', 'manager_id'],
    'knowledge_articles': [('status', 'created_at')],
    'users': ['is_active', 'department', 'position'],
    'attendance_records': ['record_date'],
}


def _as_columns(item):
    """把索引定义归一为列元组。"""
    return (item,) if isinstance(item, str) else tuple(item)


def _table_columns(inspector, table_name):
    return {col['name'] for col in inspector.get_columns(table_name)}


def get_missing_indexes(engine, index_defs=None):
    """返回缺失的高频索引列表，不修改数据库。"""
    index_defs = index_defs or PERFORMANCE_INDEXES
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    missing = []
    for table, columns in index_defs.items():
        if table not in existing_tables:
            continue
        existing_columns = _table_columns(inspector, table)
        indexes = inspector.get_indexes(table)
        existing_index_names = {idx['name'] for idx in indexes}
        # 按列组合判重：已有索引的列序列若以请求列为最左前缀，则不重复创建。
        # 兼容模型 index=True 生成的 ix_<table>_<column> 单列索引。
        existing_index_columns = [
            tuple(idx.get('column_names') or ()) for idx in indexes
        ]
        for item in columns:
            requested = _as_columns(item)
            if any(column not in existing_columns for column in requested):
                continue
            index_name = f'idx_{table}_{"_".join(requested)}'
            if index_name in existing_index_names:
                continue
            if any(
                len(existing) >= len(requested) and existing[:len(requested)] == requested
                for existing in existing_index_columns
            ):
                continue
            missing.append({
                'table': table,
                'columns': requested,
                'column': '_'.join(requested),
                'name': index_name,
            })
    return missing


def ensure_indexes(engine, index_defs=None):
    """补建缺失索引，返回本次实际创建的索引数量。"""
    missing = get_missing_indexes(engine, index_defs)
    if not missing:
        return 0
    with engine.begin() as conn:
        for item in missing:
            # 统一加双引号，兼容 column 等 SQLite 关键字作为列名的情况
            columns_sql = ', '.join(f'"{column}"' for column in item['columns'])
            conn.execute(text(
                f'CREATE INDEX IF NOT EXISTS "{item["name"]}" '
                f'ON "{item["table"]}" ({columns_sql})'
            ))
    return len(missing)


# 应由数据库层保证的联合唯一约束；历史库可能存在重复数据，需先巡检再补建
UNIQUE_INDEXES = {
    'uq_project_members_project_user': ('project_members', ('project_id', 'user_id')),
}


def get_unique_constraint_status(engine):
    """巡检联合唯一约束：exists / missing / has_duplicates（只读）。"""
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    status = []
    for name, (table, columns) in UNIQUE_INDEXES.items():
        if table not in existing_tables:
            continue
        existing = list(inspector.get_indexes(table)) + list(inspector.get_unique_constraints(table))
        if any(idx.get('name') == name for idx in existing) or any(
            tuple(idx.get('column_names') or ()) == columns
            and (idx.get('unique') or 'unique' not in idx)
            for idx in existing
        ):
            status.append({'name': name, 'table': table, 'columns': columns, 'status': 'exists'})
            continue
        columns_sql = ', '.join(f'"{column}"' for column in columns)
        duplicate_sql = text(
            f'SELECT {columns_sql}, COUNT(*) AS duplicate_count FROM "{table}" '
            f'GROUP BY {columns_sql} HAVING COUNT(*) > 1 LIMIT 5'
        )
        with engine.connect() as conn:
            duplicates = [dict(row._mapping) for row in conn.execute(duplicate_sql)]
        status.append({
            'name': name,
            'table': table,
            'columns': columns,
            'status': 'has_duplicates' if duplicates else 'missing',
            'duplicates': duplicates,
        })
    return status


def ensure_unique_constraints(engine):
    """仅在无重复数据时补建联合唯一索引，返回本次创建数量。"""
    pending = [item for item in get_unique_constraint_status(engine) if item['status'] == 'missing']
    if not pending:
        return 0
    with engine.begin() as conn:
        for item in pending:
            columns_sql = ', '.join(f'"{column}"' for column in item['columns'])
            conn.execute(text(
                f'CREATE UNIQUE INDEX IF NOT EXISTS "{item["name"]}" '
                f'ON "{item["table"]}" ({columns_sql})'
            ))
    return len(pending)


def get_schema_drift(model_metadata, engine):
    """对比 ORM 模型与实际数据库结构，返回缺失表与缺失列（只读）。"""
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    drift = {'missing_tables': [], 'missing_columns': {}}
    for table in model_metadata.sorted_tables:
        if table.name not in existing_tables:
            drift['missing_tables'].append(table.name)
            continue
        actual_columns = _table_columns(inspector, table.name)
        missing_columns = [col.name for col in table.columns if col.name not in actual_columns]
        if missing_columns:
            drift['missing_columns'][table.name] = missing_columns
    return drift
