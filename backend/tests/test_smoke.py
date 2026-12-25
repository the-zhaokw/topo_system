# -*- coding: utf-8 -*-
"""冒烟测试：应用启动、认证、核心读接口、研发看板主流程。"""


def test_health(client):
    resp = client.get('/api/health')
    assert resp.status_code == 200


def test_login_success_and_failure(client):
    ok = client.post('/api/auth/login', json={
        'username': 'pytest_admin', 'password': 'admin123'})
    assert ok.status_code == 200
    payload = ok.get_json()
    assert payload.get('success') is True
    assert payload.get('data', {}).get('access_token')

    bad = client.post('/api/auth/login', json={
        'username': 'pytest_admin', 'password': 'wrong'})
    assert bad.status_code == 401


def test_protected_endpoint_requires_token(client):
    resp = client.get('/api/projects')
    assert resp.status_code == 401


def test_project_and_bug_read(client, tokens, auth_headers, seed):
    headers = auth_headers(tokens['admin'])

    projects = client.get('/api/projects', headers=headers)
    assert projects.status_code == 200

    bug = client.get(f"/api/bugs/{seed['bug_id']}", headers=headers)
    assert bug.status_code == 200
    body = bug.get_json()
    assert body.get('success') is True
    assert body.get('data', {}).get('bug', {}).get('title') == 'pytest Bug'


def test_rd_kanban_main_flow(client, tokens, auth_headers, seed):
    headers = auth_headers(tokens['member'])
    project_id = seed['project_id']

    board = client.get(f'/api/rd-kanban/{project_id}', headers=headers)
    assert board.status_code == 200
    board_body = board.get_json()
    assert board_body.get('success') is True
    assert len(board_body.get('columns', [])) >= 7

    created = client.post('/api/rd-kanban', headers=headers, json={
        'project_id': project_id,
        'column': 'in_progress',
        'title': 'pytest 看板卡片',
    })
    assert created.status_code == 200
    item = created.get_json()['item']
    item_id = item['id']

    updated = client.put(f'/api/rd-kanban/{item_id}', headers=headers, json={
        'title': 'pytest 看板卡片（已更新）',
        'column': 'completed',
    })
    assert updated.status_code == 200
    assert updated.get_json()['item']['column'] == 'completed'

    detail = client.get(f'/api/rd-kanban/{item_id}/detail', headers=headers)
    assert detail.status_code == 200

    # 关联 Bug
    link_resp = client.post(f'/api/rd-kanban/{item_id}/links', headers=headers, json={
        'link_type': 'bug', 'target_id': seed['bug_id']})
    assert link_resp.status_code == 200
    link_id = link_resp.get_json()['link']['id']

    links = client.get(f'/api/rd-kanban/{item_id}/links', headers=headers)
    assert links.status_code == 200
    assert len(links.get_json()['links']) == 1

    detail_with_link = client.get(f'/api/rd-kanban/{item_id}/detail', headers=headers)
    assert len(detail_with_link.get_json().get('links', [])) == 1

    candidates = client.get(
        f"/api/rd-kanban/{project_id}/link-candidates",
        headers=headers, query_string={'type': 'requirement', 'keyword': 'pytest'})
    assert candidates.status_code == 200
    assert len(candidates.get_json()['items']) >= 1

    # 周报发布 + SLA 扫描
    publish = client.post(
        f'/api/rd-kanban/{project_id}/weekly-summary/publish',
        headers=headers, json={'notify': False})
    assert publish.status_code == 200
    assert publish.get_json()['item_id']

    scan = client.post(
        f'/api/rd-kanban/{project_id}/sla/scan',
        headers=headers, json={'notify': False})
    assert scan.status_code == 200

    deleted_link = client.delete(f'/api/rd-kanban/links/{link_id}', headers=headers)
    assert deleted_link.status_code == 200

    comment = client.post(f'/api/rd-kanban/{item_id}/comments', headers=headers, json={
        'content': 'pytest 评论',
    })
    assert comment.status_code == 200

    stats = client.get(f'/api/rd-kanban/{project_id}/stats', headers=headers)
    assert stats.status_code == 200
    metrics = stats.get_json()['metrics']
    assert metrics['completed_7d'] >= 1
    assert metrics['avg_cycle_hours'] >= 0
    assert len(metrics['throughput']) == 8

    weekly = client.get(f'/api/rd-kanban/{project_id}/weekly-summary', headers=headers)
    assert weekly.status_code == 200

    deleted = client.delete(f'/api/rd-kanban/{item_id}', headers=headers)
    assert deleted.status_code == 200


def test_rd_kanban_rejects_non_member(client, tokens, auth_headers, seed):
    resp = client.get(
        f"/api/rd-kanban/{seed['project_id']}",
        headers=auth_headers(tokens['outsider']))
    assert resp.status_code == 403


def test_get_routes_do_not_return_500(app, client, tokens, auth_headers):
    """全量 GET 路由冒烟：只要求不出现 5xx。

    依赖外部环境（文件、邮件、系统指标）或明确需要路径参数的接口不在此列。
    """
    headers = auth_headers(tokens['admin'])
    skip_prefixes = (
        '/api/docs',
        '/api/monitoring',
        '/api/perf',
        '/api/system',
        '/api/export',
        '/api/audit/export',
        '/api/data/export',
    )

    failures = []
    rules = sorted(
        (rule for rule in app.url_map.iter_rules()
         if 'GET' in rule.methods
         and rule.rule.startswith('/api/')
         and '<' not in rule.rule
         and not rule.rule.startswith(skip_prefixes)),
        key=lambda r: r.rule,
    )
    assert len(rules) > 50

    for rule in rules:
        resp = client.get(rule.rule, headers=headers)
        if resp.status_code >= 500:
            failures.append((rule.rule, resp.status_code,
                             resp.get_data(as_text=True)[:200]))

    assert not failures, failures
