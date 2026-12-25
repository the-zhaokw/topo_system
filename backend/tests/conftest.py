# -*- coding: utf-8 -*-
"""pytest 公共夹具：临时 SQLite + 应用初始化 + 基础测试数据。"""
import os
import sys
import tempfile
import uuid

import pytest

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)


@pytest.fixture(scope='session')
def app():
    """使用临时 SQLite 文件启动真实 Flask 应用（注册全部蓝图）。"""
    os.environ.setdefault('FLASK_ENV', 'testing')

    import enhanced_app
    from config.extensions import init_extensions

    fd, db_path = tempfile.mkstemp(prefix='topo_pytest_', suffix='.db')
    os.close(fd)

    application = enhanced_app.app
    application.config.update(
        TESTING=True,
        SQLALCHEMY_DATABASE_URI='sqlite:///' + db_path.replace('\\', '/'),
        JWT_SECRET_KEY='pytest-secret-key',
        # 容忍测试环境系统时钟回拨及同一秒内签发的 iat 校验误差。
        JWT_DECODE_LEEWAY=30,
    )

    enhanced_app.register_api_blueprints()
    init_extensions(application)

    with application.app_context():
        enhanced_app.db.create_all()

    yield application

    with application.app_context():
        enhanced_app.db.session.remove()
        enhanced_app.db.drop_all()
    try:
        os.remove(db_path)
    except OSError:
        pass


@pytest.fixture(scope='session')
def seed(app):
    """写入最小可用数据集，返回各实体 ID。"""
    import enhanced_app as e

    with app.app_context():
        admin = e.User(
            username='pytest_admin',
            email='pytest_admin@example.com',
            salt='',
            role='admin',
            is_admin=True,
            is_super_admin=True,
            is_active=True,
        )
        admin.set_password('admin123')

        member = e.User(
            username='pytest_member',
            email='pytest_member@example.com',
            salt='',
            role='user',
            is_active=True,
        )
        member.set_password('member123')

        outsider = e.User(
            username='pytest_outsider',
            email='pytest_outsider@example.com',
            salt='',
            role='user',
            is_active=True,
        )
        outsider.set_password('outsider123')

        e.db.session.add_all([admin, member, outsider])
        e.db.session.commit()

        project = e.Project(
            name='pytest 项目',
            code='PYTEST-' + uuid.uuid4().hex[:8],
            status='active',
            owner_id=admin.id,
            manager_id=admin.id,
            created_by=admin.id,
        )
        e.db.session.add(project)
        e.db.session.commit()

        e.db.session.add(e.ProjectMember(
            project_id=project.id, user_id=member.id, role='developer'))

        document = e.RequirementDocument(
            project_id=project.id, name='pytest 需求文档', created_by=admin.id)
        e.db.session.add(document)
        e.db.session.commit()

        requirement = e.RequirementItem(
            doc_id=document.id, identifier='REQ-PYTEST-001',
            title='pytest 需求条目', status='approved', created_by=admin.id)
        bug = e.Bug(
            title='pytest Bug', description='pytest bug description',
            project_id=project.id, reported_by=admin.id,
            status='new', priority='medium', severity='high')
        e.db.session.add_all([requirement, bug])
        e.db.session.commit()

        suite = e.TestSuite(
            project_id=project.id, name='pytest 测试集', created_by=admin.id)
        e.db.session.add(suite)
        e.db.session.commit()

        case = e.TestCase(
            suite_id=suite.id, identifier='TC-PYTEST-001',
            title='pytest 测试用例', created_by=admin.id)
        e.db.session.add(case)
        e.db.session.commit()

        return {
            'admin_id': admin.id,
            'member_id': member.id,
            'outsider_id': outsider.id,
            'project_id': project.id,
            'doc_id': document.id,
            'requirement_id': requirement.id,
            'bug_id': bug.id,
            'suite_id': suite.id,
            'case_id': case.id,
        }


@pytest.fixture(scope='session')
def tokens(app, seed):
    """为三个测试用户签发 JWT。"""
    from flask_jwt_extended import create_access_token

    with app.app_context():
        return {
            'admin': create_access_token(identity=str(seed['admin_id'])),
            'member': create_access_token(identity=str(seed['member_id'])),
            'outsider': create_access_token(identity=str(seed['outsider_id'])),
        }


@pytest.fixture
def client(app, seed):
    # 依赖 seed，确保使用 client 的测试都有基础数据
    return app.test_client()


@pytest.fixture
def auth_headers():
    def _headers(token):
        return {'Authorization': f'Bearer {token}'}
    return _headers
