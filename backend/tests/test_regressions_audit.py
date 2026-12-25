# -*- coding: utf-8 -*-
"""系统排查回归测试：路由契约、异常语义与 SELF 数据范围边界。"""
import inspect
import json
import uuid


def test_all_route_parameters_are_declared(app):
    """所有带路径参数的路由，其视图方法必须声明对应参数，否则必现 500。"""
    bad = []
    for rule in app.url_map.iter_rules():
        args = set(rule.arguments)
        if not args:
            continue
        fn = app.view_functions.get(rule.endpoint)
        if not fn:
            continue
        view_class = getattr(fn, 'view_class', None)
        for method in rule.methods & {'GET', 'POST', 'PUT', 'DELETE', 'PATCH'}:
            target = fn
            if view_class is not None:
                meth = getattr(view_class, method.lower(), None)
                if meth is None:
                    continue
                target = meth
            try:
                sig = inspect.signature(target)
            except (TypeError, ValueError):
                continue
            if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()):
                continue
            missing = args - set(sig.parameters)
            if missing:
                bad.append((rule.rule, method, sorted(missing)))
    assert not bad, bad


def test_no_duplicate_route_method_registration(app):
    """同一 URL + HTTP 方法不得被多个端点重复注册。"""
    seen = {}
    for rule in app.url_map.iter_rules():
        for method in rule.methods & {'GET', 'POST', 'PUT', 'DELETE', 'PATCH'}:
            key = (rule.rule, method)
            if key in seen and seen[key] != rule.endpoint:
                raise AssertionError(f'重复路由 {key}: {seen[key]} vs {rule.endpoint}')
            seen[key] = rule.endpoint


def test_positions_routes_are_distinct(client, tokens, auth_headers, app):
    """职位名列表与管理员职位详情列表使用独立路径，互不覆盖。"""
    import enhanced_app as e

    with app.app_context():
        if not e.Position.query.first():
            e.db.session.add(e.Position(name='pytest 职位', description='测试', is_admin=False, is_manager=False))
            e.db.session.commit()

    names = client.get('/api/users/positions', headers=auth_headers(tokens['admin']))
    assert names.status_code == 200
    names_body = names.get_json()
    names_payload = names_body.get('data', names_body)
    assert all(isinstance(x, str) for x in names_payload['positions'])

    detail = client.get('/api/users/positions/detail', headers=auth_headers(tokens['admin']))
    assert detail.status_code == 200
    detail_body = detail.get_json()
    rows = detail_body.get('data', detail_body)['positions']
    assert rows and isinstance(rows[0], dict)
    assert {'name', 'is_admin', 'is_manager', 'user_count'} <= set(rows[0])

    denied = client.get('/api/users/positions/detail', headers=auth_headers(tokens['member']))
    assert denied.status_code == 403


def test_requirement_http_not_found_is_not_wrapped_as_500(client, tokens, auth_headers):
    """get_or_404 抛出的 404 不应被 except Exception 吞掉变成 500。"""
    headers = auth_headers(tokens['admin'])
    for url in ('/api/requirement-versions/99999999',
                '/api/requirement-reviews/99999999'):
        resp = client.get(url, headers=headers)
        assert resp.status_code == 404, (url, resp.status_code, resp.get_data(as_text=True))
        body = resp.get_json()
        assert '404 Not Found' not in json.dumps(body, ensure_ascii=False)


def test_contract_resource_detail_routes_do_not_500(client, tokens, auth_headers):
    """合同交付/付款/里程碑的详情路径参数必须被方法接收，未命中返回 404。"""
    headers = auth_headers(tokens['admin'])
    for url in ('/api/contracts/99999999/deliveries/99999999',
                '/api/contracts/99999999/payments/99999999',
                '/api/contracts/delivery/milestones/99999999/production_complete'):
        resp = client.get(url, headers=headers)
        assert resp.status_code == 404, (url, resp.status_code, resp.get_data(as_text=True))


def test_self_scope_cannot_access_others_bug_detail(client, tokens, auth_headers, seed, app):
    """SELF 范围用户只能查看归属自己的缺陷，不得通过详情接口越权。"""
    import enhanced_app as e

    with app.app_context():
        member = e.User(
            username='pytest_scope_' + uuid.uuid4().hex[:6],
            email='scope_' + uuid.uuid4().hex[:6] + '@example.com',
            salt='',
            role='user',
            is_active=True,
            custom_permissions=json.dumps({'allowed': ['bug:view', 'bug:edit'], 'denied': []}),
        )
        member.set_password('scope123')
        e.db.session.add(member)
        e.db.session.commit()

        project = e.Project(
            name='scope project',
            code='SCP-' + uuid.uuid4().hex[:6],
            status='active',
            owner_id=seed['admin_id'],
            manager_id=seed['admin_id'],
            created_by=seed['admin_id'],
        )
        e.db.session.add(project)
        e.db.session.commit()
        e.db.session.add(e.ProjectMember(
            project_id=project.id, user_id=member.id, role='developer'))
        other_bug = e.Bug(
            title='other user bug', description='d', project_id=project.id,
            reported_by=seed['admin_id'], status='new', priority='medium', severity='high')
        own_bug = e.Bug(
            title='own bug', description='d', project_id=project.id,
            reported_by=member.id, status='new', priority='medium', severity='high')
        e.db.session.add_all([other_bug, own_bug])
        e.db.session.commit()
        other_id, own_id, member_id = other_bug.id, own_bug.id, member.id

    from flask_jwt_extended import create_access_token
    with app.app_context():
        token = create_access_token(identity=str(member_id))
    headers = auth_headers(token)

    denied = client.get(f'/api/bugs/{other_id}', headers=headers)
    assert denied.status_code == 403
    allowed = client.get(f'/api/bugs/{own_id}', headers=headers)
    assert allowed.status_code == 200
    assert allowed.get_json()['data']['bug']['title'] == 'own bug'


def test_pagination_is_clamped_for_non_admin_endpoints(client, tokens, auth_headers, app):
    """分页参数必须收敛到安全上限，非法值回退默认值。"""
    from utils.api_response import clamp_pagination
    assert clamp_pagination('abc', '999999') == (1, 100)
    assert clamp_pagination(0, -5) == (1, 1)
    assert clamp_pagination('3', '500', default_per_page=10, max_per_page=200) == (3, 200)

    headers = auth_headers(tokens['admin'])
    for url in ('/api/attendance/records', '/api/contracts', '/api/knowledge/articles',
                '/api/audit/logs', '/api/materials/', '/api/risks'):
        resp = client.get(url, headers=headers,
                          query_string={'page': 'abc', 'per_page': '999999'})
        assert resp.status_code < 500, (url, resp.status_code)


def test_safe_commit_rolls_back_on_integrity_error(app):
    """事务提交失败后必须回滚，避免后续查询触发 PendingRollbackError。"""
    import pytest
    import enhanced_app as e

    with app.app_context():
        e.db.session.add(e.Department(name='pytest 事务回滚部门'))
        e.db.session.commit()
        e.db.session.add(e.Department(name='pytest 事务回滚部门'))
        with pytest.raises(Exception):
            e.safe_commit()
        assert e.db.session.is_active is True
        assert e.Department.query.filter_by(name='pytest 事务回滚部门').count() == 1


def test_new_permission_guards_deny_non_admin(client, tokens, auth_headers):
    """新增蓝图/资源守卫对普通用户拒绝、对管理员放行。"""
    admin_headers = auth_headers(tokens['admin'])
    member_headers = auth_headers(tokens['member'])

    assert client.get('/api/monitoring/dashboard', headers=admin_headers).status_code == 200
    assert client.get('/api/monitoring/dashboard', headers=member_headers).status_code == 403

    assert client.post('/api/perf/cache/clear', headers=admin_headers, json={}).status_code == 200
    assert client.post('/api/perf/cache/clear', headers=member_headers, json={}).status_code == 403

    assert client.get('/api/notifications/email/config', headers=admin_headers).status_code == 200
    assert client.get('/api/notifications/email/config', headers=member_headers).status_code == 403


def test_monitoring_endpoints_do_not_block_on_cpu_sampling(client, tokens, auth_headers):
    """监控/性能接口不得在请求内阻塞 1~2 秒采样 CPU。"""
    import time
    headers = auth_headers(tokens['admin'])
    for url in ('/api/monitoring/performance', '/api/monitoring/dashboard',
                '/api/perf/metrics'):
        start = time.perf_counter()
        resp = client.get(url, headers=headers)
        elapsed = time.perf_counter() - start
        assert resp.status_code < 500, (url, resp.status_code)
        assert elapsed < 0.5, (url, f'{elapsed:.3f}s')


def test_performance_indexes_include_high_frequency_tables(app):
    """高频查询表（项目/知识库/用户/考勤）必须具备基础索引定义。"""
    from sqlalchemy import create_engine
    from utils.db_maintenance import PERFORMANCE_INDEXES, get_missing_indexes

    assert ('status', 'created_at') in PERFORMANCE_INDEXES['projects']
    assert ('status', 'created_at') in PERFORMANCE_INDEXES['knowledge_articles']
    assert 'is_active' in PERFORMANCE_INDEXES['users']
    assert 'record_date' in PERFORMANCE_INDEXES['attendance_records']

    engine = create_engine('sqlite:///:memory:')
    with app.app_context():
        assert get_missing_indexes(engine) == []  # 空库上全部跳过，不报错
