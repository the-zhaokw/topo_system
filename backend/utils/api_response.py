"""统一 API 响应与分页参数工具。

说明：
- 现有接口保持各自的历史响应结构，本模块用于新增/迁移中的接口；
- `success_response` 产出标准的 {success, message, data} 信封；
- `clamp_pagination` 统一收敛分页边界，避免异常分页参数冲击数据库。
"""

from flask import jsonify

MAX_PER_PAGE = 100
DEFAULT_PER_PAGE = 20


def clamp_pagination(page, per_page, default_per_page=DEFAULT_PER_PAGE, max_per_page=MAX_PER_PAGE):
    """将分页参数收敛到安全范围，返回 (page, per_page)。"""
    try:
        page = int(page) if page is not None else 1
    except (TypeError, ValueError):
        page = 1
    try:
        per_page = int(per_page) if per_page is not None else default_per_page
    except (TypeError, ValueError):
        per_page = default_per_page
    return max(page, 1), min(max(per_page, 1), max_per_page)


def pagination_meta(pagination):
    """从 Flask-SQLAlchemy Pagination 对象提取统一分页元数据。"""
    return {
        'total': pagination.total,
        'page': pagination.page,
        'pages': pagination.pages,
        'per_page': pagination.per_page,
    }


def success_response(data=None, message='操作成功', status_code=200, **extra):
    """构造统一成功响应。"""
    payload = {'success': True, 'message': message}
    if data is not None:
        payload['data'] = data
    payload.update(extra)
    return jsonify(payload), status_code


def error_response(message='操作失败', status_code=400, code=None):
    """构造统一错误响应，兼容前端读取 error / message 两种字段。"""
    payload = {'success': False, 'message': message, 'error': message}
    if code:
        payload['code'] = code
    return jsonify(payload), status_code
