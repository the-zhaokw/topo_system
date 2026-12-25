# -*- coding: utf-8 -*-
"""考勤详情读取与本人记录修正权限回归。"""
from datetime import datetime


def test_attendance_detail_requires_jwt(client):
    assert client.get('/api/attendance/records/1').status_code == 401


def test_attendance_record_update_permissions_and_time(client, tokens, auth_headers, seed, app):
    import enhanced_app as e

    with app.app_context():
        own = e.AttendanceRecord(
            user_id=seed['member_id'], record_date=datetime(2026, 12, 17),
            status='normal', clock_in_time=datetime(2026, 12, 17, 9, 0),
            clock_out_time=datetime(2026, 12, 17, 18, 0), note='原备注')
        other = e.AttendanceRecord(
            user_id=seed['admin_id'], record_date=datetime(2026, 12, 17),
            status='normal', clock_in_time=datetime(2026, 12, 17, 9, 0),
            clock_out_time=datetime(2026, 12, 17, 18, 0))
        e.db.session.add_all([own, other])
        e.db.session.commit()
        own_id, other_id = own.id, other.id

    member_headers = auth_headers(tokens['member'])
    detail = client.get(f'/api/attendance/records/{own_id}', headers=member_headers)
    assert detail.status_code == 200

    forbidden = client.put(f'/api/attendance/records/{other_id}',
                           headers=member_headers, json={'note': '越权修改'})
    assert forbidden.status_code == 403

    invalid = client.put(f'/api/attendance/records/{own_id}', headers=member_headers, json={
        'clock_in_time': '19:00', 'clock_out_time': '18:00'})
    assert invalid.status_code == 400

    updated = client.put(f'/api/attendance/records/{own_id}', headers=member_headers, json={
        'clock_in_time': '09:15', 'clock_out_time': '18:30', 'notes': '本人修正'})
    assert updated.status_code == 200, updated.get_data(as_text=True)

    with app.app_context():
        record = e.AttendanceRecord.query.get(own_id)
        assert record.clock_in_time.strftime('%Y-%m-%d %H:%M') == '2026-12-17 09:15'
        assert record.clock_out_time.strftime('%Y-%m-%d %H:%M') == '2026-12-17 18:30'
        assert record.note == '本人修正'
