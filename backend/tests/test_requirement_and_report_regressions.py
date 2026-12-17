# -*- coding: utf-8 -*-
"""需求搜索、测试用例编号与自定义报表的回归测试。"""


def test_requirement_item_search_scoped_to_project(client, tokens, auth_headers, seed, app):
    headers = auth_headers(tokens['member'])
    response = client.get(
        '/api/requirement-items/search',
        headers=headers,
        query_string={'project_id': seed['project_id'], 'search': 'pytest', 'priority': 'bad'},
    )
    assert response.status_code == 400

    response = client.get(
        '/api/requirement-items/search',
        headers=headers,
        query_string={'project_id': seed['project_id'], 'search': 'pytest', 'priority': '1'},
    )
    assert response.status_code == 200
    assert response.get_json()['total'] == 0

    response = client.get(
        '/api/requirement-items/search',
        headers=headers,
        query_string={'project_id': seed['project_id'], 'search': 'pytest'},
    )
    assert response.status_code == 200
    body = response.get_json()
    assert body['total'] >= 1
    assert body['items'][0]['id'] == seed['requirement_id']

    outsider = client.get(
        '/api/requirement-items/search',
        headers=auth_headers(tokens['outsider']),
        query_string={'project_id': seed['project_id']},
    )
    assert outsider.status_code == 403

    missing_project = client.get(
        '/api/requirement-items/search', headers=headers)
    assert missing_project.status_code == 400


def test_requirement_document_invalid_priority_returns_400(client, tokens, auth_headers, seed):
    response = client.get(
        f"/api/requirement-documents/{seed['doc_id']}/items",
        headers=auth_headers(tokens['admin']),
        query_string={'priority': 'not-a-number'},
    )
    # 非法筛选参数应返回明确的 400，而不是被当作服务器内部错误。
    assert response.status_code == 400


def test_test_case_identifier_skips_deleted_sequence(client, tokens, auth_headers, seed, app):
    import enhanced_app as e

    headers = auth_headers(tokens['admin'])
    first = client.post('/api/test-management/cases', headers=headers, json={
        'suite_id': seed['suite_id'], 'title': '编号回归用例一'})
    assert first.status_code in (200, 201), first.get_data(as_text=True)
    first_body = first.get_json()
    first_id = first_body.get('id') or first_body['data']['id']

    second = client.post('/api/test-management/cases', headers=headers, json={
        'suite_id': seed['suite_id'], 'title': '编号回归用例二'})
    assert second.status_code in (200, 201), second.get_data(as_text=True)
    second_body = second.get_json()
    second_identifier = second_body.get('identifier') or second_body['data']['identifier']

    deleted = client.delete(f'/api/test-management/cases/{first_id}', headers=headers)
    assert deleted.status_code == 200

    third = client.post('/api/test-management/cases', headers=headers, json={
        'suite_id': seed['suite_id'], 'title': '编号回归用例三'})
    assert third.status_code in (200, 201), third.get_data(as_text=True)
    third_body = third.get_json()
    third_identifier = third_body.get('identifier') or third_body['data']['identifier']
    assert third_identifier != second_identifier

    with app.app_context():
        identifiers = {
            row[0] for row in e.db.session.query(e.TestCase.identifier).filter_by(
                suite_id=seed['suite_id']).all()
        }
    assert len(identifiers) == 3


def test_custom_report_templates_persist_and_isolated(client, tokens, auth_headers):
    admin_headers = auth_headers(tokens['admin'])
    member_headers = auth_headers(tokens['member'])
    payload = {
        'name': '回归模板',
        'config': {'name': '回归模板', 'charts': [
            {'type': 'line', 'dimension': 'trend', 'title': '趋势'}]},
    }
    created = client.post('/api/bug-statistics/custom-report/templates',
                          headers=admin_headers, json=payload)
    assert created.status_code in (200, 201), created.get_data(as_text=True)
    created_body = created.get_json()
    template_id = created_body.get('template_id') or created_body['data']['template_id']

    listed = client.get('/api/bug-statistics/custom-report/templates', headers=admin_headers)
    assert listed.status_code == 200
    list_body = listed.get_json()
    templates = list_body.get('templates') or list_body['data']['templates']
    assert any(item['id'] == template_id and item['config']['name'] == '回归模板'
               for item in templates)

    forbidden = client.delete(
        f'/api/bug-statistics/custom-report/templates/{template_id}', headers=member_headers)
    assert forbidden.status_code == 404

    deleted = client.delete(
        f'/api/bug-statistics/custom-report/templates/{template_id}', headers=admin_headers)
    assert deleted.status_code == 200


def test_custom_report_export_is_excel(client, tokens, auth_headers, seed):
    response = client.post('/api/bug-statistics/custom-report/export',
                           headers=auth_headers(tokens['admin']), json={
        'name': '回归导出',
        'project_ids': [seed['project_id']],
        'charts': [{'type': 'pie', 'dimension': 'status', 'title': '状态分布'}],
    })
    assert response.status_code == 200, response.get_data(as_text=True)[:500]
    assert response.data[:2] == b'PK'
    assert 'spreadsheetml' in response.content_type
