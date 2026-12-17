# -*- coding: utf-8 -*-
"""个人计划统计与关联任务归属校验回归。"""
from datetime import date


def grant_plan_view(app, user_id):
    import enhanced_app as e
    user = e.User.query.get(user_id)
    user.custom_permissions = '{"allowed": ["plan:view"], "denied": []}'
    e.db.session.commit()


def test_review_stats_supports_custom_range(client, tokens, auth_headers, seed, app):
    import enhanced_app as e

    with app.app_context():
        grant_plan_view(app, seed['member_id'])
        task = e.PersonalTask(
            user_id=seed['member_id'], title='统计回归任务',
            scheduled_date='2026-12-17', status='todo',
            estimated_minutes=120, actual_minutes=90, tags='开发')
        e.db.session.add(task)
        e.db.session.commit()

    response = client.get('/api/personal-plan/stats/weekly',
                          headers=auth_headers(tokens['member']),
                          query_string={'start_date': '2026-12-15', 'end_date': '2026-12-21'})
    assert response.status_code == 200
    data = response.get_json()['data']
    assert data['tasks_total'] == 1
    assert data['planned_hours'] == 2.0
    assert data['actual_hours'] == 1.5
    assert len(data['daily']) == 7
    assert data['by_type']['开发']['minutes'] == 90

    invalid = client.get('/api/personal-plan/stats/weekly',
                         headers=auth_headers(tokens['member']),
                         query_string={'start_date': 'bad'})
    assert invalid.status_code == 400


def test_task_create_accepts_form_fields_and_update_completion(client, tokens, auth_headers, seed, app):
    with app.app_context():
        grant_plan_view(app, seed['member_id'])
    headers = auth_headers(tokens['member'])
    created = client.post('/api/personal-plan/tasks', headers=headers, json={
        'title': '表单创建回归任务',
        'description': '验证 title 协议',
        'start_date': '2026-12-17',
        'due_date': '2026-12-18',
        'priority': 'high',
        'estimated_minutes': 45,
        'dependencies': [],
        'tags': '回归,测试'
    })
    assert created.status_code == 200, created.get_data(as_text=True)
    body = created.get_json()
    task = body.get('task') or body['data']
    task_id = task['id']
    assert task['title'] == '表单创建回归任务'
    assert task['scheduled_date'] == '2026-12-17'
    assert task['due_date'] == '2026-12-18'

    updated = client.put(f'/api/personal-plan/tasks/{task_id}', headers=headers, json={
        'completed': True,
        'actual_minutes': 40,
        'dependencies': [999]
    })
    assert updated.status_code == 200, updated.get_data(as_text=True)
    updated_body = updated.get_json()
    updated_task = updated_body.get('task') or updated_body['data']
    assert updated_task['completed'] is True
    assert updated_task['status'] == 'done'
    assert updated_task['progress'] == 100
    assert updated_task['actual_minutes'] == 40
    assert updated_task['dependencies'] == [999]


def test_focus_session_can_end_with_naive_or_aware_start(client, tokens, auth_headers, seed, app):
    headers = auth_headers(tokens['member'])
    with app.app_context():
        grant_plan_view(app, seed['member_id'])

    started = client.post('/api/personal-plan/focus/start', headers=headers,
                          json={'duration': 25, 'focus_type': 'pomodoro'})
    assert started.status_code == 200, started.get_data(as_text=True)
    body = started.get_json()
    session = body.get('session') or body['data']
    ended = client.post('/api/personal-plan/focus/end', headers=headers,
                        json={'session_id': session['id'], 'completed': True})
    assert ended.status_code == 200, ended.get_data(as_text=True)

    with app.app_context():
        import enhanced_app as e
        from datetime import datetime, timezone
        legacy = e.FocusSession(
            user_id=seed['member_id'], focus_type='pomodoro',
            planned_duration=25, started_at=datetime.now(timezone.utc))
        e.db.session.add(legacy)
        e.db.session.commit()
        legacy_id = legacy.id
    ended_legacy = client.post('/api/personal-plan/focus/end', headers=headers,
                               json={'session_id': legacy_id, 'completed': False})
    assert ended_legacy.status_code == 200, ended_legacy.get_data(as_text=True)


def test_focus_and_habit_reject_other_users_task(client, tokens, auth_headers, seed, app):
    import enhanced_app as e

    with app.app_context():
        grant_plan_view(app, seed['member_id'])
        task = e.PersonalTask(
            user_id=seed['admin_id'], title='管理员的私人任务',
            scheduled_date=str(date.today()), status='todo')
        e.db.session.add(task)
        e.db.session.commit()
        task_id = task.id

    headers = auth_headers(tokens['member'])
    focus = client.post('/api/personal-plan/focus/start', headers=headers,
                        json={'task_id': task_id, 'duration': 25})
    assert focus.status_code == 404

    habit = client.post('/api/personal-plan/habits/check-in', headers=headers,
                        json={'task_id': task_id, 'duration': 10})
    assert habit.status_code == 404

    own = client.post('/api/personal-plan/focus/start', headers=headers, json={})
    assert own.status_code == 200
