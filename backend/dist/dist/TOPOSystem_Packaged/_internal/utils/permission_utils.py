"""
权限处理工具模块（兼容层）
============================

历史实现依赖不存在的 `models` 模块，且权限判定口径与统一权限体系不一致。
现统一委托给 `utils.permission_unified`，保留原有函数签名以兼容潜在调用方。
"""
from flask_jwt_extended import jwt_required

from utils.permission_unified import (
    check_perm as _check_perm,
    require_perm as _require_perm,
    require_admin as _require_admin_decorator,
    _get_current_user as _get_current_user,
)


def require_admin(f):
    """管理员权限装饰器（兼容旧的无括号用法 @require_admin）。"""
    return _require_admin_decorator()(f)


def require_permission(permission_name):
    """权限检查装饰器（兼容旧签名，内部统一到 check_perm）。"""
    return _require_perm(permission_name)


def require_login(f):
    """登录检查装饰器（兼容旧签名，内部统一到 jwt_required）。"""
    return jwt_required()(f)


def get_current_user():
    """获取当前登录用户对象。"""
    return _get_current_user()


def check_user_permission(user, permission):
    """检查用户是否有指定权限。"""
    return _check_perm(user, permission)


__all__ = [
    'require_permission',
    'require_login',
    'require_admin',
    'get_current_user',
    'check_user_permission',
]
