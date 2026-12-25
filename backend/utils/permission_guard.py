# -*- coding: utf-8 -*-
"""蓝图级统一权限守卫工厂。

设计目标
--------
1. 把「端点 -> 权限码」的映射集中声明，避免在各视图函数里散落重复校验。
2. 默认拒绝未声明端点（fail-closed），防止后续新增接口遗漏权限检查。
3. 与既有权限模型兼容：check_perm 内置系统管理员放行，
   对从未授予普通职位的管理域端点可用 require_admin 模式。

用法：
    from utils.permission_guard import register_blueprint_guard
    register_blueprint_guard(bp, {
        'create_x': 'x:create',
        'get_y': 'x:view',
        'public_self_service': None,  # 仅 JWT 放行
    }, admin_only=True)
"""
def register_blueprint_guard(bp, endpoint_codes=None, *, method_codes=None,
                             admin_only=False, allow_endpoints=(), allow_paths=(),
                             guard_name=None):
    """为蓝图注册 before_request 权限守卫。

    Args:
        bp: Flask Blueprint
        endpoint_codes: {短端点名: 权限码或 None}；None 表示仅 JWT 放行
        method_codes: {HTTP_METHOD: 权限码}，当端点未显式声明时使用
        admin_only: True 时未显式声明的端点仅允许系统管理员
        allow_endpoints: 仅 JWT 放行的短端点名集合
        allow_paths: 仅 JWT 放行的路径前缀集合
        guard_name: 守卫函数名（默认 _guard_<蓝图名>）
    """
    from flask import request, jsonify
    from flask_jwt_extended import verify_jwt_in_request, get_jwt_identity
    from utils.permission_unified import check_perm, is_system_admin

    endpoint_codes = dict(endpoint_codes or {})
    method_codes = dict(method_codes or {})
    allow_endpoints = set(allow_endpoints)
    allow_paths = tuple(allow_paths)
    name = guard_name or f'_guard_{bp.name}'

    @bp.before_request
    def guard():
        if request.method == 'OPTIONS':
            return None
        try:
            verify_jwt_in_request()
        except Exception:
            return jsonify({'error': '未登录或登录已过期', 'code': 'UNAUTHORIZED'}), 401

        path = request.path or ''
        if any(path.startswith(p) for p in allow_paths):
            return None

        short = request.endpoint.rsplit('.', 1)[-1] if request.endpoint else ''
        if short in allow_endpoints:
            return None

        code = endpoint_codes.get(short, '__unmapped__')
        if code == '__unmapped__':
            code = method_codes.get(request.method)
            if code is None and admin_only:
                code = '__admin__'
        if code is None:
            return None

        from enhanced_app import User
        user = User.query.get(get_jwt_identity())
        if not user:
            return jsonify({'error': '用户不存在', 'code': 'UNAUTHORIZED'}), 401

        if code == '__admin__':
            if not is_system_admin(user):
                return jsonify({'error': '需要管理员权限', 'code': 'ADMIN_REQUIRED'}), 403
            return None

        if not check_perm(user, code):
            return jsonify({
                'error': f'缺少权限：{code}',
                'code': 'PERMISSION_DENIED',
                'required_permission': code,
            }), 403
        return None

    guard.__name__ = name
    guard.__qualname__ = name
    return guard


# ---------------------------------------------------------------------------
# 各蓝图权限映射（仅使用在实例库中已有职位授权覆盖的权限码；
# 从未授予普通职位的管理域操作统一要求系统管理员）
# ---------------------------------------------------------------------------
BLUEPRINT_GUARDS = {
    'bug_statistics': dict(
        # 自定义报表模板按 user_id 严格隔离，属用户自服务接口
        allow_paths=('/api/bug-statistics/custom-report/templates',),
        method_codes={
            'GET': 'bug:view_statistics',
            'POST': 'data:export',
            'DELETE': 'data:export',
        },
    ),
    'requirements': dict(
        allow_endpoints={'get_my_requirement_todos'},
        endpoint_codes={
            'create_requirement_document': 'requirement:doc_create',
            'delete_requirement_document': '__admin__',
            'change_document_status': '__admin__',
            'create_document_version': 'requirement:doc_version',
            'initiate_review': 'requirement:doc_review',
            'rollback_to_version': '__admin__',
            'initiate_item_review': 'requirement:doc_review',
            'delete_comment': 'requirement:comment',
            'delete_requirement_item': 'requirement:item_delete',
            'change_item_status': '__admin__',
            'copy_requirement_item': 'requirement:item_create',
            'move_requirement_item': 'requirement:item_edit',
            'update_requirement_item': 'requirement:item_edit',
            'approve_item_review': 'requirement:doc_review',
            'reject_item_review': 'requirement:doc_review',
            'cancel_item_review': 'requirement:doc_review',
        },
        # GET 由各视图内的 check_project_permission 做项目级范围判定
        method_codes={'GET': None},
    ),
    'users': dict(
        allow_endpoints={
            'get_positions', 'get_approvers', 'get_all_permissions',
            'get_module_permissions_catalog', 'update_user_activity',
            'get_user_permissions', 'list_permission_templates',
            'get_permission_template',
        },
        endpoint_codes={
            'delete_user': '__admin__',
            'update_user': 'user:edit',
            'update_user_status': 'user:disable',
            'reset_user_password': 'user:reset_password',
            'create_permission_template': '__admin__',
            'update_permission_template': '__admin__',
            'delete_permission_template': '__admin__',
            'apply_permission_template': '__admin__',
            'update_user_permissions': '__admin__',
            'update_user_module_permissions': '__admin__',
            'reset_user_module_permissions': '__admin__',
        },
    ),
    'attendance': dict(endpoint_codes={
        'clock_in': 'attendance:clock_in',
        'clock_out': 'attendance:clock_out',
        'delete_attendance_record': 'attendance:manage',
        'import_attendance_records': 'attendance:manage',
        'get_employee_attendance_summary': 'attendance:report',
        'export_employee_attendance_summary': 'attendance:export',
        'get_attendance_confirmations': 'attendance:view',
        'save_confirmation': 'attendance:manage',
        'send_attendance_confirmations': 'attendance:manage',
    }),
    'activities': dict(endpoint_codes={
        'export_activities': '__admin__',
        'delete_activity': '__admin__',
    }, method_codes={
        'GET': 'activity:view',
        'POST': 'activity:create',
        'DELETE': '__admin__',
    }),
    'work_logs': dict(method_codes={
        'GET': 'worklog:view',
        'POST': 'worklog:create',
        'PUT': 'worklog:edit',
        'DELETE': '__admin__',
    }),
    'risks': dict(endpoint_codes={
        'get_risk_matrix': 'risk:view_matrix',
        'get_risk_statistics': 'risk:view_statistics',
    }, method_codes={
        'GET': 'risk:view',
        'POST': 'risk:create',
        'PUT': 'risk:edit',
        'DELETE': '__admin__',
    }),
    'notifications': dict(
        # 邮件发送与配置属管理操作；站内通知读写为本人自服务
        endpoint_codes={
            'send_bug_notification_email': '__admin__',
            'send_email': '__admin__',
            'send_test_email': '__admin__',
            'send_test_notification': '__admin__',
            'get_email_config': '__admin__',
        },
        allow_endpoints={
            'get_notifications', 'get_unread_count', 'get_notification_type_stats',
            'mark_as_read', 'mark_all_as_read', 'delete_notification',
        },
    ),
    'todos': dict(method_codes={'GET': 'todo:view'}),
    'monitoring': dict(admin_only=True),
    'performance': dict(admin_only=True),
    'data': dict(endpoint_codes={
        'export_data': 'data:export',
        'import_data': '__admin__',
    }, allow_endpoints={
        'get_import_templates', 'download_template', 'get_data_statistics',
    }),
    'export': dict(endpoint_codes={
        'genericexportresource': 'data:export',
    }, allow_endpoints={'exporttemplateresource'}),
    'contracts_statistics': dict(method_codes={'GET': 'contract:view_statistics'}),
    'delivery_tracking': dict(method_codes={
        'GET': 'contract:view',
        'POST': 'contract:edit',
        'PUT': 'contract:edit',
    }),
    'contracts_enhanced': dict(method_codes={
        'GET': 'contract:view',
        'POST': 'contract:edit',
    }),
    'wiki': dict(method_codes={
        'GET': None,
        'POST': 'knowledge:article_create',
        'PUT': 'knowledge:article_edit',
        'DELETE': '__admin__',
    }),
}


def apply_blueprint_guard(bp):
    """按集中配置为指定蓝图注册权限守卫（幂等）。"""
    cfg = BLUEPRINT_GUARDS.get(bp.name)
    if not cfg:
        return
    if any(getattr(fn, '__name__', '') == f'_guard_{bp.name}'
           for fn in bp.before_request_funcs.get(None, [])):
        return
    register_blueprint_guard(bp, **cfg)


# Flask-RESTful 资源没有独立蓝图对象，按资源端点名集中映射
RESOURCE_GUARDS = {
    # delivery_tracking
    'sitedeliverydashboardresource': {'GET': 'contract:view'},
    'deliverydelaywarningresource': {'GET': 'contract:view'},
    'siteequipmenttrackerresource': {'GET': 'contract:view'},
    'deliverytimelineresource': {'GET': 'contract:view'},
    'deliverystatustransitionresource': {'GET': 'contract:view', 'POST': 'contract:edit'},
    'deliverymilestoneresource': {'GET': 'contract:view', 'POST': 'contract:edit', 'PUT': 'contract:edit'},
    'bomvalidationresource': {'POST': 'contract:edit'},
    # contracts_enhanced
    'intellectualpropertyanalysisresource': {'GET': 'contract:view', 'POST': 'contract:edit'},
    'exportcontrolcheckresource': {'POST': 'contract:edit'},
    'contractriskscanresource': {'POST': 'contract:edit'},
    'workflowroutingresource': {'POST': 'contract:edit'},
    # performance
    'cachestatsresource': {'__all__': '__admin__'},
    'performancemetricsresource': {'__all__': '__admin__'},
    'cacheclearresource': {'__all__': '__admin__'},
    'databaseoptimizationresource': {'__all__': '__admin__'},
    # export
    'genericexportresource': {'POST': 'data:export'},
    'exporttemplateresource': {'GET': None},
}


def register_resource_guard(app):
    """为没有独立蓝图的 Flask-RESTful 资源注册统一守卫。

    必须挂在 app 层：Flask 嵌套蓝图中，父蓝图的 before_request 不会作用于子蓝图路由。
    """
    from flask import request, jsonify
    from flask_jwt_extended import verify_jwt_in_request, get_jwt_identity
    from utils.permission_unified import check_perm, is_system_admin

    @app.before_request
    def _guard_api_resources():
        if request.method == 'OPTIONS' or not request.endpoint:
            return None
        short = request.endpoint.rsplit('.', 1)[-1]
        mapping = RESOURCE_GUARDS.get(short)
        if not mapping:
            return None
        code = mapping.get('__all__', mapping.get(request.method, '__unmapped__'))
        if code == '__unmapped__':
            return jsonify({'error': '接口未声明权限', 'code': 'PERMISSION_DENIED'}), 403
        if code is None:
            return None
        try:
            verify_jwt_in_request()
        except Exception:
            return jsonify({'error': '未登录或登录已过期', 'code': 'UNAUTHORIZED'}), 401
        from enhanced_app import User
        user = User.query.get(get_jwt_identity())
        if not user:
            return jsonify({'error': '用户不存在', 'code': 'UNAUTHORIZED'}), 401
        if code == '__admin__':
            if not is_system_admin(user):
                return jsonify({'error': '需要管理员权限', 'code': 'ADMIN_REQUIRED'}), 403
            return None
        if not check_perm(user, code):
            return jsonify({
                'error': f'缺少权限：{code}',
                'code': 'PERMISSION_DENIED',
                'required_permission': code,
            }), 403
        return None
