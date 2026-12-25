# -*- coding: utf-8 -*-
"""合同风险详情路由回归测试。"""


def test_contract_risk_detail_and_cross_contract_access(client, tokens, auth_headers, app):
    import enhanced_app as e

    with app.app_context():
        contract = e.Contract(
            contract_no='PYTEST-RISK-001', title='风险回归合同',
            contract_type='sales', status='active')
        other = e.Contract(
            contract_no='PYTEST-RISK-002', title='其他合同',
            contract_type='sales', status='active')
        e.db.session.add_all([contract, other])
        e.db.session.commit()
        risk = e.ContractRisk(
            contract_id=contract.id, risk_type='delivery',
            risk_description='回归风险', status='identified')
        e.db.session.add(risk)
        e.db.session.commit()
        contract_id, other_id, risk_id = contract.id, other.id, risk.id

    headers = auth_headers(tokens['admin'])
    response = client.get(f'/api/contracts/{contract_id}/risks/{risk_id}', headers=headers)
    assert response.status_code == 200, response.get_data(as_text=True)
    body = response.get_json()
    risk_body = body.get('risk') or body['data']['risk']
    assert risk_body['risk_description'] == '回归风险'

    wrong_contract = client.get(
        f'/api/contracts/{other_id}/risks/{risk_id}', headers=headers)
    assert wrong_contract.status_code == 404

    updated = client.put(
        f'/api/contracts/{contract_id}/risks/{risk_id}', headers=headers,
        json={'status': 'resolved'})
    assert updated.status_code == 200, updated.get_data(as_text=True)

    empty_body = client.put(
        f'/api/contracts/{contract_id}/risks/{risk_id}', headers=headers)
    assert empty_body.status_code == 200
