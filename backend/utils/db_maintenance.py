"""数据库结构维护：结构漂移巡检与高频索引补齐（幂等）。

本模块只做「可安全自动执行」的维护动作（补索引、报告结构差异），
不替代 `run_app.py:ensure_columns` 与 `enhanced_app.migrate_database` 的历史迁移逻辑。
"""

from sqlalchemy import inspect, text

# 高频查询字段索引定义：表存在且列存在时才会创建
PERFORMANCE_INDEXES = {
    'project_members': ['user_id', 'project_id'],
    'bugs': ['project_id', 'assigned_to', 'status', 'created_at'],
    'tasks': ['project_id', 'assigned_to', 'status'],
    'notifications': ['user_id', 'is_read'],
    'comments': ['commentable_type', 'commentable_id'],
    'attachments': ['attachable_type', 'attachable_id'],
    'audit_logs': ['created_at', 'user_id'],
    'work_logs': ['user_id'],
    'project_logs': ['project_id', 'status', 'created_at', 'created_by'],
    'risks': ['project_id', 'status', 'assigned_to', 'risk_type'],
    'activities': ['target_type', 'target_id', 'performed_by', 'created_at'],
    'personal_tasks': ['user_id', 'status', 'scheduled_date', 'due_date'],
    'rd_kanban_items': ['project_id', 'column', 'assignee_id', 'due_at'],
    'materials': ['category_id', 'status', 'name', 'created_at'],
    'contracts': ['project_id', 'status', 'contract_type', 'expiration_date'],
}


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
        # 模型自带 index=True 生成的单列索引名称通常为 ix_<table>_<column>，
        # 这里按列判断，避免为同一列重复建索引。
        single_column_indexes = {
            tuple(idx.get('column_names') or ())[0]
            for idx in indexes
            if len(idx.get('column_names') or ()) == 1
        }
        for column in columns:
            if column not in existing_columns:
                continue
            index_name = f'idx_{table}_{column}'
            if index_name in existing_index_names or column in single_column_indexes:
                continue
            missing.append({'table': table, 'column': column, 'name': index_name})
    return missing


def ensure_indexes(engine, index_defs=None):
    """补建缺失索引，返回本次实际创建的索引数量。"""
    missing = get_missing_indexes(engine, index_defs)
    if not missing:
        return 0
    with engine.begin() as conn:
        for item in missing:
            # 统一加双引号，兼容 column 等 SQLite 关键字作为列名的情况
            conn.execute(text(
                f'CREATE INDEX IF NOT EXISTS "{item["name"]}" '
                f'ON "{item["table"]}" ("{item["column"]}")'
            ))
    return len(missing)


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
