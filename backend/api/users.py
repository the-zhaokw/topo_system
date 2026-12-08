from flask import Blueprint, request, jsonify, make_response
from werkzeug.security import generate_password_hash
from flask_jwt_extended import jwt_required, get_jwt_identity
import re
import logging
from datetime import datetime
from utils.time_utils import to_utc_iso, naive_now, now_china
from utils.api_response import clamp_pagination, error_response
from logging_config import get_log_manager
from logging_decorators import log_api_call, log_business_operation

logger = logging.getLogger(__name__)

users_bp = Blueprint('users', __name__, url_prefix='/users')

# CORS 由 enhanced_app.py 的全局 after_request 按来源白名单统一处理，
# 禁止在此回显任意 Origin 或返回 Access-Control-Allow-Credentials，避免跨域凭证绕过。

# 延迟导入数据库和装饰器，模型延迟导入以避免循环导入
def get_db():
    """延迟获取数据库实例，避免循环导入"""
    from enhanced_app import get_db_instance
    return get_db_instance()

def get_models():
    """延迟获取数据库模型"""
    from enhanced_app import User, UserRole, Department, Position
    return User, UserRole, Department, Position

def get_create_audit_log():
    from enhanced_app import create_audit_log
    return create_audit_log

def get_db_and_models():
    """获取数据库实例和模型，避免循环导入"""
    from enhanced_app import db, User, UserRole, create_audit_log
    return db, User, UserRole, create_audit_log

def get_db_and_models_with_notification():
    """获取数据库实例和模型，包含Notification模型"""
    from enhanced_app import db, User, UserRole, create_audit_log, Notification
    return db, User, UserRole, create_audit_log, Notification


def _is_privileged(user):
    """是否为管理员：仅超管或管理员职位，部门经理不再自动等同于系统管理员。"""
    if not user:
        return False
    if user.is_super_admin or user.is_admin:
        return True
    pos = user.get_position_info()
    return bool(pos and pos.is_admin)


def _is_self_or_admin(current_user, target_user_id):
    """仅本人或管理员可操作。"""
    return bool(current_user and (current_user.id == target_user_id or _is_privileged(current_user)))

# =============================================================================
# 模块权限管理（细分权限）相关辅助函数
# =============================================================================
def _check_module_perm(user, perm_code):
    """校验用户是否可执行模块权限管理的某项操作。

    权限管理属于高敏感操作：仅超管或管理员职位放行，
    部门经理（is_manager）不再自动等同系统管理员。
    """
    if not user:
        return False
    if user.is_super_admin or user.is_admin:
        return True
    pos = user.get_position_info()
    if pos and pos.is_admin:
        return True
    return user.check_permission(perm_code)

# 获取用户列表
@users_bp.route('/', methods=['GET'])
@log_api_call
@log_business_operation
@jwt_required()
def get_users():
    
    # 延迟导入数据库模型
    db = get_db()
    User, UserRole, Department, Position = get_models()
    
    # 获取当前用户ID
    current_user_id = get_jwt_identity()
    
    # 获取当前用户
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        log_manager = get_log_manager()
        log_manager.log_error('get_users_user_not_found', f"用户不存在: {current_user_id}")
        return error_response('用户不存在', 404)
    
    # 权限检查：所有已登录用户都可以查看用户列表（用于选择指派人等场景）
    # 但普通用户只能看到基本用户信息（不包含敏感字段）
    position_info = current_user.get_position_info()
    is_admin = current_user.is_super_admin or (position_info and position_info.is_admin)

    # 使用增强日志系统记录请求
    try:
        log_manager = get_log_manager()
        log_manager.log_request(
            user_id=current_user_id,
            action='get_users_request',
            details={
                'page': request.args.get('page', 1),
                'per_page': request.args.get('per_page', 20),
                'department': request.args.get('department'),
                'search': request.args.get('search', '').strip()
            }
        )
    except Exception as e:
        logger.error(f"获取用户列表请求日志记录失败: {str(e)}")

    # 获取查询参数
    page, per_page = clamp_pagination(request.args.get('page'), request.args.get('per_page'))
    department = request.args.get('department')
    position = request.args.get('position')
    is_active = request.args.get('is_active')
    search = request.args.get('search', '').strip()

    # 构建查询
    query = db.session.query(User)

    # 应用筛选条件
    if department:
        query = query.filter_by(department=department)

    if position:
        query = query.filter_by(position=position)

    if is_active is not None and is_active != '':
        query = query.filter_by(is_active=is_active.lower() == 'true')

    if search:
        query = query.filter(
            (User.username.contains(search)) |
            (User.email.contains(search)) |
            (User.first_name.contains(search)) |
            (User.last_name.contains(search))
        )
    
    # 分页查询
    pagination = query.order_by(User.id.asc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    
    # 构建响应数据
    users_data = []
    for user in pagination.items:
        # 获取用户的实际在线状态
        online_status = user.get_online_status()
        # 普通用户只能看到基本信息，管理员可以看到完整信息
        if is_admin:
            users_data.append({
                'id': user.id,
                'username': user.username,
                'email': user.email,
                'first_name': user.first_name,
                'last_name': user.last_name,
                'position': user.position,
                'department': user.department,
                'is_active': user.is_active,
                'status': online_status,
                'created_at': to_utc_iso(user.created_at) if user.created_at else None,
                'last_login': to_utc_iso(user.last_login) if user.last_login else None,
                'employee_id': getattr(user, 'employee_id', ''),
                'company_phone': getattr(user, 'company_phone', ''),
                'phone': getattr(user, 'mobile_phone', ''),
                'mobile_phone': getattr(user, 'mobile_phone', ''),
                'birthday': user.birthday.strftime('%Y-%m-%d') if user.birthday else '',
                'gender': getattr(user, 'gender', ''),
                'work_language': getattr(user, 'work_language', '')
            })
        else:
            # 普通用户只能看到基本用户信息（用于选择指派人等场景）
            users_data.append({
                'id': user.id,
                'username': user.username,
                'email': user.email,
                'first_name': user.first_name,
                'last_name': user.last_name,
                'position': user.position,
                'department': user.department,
                'is_active': user.is_active,
                'status': online_status
            })
    
    # 使用增强日志系统记录业务操作
    try:
        log_manager = get_log_manager()
        log_manager.log_business(
            operation='users_listed',
            user_id=current_user_id,
            details={
                'total_users': pagination.total,
                'page': pagination.page,
                'per_page': pagination.per_page,
                'filtered_by_department': department,
                'search_term': search
            }
        )
    except Exception as e:
        logger.error(f"获取用户列表业务日志记录失败: {str(e)}")

    return jsonify({
        'users': users_data,
        'total': pagination.total,
        'page': pagination.page,
        'pages': pagination.pages,
        'per_page': pagination.per_page
    }), 200

# 搜索用户
@users_bp.route('/search', methods=['GET'])
@jwt_required()
def search_users():

    # 延迟导入数据库模型
    db = get_db()
    User, UserRole, Department, Position = get_models()

    # 获取当前用户ID
    current_user_id = get_jwt_identity()

    # 获取当前用户
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    # 权限检查：只有管理员可以搜索用户
    position_info = current_user.get_position_info()
    if not (current_user.is_super_admin or (position_info and position_info.is_admin)):
        return error_response('权限不足', 403)
    
    query = request.args.get('q', '').strip()
    
    if not query or len(query) < 2:
        return jsonify({'users': []}), 200
    
    # 搜索用户
    users = db.session.query(User).filter(
        (User.username.contains(query)) |
        (User.email.contains(query)) |
        (User.first_name.contains(query)) |
        (User.last_name.contains(query))
    ).limit(10).all()
    
    users_data = []
    for user in users:
        users_data.append({
            'id': user.id,
            'username': user.username,
            'email': user.email,
            'first_name': user.first_name,
            'last_name': user.last_name,
            'position': user.position,
            'department': user.department
        })
    
    return jsonify({'users': users_data}), 200

# 获取审批人列表（所有登录用户可访问，用于请假审批人选择）
@users_bp.route('/approvers', methods=['GET'])
@jwt_required()
def get_approvers():
    
    # 延迟导入数据库模型
    db = get_db()
    User, UserRole, Department, Position = get_models()
    
    # 获取当前用户ID
    current_user_id = get_jwt_identity()
    
    # 获取当前用户
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)
    
    # 获取所有活跃用户作为审批人选项
    users = db.session.query(User).filter_by(is_active=True).order_by(User.username).all()
    
    users_data = []
    for user in users:
        users_data.append({
            'id': user.id,
            'username': user.username,
            'email': user.email,
            'first_name': user.first_name,
            'last_name': user.last_name,
            'position': user.position,
            'department': user.department
        })
    
    return jsonify({'users': users_data, 'total': len(users_data)}), 200

# 获取用户详情
@users_bp.route('/<int:user_id>', methods=['GET'])
@jwt_required()
def get_user(user_id):
    
    # 延迟导入数据库模型
    db, User, UserRole, create_audit_log = get_db_and_models()
    
    current_user_id = get_jwt_identity()
    
    # 获取当前用户
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    # 权限检查：只能查看自己的信息或管理员可以查看所有
    position_info = current_user.get_position_info()
    is_admin = current_user.is_super_admin or (position_info and position_info.is_admin)
    if current_user_id != user_id and not is_admin:
        return error_response('权限不足', 403)

    # 获取目标用户
    user = db.session.query(User).get(user_id)
    if not user:
        return error_response('用户不存在', 404)

    # 获取用户的实际在线状态
    online_status = user.get_online_status()

    user_data = {
        'id': user.id,
        'username': user.username,
        'email': user.email,
        'first_name': user.first_name,
        'last_name': user.last_name,
        'position': user.position,
        'department': user.department,
        'is_active': user.is_active,
        'created_at': to_utc_iso(user.created_at) if user.created_at else None,
        'last_login': to_utc_iso(user.last_login) if user.last_login else None,
        'avatar': getattr(user, 'avatar', ''),
        'email_notification_enabled': getattr(user, 'email_notification_enabled', True),
        'email_on_bug_assigned': getattr(user, 'email_on_bug_assigned', True),
        'email_on_bug_closed': getattr(user, 'email_on_bug_closed', True),
        'employee_id': getattr(user, 'employee_id', ''),
        'company_phone': getattr(user, 'company_phone', ''),
        'phone': getattr(user, 'mobile_phone', ''),
        'mobile_phone': getattr(user, 'mobile_phone', ''),
        'birthday': user.birthday.strftime('%Y-%m-%d') if user.birthday else '',
        'gender': getattr(user, 'gender', ''),
        'work_language': getattr(user, 'work_language', ''),
        'status': online_status,  # 使用实际在线状态
        'user_set_status': getattr(user, 'status', 'online')  # 用户设置的状态
    }

    return jsonify(user_data), 200

# 获取用户主页信息（包含活动记录）
@users_bp.route('/<int:user_id>/home', methods=['GET'])
@jwt_required()
def get_user_home(user_id):
    from datetime import timedelta

    db, User, UserRole, create_audit_log = get_db_and_models()
    Activity, Bug, Project, WorkLog, TestCase, TestCaseReview, RequirementReview, RequirementItem, RequirementDocument = get_activity_models()

    current_user_id = get_jwt_identity()

    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    position_info = current_user.get_position_info()
    is_admin = current_user.is_super_admin or (position_info and position_info.is_admin)
    is_self = current_user_id == user_id

    user = db.session.query(User).get(user_id)
    if not user:
        return error_response('用户不存在', 404)

    # 获取用户的实际在线状态
    online_status = user.get_online_status()
    
    user_data = {
        'id': user.id,
        'username': user.username,
        'email': user.email,
        'first_name': user.first_name,
        'last_name': user.last_name,
        'position': user.position,
        'department': user.department,
        'is_active': user.is_active,
        'created_at': to_utc_iso(user.created_at) if user.created_at else None,
        'last_login': to_utc_iso(user.last_login) if user.last_login else None,
        'avatar': getattr(user, 'avatar', ''),
        'employee_id': getattr(user, 'employee_id', ''),
        'company_phone': getattr(user, 'company_phone', ''),
        'phone': getattr(user, 'mobile_phone', ''),
        'mobile_phone': getattr(user, 'mobile_phone', ''),
        'birthday': user.birthday.strftime('%Y-%m-%d') if user.birthday else '',
        'gender': getattr(user, 'gender', ''),
        'work_language': getattr(user, 'work_language', ''),
        'status': online_status,  # 使用实际在线状态
        'user_set_status': getattr(user, 'status', 'online')  # 用户设置的状态
    }

    response_data = {
        'user': user_data,
        'is_admin_view': is_admin or is_self,
        'is_self': is_self
    }
    
    thirty_days_ago = now_china() - timedelta(days=30)
    activities = db.session.query(Activity).filter(
        Activity.performed_by == user_id,
        Activity.created_at >= thirty_days_ago
    ).order_by(Activity.created_at.desc()).limit(50).all()
    
    activity_list = []
    for activity in activities:
        activity_dict = {
            'id': activity.id,
            'action': activity.action,
            'description': activity.description,
            'target_type': activity.target_type,
            'target_id': activity.target_id,
            'created_at': to_utc_iso(activity.created_at) if activity.created_at else None
        }
        
        if activity.target_type == 'bug':
            bug = db.session.query(Bug).get(activity.target_id)
            activity_dict['resource_name'] = bug.title if bug else '未知Bug'
        elif activity.target_type == 'project':
            project = db.session.query(Project).get(activity.target_id)
            activity_dict['resource_name'] = project.name if project else '未知项目'
        elif activity.target_type == 'task':
            activity_dict['resource_name'] = f'任务 #{activity.target_id}'
        elif activity.target_type == 'work_log':
            work_log = db.session.query(WorkLog).get(activity.target_id)
            if work_log:
                activity_dict['resource_name'] = work_log.title
            else:
                match = re.search(r'工作日志[：:](.+)', activity.description)
                activity_dict['resource_name'] = match.group(1) if match else f'工作日志 #{activity.target_id}'
        elif activity.target_type == 'user':
            target_user = db.session.query(User).get(activity.target_id)
            activity_dict['resource_name'] = target_user.username if target_user else '未知用户'
        elif activity.target_type == 'test_case':
            # 测试用例：补充 project_id、suite_id 以便前端跳转
            test_case = db.session.query(TestCase).get(activity.target_id)
            if test_case:
                activity_dict['resource_name'] = test_case.title
                activity_dict['project_id'] = test_case.suite.project_id if test_case.suite else None
                activity_dict['suite_id'] = test_case.suite_id
                activity_dict['case_id'] = test_case.id
                activity_dict['identifier'] = test_case.identifier
            else:
                activity_dict['resource_name'] = f'测试用例 #{activity.target_id}'
        elif activity.target_type == 'test_case_review':
            # 用例评审：解析出对应用例的 project_id、suite_id、case_id
            review = db.session.query(TestCaseReview).get(activity.target_id)
            if review:
                activity_dict['resource_name'] = activity.description
                activity_dict['project_id'] = review.project_id
                activity_dict['suite_id'] = review.suite_id
                activity_dict['case_id'] = review.case_id
            else:
                activity_dict['resource_name'] = activity.description
        elif activity.target_type == 'requirement_review':
            # 需求评审：解析出对应条目的 project_id、doc_id、item_id
            review = db.session.query(RequirementReview).get(activity.target_id)
            if review:
                activity_dict['resource_name'] = activity.description
                activity_dict['project_id'] = review.project_id
                activity_dict['doc_id'] = review.doc_id
                activity_dict['item_id'] = review.item_id
            else:
                activity_dict['resource_name'] = activity.description
        elif activity.target_type == 'requirement_item':
            # 需求条目：解析出 doc_id、project_id 以便跳转
            item = db.session.query(RequirementItem).get(activity.target_id)
            if item:
                activity_dict['resource_name'] = item.title
                activity_dict['doc_id'] = item.doc_id
                activity_dict['item_id'] = item.id
                activity_dict['project_id'] = item.document.project_id if item.document else None
            else:
                activity_dict['resource_name'] = f'需求条目 #{activity.target_id}'
        else:
            if activity.description:
                activity_dict['resource_name'] = activity.description
            else:
                activity_dict['resource_name'] = f'{activity.target_type} #{activity.target_id}'
        
        activity_list.append(activity_dict)
    
    response_data['activities'] = activity_list
    response_data['activity_count'] = db.session.query(Activity).filter_by(performed_by=user_id).count()
    
    if is_admin or is_self:
        response_data['statistics'] = {
            'total_bugs': db.session.query(Bug).filter_by(assigned_to=user_id).count() if hasattr(Bug, 'assigned_to') else 0,
            'total_projects': db.session.query(Project).filter(
                (Project.owner_id == user_id) | (Project.manager_id == user_id)
            ).count() if hasattr(Project, 'owner_id') else 0
        }
    else:
        response_data['statistics'] = {}
    
    return jsonify(response_data), 200

def get_activity_models():
    """获取活动相关模型"""
    from enhanced_app import Activity, Bug, Project, WorkLog, TestCase, TestCaseReview, RequirementReview, RequirementItem, RequirementDocument
    return Activity, Bug, Project, WorkLog, TestCase, TestCaseReview, RequirementReview, RequirementItem, RequirementDocument

# 更新用户状态
@users_bp.route('/<int:user_id>/status', methods=['PUT'])
@jwt_required()
def update_user_status(user_id):
    """更新用户在线状态"""
    db, User, UserRole, create_audit_log = get_db_and_models()
    
    current_user_id = get_jwt_identity()
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)
    
    # 只能更新自己的状态
    if current_user_id != user_id:
        return jsonify({'error': '只能更新自己的状态'}), 403
    
    data = request.get_json()
    new_status = data.get('status')
    
    if not new_status:
        return jsonify({'error': '状态不能为空'}), 400
    
    # 验证状态值
    valid_statuses = ['online', 'busy', 'away', 'offline']
    if new_status not in valid_statuses:
        return jsonify({'error': f'无效的状态值，必须是以下之一: {", ".join(valid_statuses)}'}), 400
    
    user = db.session.query(User).get(user_id)
    if not user:
        return error_response('用户不存在', 404)
    
    try:
        user.status = new_status
        db.session.commit()
        
        return jsonify({
            'message': '状态更新成功',
            'status': new_status
        }), 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"更新用户状态失败: {str(e)}")
        return jsonify({'error': '更新状态失败'}), 500

# 更新用户活动（心跳）
@users_bp.route('/<int:user_id>/activity', methods=['POST'])
@jwt_required()
def update_user_activity(user_id):
    """更新用户最后活动时间（心跳）"""
    db, User, UserRole, create_audit_log = get_db_and_models()
    
    current_user_id = get_jwt_identity()
    
    # 只能更新自己的活动
    if current_user_id != user_id:
        return jsonify({'error': '只能更新自己的活动'}), 403
    
    try:
        user = db.session.query(User).get(user_id)
        if not user:
            return error_response('用户不存在', 404)

        user.update_activity()
        db.session.commit()

        return jsonify({
            'message': '活动更新成功',
            'status': user.get_online_status()
        }), 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"更新用户活动失败: {str(e)}")
        return jsonify({'error': '更新活动失败'}), 500

# 创建用户（管理员专用）
@users_bp.route('/', methods=['POST'])
@log_api_call
@log_business_operation
@jwt_required()
def create_user():
    # 延迟导入数据库模型
    db, User, UserRole, create_audit_log = get_db_and_models()
    from enhanced_app import Position
    
    data = request.get_json()
    
    # 获取当前用户ID
    current_user_id = get_jwt_identity()

    # 获取当前用户
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    # 权限检查：只有管理员可以创建用户
    position_info = current_user.get_position_info()
    if not (current_user.is_super_admin or (position_info and position_info.is_admin)):
        return error_response('权限不足', 403)

    # 使用增强日志系统记录请求
    try:
        log_manager = get_log_manager()
        log_manager.log_request(
            user_id=current_user_id,
            action='create_user_request',
            details={
                'username': data.get('username'),
                'email': data.get('email'),
                'department': data.get('department')
            }
        )
    except Exception as e:
        logger.error(f"创建用户请求日志记录失败: {str(e)}")
    
    # 验证必填字段
    required_fields = ['username', 'email', 'password']
    for field in required_fields:
        if not data.get(field):
            log_manager = get_log_manager()
            log_manager.log_error('create_user_validation_error', f"缺少必填字段: {field}")
            return jsonify({'error': f'缺少必填字段: {field}'}), 400
    
    # 验证用户名格式
    if not re.match(r'^[a-zA-Z0-9_]{3,20}$', data['username']):
        log_manager = get_log_manager()
        log_manager.log_error('create_user_validation_error', f"用户名格式不正确: {data['username']}")
        return jsonify({'error': '用户名只能包含字母、数字和下划线，长度3-20位'}), 400
    
    # 验证邮箱格式
    if not re.match(r'^[^\s@]+@[^\s@]+\.[^\s@]+$', data['email']):
        log_manager = get_log_manager()
        log_manager.log_error('create_user_validation_error', f"邮箱格式不正确: {data['email']}")
        return jsonify({'error': '邮箱格式不正确'}), 400
    
    # 职位处理 - 如果职位不存在则自动创建（修复：禁止按名称子串匹配自动提权）
    position = data.get('position', '')
    if position:
        position_obj = db.session.query(Position).filter_by(name=position).first()
        # 仅超管可分配管理员/经理职位，防止管理员被越权创建
        if position_obj and (position_obj.is_admin or position_obj.is_manager) and not current_user.is_super_admin:
            return jsonify({'error': '权限不足，仅超级管理员可分配管理员或经理职位'}), 403
        if not position_obj:
            # 自动创建的职位一律为普通职位；管理员/经理职位必须通过权限管理接口显式创建
            try:
                new_pos = Position(name=position, is_admin=False, is_manager=False, permissions='[]')
                db.session.add(new_pos)
                db.session.commit()
                log_manager = get_log_manager()
                log_manager.log_business(
                    operation='position_auto_created',
                    user_id=current_user_id,
                    details={'position': position, 'is_admin': False, 'is_manager': False}
                )
            except Exception as e:
                db.session.rollback()
                log_manager = get_log_manager()
                log_manager.log_error('create_position_error', f"自动创建职位失败: {str(e)}")
    
    # 检查用户名是否已存在
    if db.session.query(User).filter_by(username=data['username']).first():
        log_manager = get_log_manager()
        log_manager.log_error('create_user_validation_error', f"用户名已存在: {data['username']}")
        return jsonify({'error': '用户名已存在'}), 400
    
    # 检查邮箱是否已存在
    if db.session.query(User).filter_by(email=data['email']).first():
        log_manager = get_log_manager()
        log_manager.log_error('create_user_validation_error', f"邮箱已存在: {data['email']}")
        return jsonify({'error': '邮箱已存在'}), 400
    
    # 创建用户
    # 生成随机salt值
    import secrets
    salt = secrets.token_hex(16)
    
    user = User(
        username=data['username'],
        email=data['email'],
        password_hash=generate_password_hash(data['password']),
        salt=salt,  # 添加salt值
        first_name=data.get('first_name', ''),
        last_name=data.get('last_name', ''),
        position=data.get('position', ''),
        department=data.get('department', ''),
        is_active=data.get('is_active', True)
    )
    
    try:
        db.session.add(user)
        db.session.commit()
        
        # 使用增强日志系统记录业务操作
        log_manager.log_business(
            operation='user_created',
            user_id=current_user_id,
            details={
                'username': user.username,
                'email': user.email,
                'department': user.department,
                'position': user.position
            }
        )
        
        # 创建log
        create_audit_log(
            user_id=current_user_id,
            action='create_user',
            resource_type='user',
            resource_id=user.id,
            details={'username': user.username, 'position': user.position}
        )
        
        return jsonify({
            'message': '用户创建成功',
            'user': {
                'id': user.id,
                'username': user.username,
                'email': user.email,
                'first_name': user.first_name,
                'last_name': user.last_name,
                'position': user.position,
                'department': user.department,
                'is_active': user.is_active
            }
        }), 201
    except Exception as e:
        db.session.rollback()
        log_manager = get_log_manager()
        log_manager.log_error('create_user_database_error', f"创建用户失败: {str(e)}")
        return jsonify({'error': '创建用户失败'}), 500

# 更新用户信息
@users_bp.route('/<int:user_id>', methods=['PUT'])
@log_api_call
@log_business_operation
@jwt_required()
def update_user(user_id):
    # 延迟导入数据库模型
    db, User, UserRole, create_audit_log = get_db_and_models()
    
    data = request.get_json()
    
    # 获取当前用户ID
    current_user_id = get_jwt_identity()
    
    # 记录请求日志
    try:
        log_manager = get_log_manager()
        log_manager.log_request(
            user_id=current_user_id,
            action='update_user',
            resource_type='user',
            resource_id=user_id,
            details={
                'updated_fields': list(data.keys()),
                'email': data.get('email'),
                'position': data.get('position'),
                'is_active': data.get('is_active')
            }
        )
    except Exception as e:
        logger.error(f"更新用户请求日志记录失败: {str(e)}")
    
    user = db.session.query(User).get(user_id)
    if not user:
        try:
            log_manager = get_log_manager()
            log_manager.log_error('update_user_not_found', f"用户不存在: {user_id}")
        except Exception as e:
            logger.error(f"记录用户不存在日志失败: {str(e)}")
        return error_response('用户不存在', 404)

    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return jsonify({'error': '当前用户不存在'}), 404

    # 修复越权：仅本人或管理员可修改用户信息
    is_admin = _is_privileged(current_user)
    if not _is_self_or_admin(current_user, user_id):
        try:
            log_manager = get_log_manager()
            log_manager.audit(user_id=current_user_id, action='update_user_denied',
                              resource_type='user', resource_id=user_id,
                              details={'reason': '仅本人或管理员可修改用户信息'})
        except Exception:
            pass
        return jsonify({'error': '权限不足，仅本人或管理员可修改用户信息'}), 403

    # 敏感字段（职位/角色/激活状态/权限）只能由管理员修改，防止自我提权
    if not is_admin:
        admin_only_fields = {'position', 'role', 'is_active', 'is_admin', 'is_super_admin',
                             'custom_permissions', 'accessible_modules'}
        if any(k in data for k in admin_only_fields):
            return jsonify({'error': '无权修改职位/角色/激活状态或权限字段'}), 403

    # 防止修改管理员账号
    user_position = user.get_position_info()
    if user_position and user_position.is_admin and current_user.id != user.id and not current_user.is_super_admin:
        try:
            log_manager = get_log_manager()
            log_manager.audit(
                user_id=current_user_id,
                action='update_user_admin_denied',
                resource_type='user',
                resource_id=user_id,
                details={'reason': '无法修改其他管理员账号'}
            )
        except Exception as e:
            logger.error(f"记录管理员权限拒绝日志失败: {str(e)}")
        return jsonify({'error': '无法修改其他管理员账号'}), 403
    
    # 职位更新处理 - 仅超管可赋予管理员/经理职位，防止提权
    if 'position' in data and data['position']:
        from enhanced_app import Position as _Position
        target_pos = db.session.query(_Position).filter_by(name=data['position']).first()
        if target_pos and (target_pos.is_admin or target_pos.is_manager) and not current_user.is_super_admin:
            return jsonify({'error': '权限不足，仅超级管理员可分配管理员或经理职位'}), 403
        user.position = data['position']
    
    # 更新用户信息
    update_fields = [
        'first_name', 'last_name', 'position', 'department',
        'is_active', 'email_notification_enabled',
        'email_on_bug_assigned', 'email_on_bug_closed',
        'company_phone', 'birthday', 'gender', 'work_language',
        'employee_id', 'mobile_phone'
    ]
    
    for field in update_fields:
        if field in data:
            if field == 'birthday':
                if data[field] is None or data[field] == '':
                    user.birthday = None
                else:
                    try:
                        if isinstance(data[field], str):
                            user.birthday = datetime.strptime(data[field], '%Y-%m-%d')
                        else:
                            user.birthday = data[field]
                    except ValueError:
                        try:
                            log_manager = get_log_manager()
                            log_manager.log_error('update_user_validation_error', f"生日格式不正确: {data[field]}")
                        except Exception as e:
                            logger.error(f"记录生日格式错误日志失败: {str(e)}")
                        return jsonify({'error': '生日格式不正确，请使用 YYYY-MM-DD 格式'}), 400
            else:
                setattr(user, field, data[field])
    
    # 处理 phone 字段映射到 mobile_phone
    if 'phone' in data and data['phone'] is not None:
        user.mobile_phone = data['phone']

    # 用户名更新处理
    if 'username' in data and data['username']:
        new_username = data['username']
        if new_username != user.username:
            if not re.match(r'^[a-zA-Z0-9_]{3,20}$', new_username):
                try:
                    log_manager = get_log_manager()
                    log_manager.log_error('update_user_validation_error', f"用户名格式不正确: {new_username}")
                except Exception as e:
                    logger.error(f"记录用户名格式错误日志失败: {str(e)}")
                return jsonify({'error': '用户名只能包含字母、数字和下划线，长度3-20位'}), 400

            existing_user = db.session.query(User).filter_by(username=new_username).first()
            if existing_user and existing_user.id != user_id:
                try:
                    log_manager = get_log_manager()
                    log_manager.log_error('update_user_validation_error', f"用户名已被其他用户使用: {new_username}")
                except Exception as e:
                    logger.error(f"记录用户名重复错误日志失败: {str(e)}")
                return jsonify({'error': '用户名已被其他用户使用'}), 400

            user.username = new_username

    # 特殊字段处理
    if 'email' in data and data['email']:
        # 验证邮箱格式
        if not re.match(r'^[^\s@]+@[^\s@]+\.[^\s@]+$', data['email']):
            try:
                log_manager = get_log_manager()
                log_manager.log_error('update_user_validation_error', f"邮箱格式不正确: {data['email']}")
            except Exception as e:
                logger.error(f"记录邮箱格式错误日志失败: {str(e)}")
            return jsonify({'error': '邮箱格式不正确'}), 400
        
        # 检查邮箱是否已被其他用户使用
        existing_user = db.session.query(User).filter_by(email=data['email']).first()
        if existing_user and existing_user.id != user_id:
            try:
                log_manager = get_log_manager()
                log_manager.log_error('update_user_validation_error', f"邮箱已被其他用户使用: {data['email']}")
            except Exception as e:
                logger.error(f"记录邮箱重复错误日志失败: {str(e)}")
            return jsonify({'error': '邮箱已被其他用户使用'}), 400
        
        user.email = data['email']
    
    if 'password' in data and data['password']:
        if len(data['password']) < 6:
            try:
                log_manager = get_log_manager()
                log_manager.log_error('update_user_validation_error', f"密码长度不足: {len(data['password'])}位")
            except Exception as e:
                logger.error(f"记录密码长度错误日志失败: {str(e)}")
            return jsonify({'error': '密码长度至少为6个字符'}), 400
        user.password_hash = generate_password_hash(data['password'])
    
    try:
        db.session.commit()
        
        # 使用增强日志系统记录业务操作
        log_manager = get_log_manager()
        log_manager.log_business(
            operation='user_updated',
            user_id=current_user_id,
            details={
                'username': user.username,
                'updated_fields': list(data.keys()),
                'email': user.email,
                'position': user.position,
                'is_active': user.is_active
            }
        )
        
        # 创建log
        create_audit_log(
            user_id=current_user_id,
            action='update_user',
            resource_type='user',
            resource_id=user_id,
            details={'username': user.username, 'updated_fields': list(data.keys())}
        )
        
        return jsonify({
            'message': '用户信息更新成功',
            'user': {
                'id': user.id,
                'username': user.username,
                'email': user.email,
                'position': user.position,
                'department': user.department,
                'is_active': user.is_active,
                'email_notification_enabled': getattr(user, 'email_notification_enabled', True),
                'email_on_bug_assigned': getattr(user, 'email_on_bug_assigned', True),
                'email_on_bug_closed': getattr(user, 'email_on_bug_closed', True)
            }
        }), 200
    except Exception as e:
        db.session.rollback()
        try:
            log_manager = get_log_manager()
            log_manager.log_error('update_user_database_error', f"更新用户信息失败: {str(e)}")
        except Exception as log_e:
            logger.error(f"记录数据库错误日志失败: {str(log_e)}")
        return jsonify({'error': '更新用户信息失败'}), 500

# 删除用户
@users_bp.route('/<int:user_id>', methods=['DELETE'])
@log_api_call
@log_business_operation
@jwt_required()
def delete_user(user_id):
    # 延迟导入数据库模型
    db, User, UserRole, create_audit_log, Notification = get_db_and_models_with_notification()
    
    # 记录请求日志
    try:
        current_user_id = get_jwt_identity()
        log_manager = get_log_manager()
        log_manager.log_request(
            user_id=current_user_id,
            action='delete_user',
            resource_type='user',
            resource_id=user_id,
            details={'action': 'user_deletion'}
        )
    except Exception as e:
        logger.error(f"删除用户请求日志记录失败: {str(e)}")
    
    user = db.session.query(User).get(user_id)
    if not user:
        try:
            log_manager = get_log_manager()
            log_manager.log_error('delete_user_not_found', f"用户不存在: {user_id}")
        except Exception as e:
            logger.error(f"记录用户不存在日志失败: {str(e)}")
        return error_response('用户不存在', 404)

    # 修复越权：删除用户属于高敏感操作，仅管理员可执行；禁止删除自己
    current_user = db.session.query(User).get(current_user_id)
    if not current_user or not _is_privileged(current_user):
        return jsonify({'error': '权限不足，仅管理员可删除用户'}), 403
    if current_user.id == user_id:
        return jsonify({'error': '不能删除自己的账号'}), 403

    # 防止删除管理员账号
    user_position = user.get_position_info()
    if user_position and user_position.is_admin:
        if not current_user.is_super_admin:
            try:
                log_manager = get_log_manager()
                log_manager.log_audit(
                    user_id=current_user_id,
                    action='delete_user_admin_denied',
                    resource_type='user',
                    resource_id=user_id,
                    details={'reason': '权限不足，无法删除管理员账号'}
                )
            except Exception as e:
                logger.error(f"记录删除管理员权限拒绝日志失败: {str(e)}")
            return jsonify({'error': '权限不足，无法删除管理员账号'}), 403
        elif current_user.id == user_id:
            try:
                log_manager = get_log_manager()
                log_manager.log_audit(
                    user_id=current_user_id,
                    action='delete_user_self_admin_denied',
                    resource_type='user',
                    resource_id=user_id,
                    details={'reason': '无法删除自己的管理员账号'}
                )
            except Exception as e:
                logger.error(f"记录删除自己管理员账号拒绝日志失败: {str(e)}")
            return jsonify({'error': '无法删除自己的管理员账号'}), 403
    
    try:
        from sqlalchemy import text

        uid = user_id
        admin_uid = current_user_id

        # --- 1. 删除用户个人数据（这些表的数据属于用户个人，应删除）---
        personal_delete = [
            ("personal_tasks", "user_id"),
            ("focus_sessions", "user_id"),
            ("habit_records", "user_id"),
            ("plan_templates", "user_id"),
            ("review_records", "user_id"),
            ("personal_settings", "user_id"),
            ("project_members", "user_id"),
            ("user_shifts", "user_id"),
            ("attendance_records", "user_id"),
            ("leave_applications", "user_id"),
            ("overtime_applications", "user_id"),
            ("attendance_exceptions", "user_id"),
            ("notifications", "user_id"),
            ("work_logs", "user_id"),
            ("knowledge_favorites", "user_id"),
            ("knowledge_read_records", "user_id"),
            ("knowledge_comments", "user_id"),
            ("bug_comments", "user_id"),
            ("rd_kanban_comments", "user_id"),
            ("rd_kanban_attachments", "uploaded_by"),
        ]
        for table, col in personal_delete:
            try:
                db.session.execute(text(f"DELETE FROM {table} WHERE {col} = :uid"), {"uid": uid})
            except Exception as e:
                logger.warning(f"清理 {table}.{col} 失败(已忽略): {str(e)}")

        # --- 2. 对可空外键 SET NULL（保留业务数据，仅解除关联）---
        set_null = [
            ("projects", "owner_id"), ("projects", "manager_id"), ("projects", "created_by"),
            ("bugs", "assigned_to"), ("bugs", "resolved_by"), ("bugs", "verifier_id"), ("bugs", "verified_by"),
            ("leave_applications", "approver_id"),
            ("overtime_applications", "approver_id"),
            ("attendance_exceptions", "approver_id"),
            ("attachments", "uploaded_by"), ("attachments", "created_by"),
            ("project_logs", "created_by"),
            ("risks", "identified_by"), ("risks", "assigned_to"), ("risks", "created_by"),
            ("materials", "created_by"),
            ("warehouses", "created_by"),
            ("inventory_transactions", "created_by"),
            ("inventory_checks", "checked_by"), ("inventory_checks", "approved_by"),
            ("contracts", "project_manager_id"), ("contracts", "tech_lead_id"),
            ("contracts", "supply_chain_lead_id"), ("contracts", "created_by"),
            ("contract_approvals", "approver_id"),
            ("contract_changes", "requested_by"), ("contract_changes", "approved_by"),
            ("contract_risks", "identified_by"),
            ("contract_attachments", "uploaded_by"),
            ("requirement_documents", "owner_id"), ("requirement_documents", "created_by"),
            ("requirement_items", "owner_id"), ("requirement_items", "created_by"),
            ("requirement_links", "created_by"),
            ("requirement_versions", "created_by"),
            ("test_suites", "owner_id"), ("test_suites", "created_by"),
            ("test_cases", "designer_id"), ("test_cases", "reviewer_id"),
            ("test_cases", "approved_by"), ("test_cases", "created_by"),
            ("test_executions", "executor_id"),
            ("test_results", "executor_id"),
            ("test_case_requirement_links", "created_by"),
            ("knowledge_categories", "created_by"),
            ("knowledge_articles", "author_id"),
            ("knowledge_versions", "created_by"),
            ("knowledge_shares", "created_by"),
            ("rd_kanban_items", "assignee_id"), ("rd_kanban_items", "created_by"),
        ]
        for table, col in set_null:
            try:
                db.session.execute(
                    text(f"UPDATE {table} SET {col} = NULL WHERE {col} = :uid"),
                    {"uid": uid}
                )
            except Exception as e:
                # SET NULL 失败（可能字段为 NOT NULL），尝试转移给管理员
                try:
                    db.session.execute(
                        text(f"UPDATE {table} SET {col} = :admin_uid WHERE {col} = :uid"),
                        {"uid": uid, "admin_uid": admin_uid}
                    )
                except Exception as e2:
                    logger.warning(f"清理 {table}.{col} 失败(已忽略): {str(e2)}")

        # --- 3. 对非空外键，转移给当前操作的管理员 ---
        transfer = [
            ("bugs", "reported_by"),
            ("comments", "created_by"),
            ("activities", "performed_by"),
            ("audit_logs", "user_id"),
            ("requirement_comments", "created_by"),
        ]
        for table, col in transfer:
            try:
                db.session.execute(
                    text(f"UPDATE {table} SET {col} = :admin_uid WHERE {col} = :uid"),
                    {"uid": uid, "admin_uid": admin_uid}
                )
            except Exception as e:
                logger.warning(f"转移 {table}.{col} 失败(已忽略): {str(e)}")

        # --- 4. 删除用户 ---
        db.session.delete(user)
        db.session.commit()

        # 使用增强日志系统记录业务操作
        log_manager = get_log_manager()
        log_manager.log_business(
            operation='user_deleted',
            user_id=current_user_id,
            details={
                'username': user.username,
                'email': user.email,
                'department': user.department,
                'position': user.position
            }
        )

        # 创建审计日志
        create_audit_log(
            user_id=current_user_id,
            action='delete_user',
            resource_type='user',
            resource_id=user_id,
            details={'username': user.username}
        )

        return jsonify({'message': '用户删除成功'}), 200
    except Exception as e:
        db.session.rollback()
        try:
            log_manager = get_log_manager()
            log_manager.log_error('delete_user_database_error', f"删除用户失败: {str(e)}")
        except Exception as log_e:
            logger.error(f"记录删除用户数据库错误日志失败: {str(log_e)}")
        return jsonify({'error': f'删除用户失败: {str(e)}'}), 500

# 重置用户密码
@users_bp.route('/<int:user_id>/reset-password', methods=['POST'])
@log_api_call
@jwt_required()
def reset_user_password(user_id):
    db, User, UserRole, create_audit_log = get_db_and_models()

    current_user_id = get_jwt_identity()

    # 修复任意用户密码重置漏洞：仅管理员可重置他人密码，且禁止重置自己
    current_user = db.session.query(User).get(current_user_id)
    if not current_user or not _is_privileged(current_user):
        return jsonify({'error': '权限不足，仅管理员可重置密码'}), 403
    if current_user.id == user_id:
        return jsonify({'error': '请通过“修改密码”功能修改自己的密码'}), 400

    user = db.session.query(User).get(user_id)
    if not user:
        return error_response('用户不存在', 404)

    # 目标为管理员时仅超管可重置
    if _is_privileged(user) and not current_user.is_super_admin:
        return jsonify({'error': '权限不足，无法重置管理员密码'}), 403

    try:
        import secrets
        data = request.get_json(silent=True) or {}
        requested_password = data.get('password')
        password_specified = isinstance(requested_password, str) and bool(requested_password)
        # 管理员指定密码时按指定值重置；未指定才生成随机密码
        if password_specified:
            new_password = requested_password
        else:
            new_password = secrets.token_urlsafe(12)
        user.password_hash = generate_password_hash(new_password)
        # 随机密码才强制用户首次登录修改；管理员指定密码时直接放行
        try:
            user.must_change_password = not password_specified
        except Exception:
            pass  # 兼容未迁移的数据库
        db.session.commit()

        log_manager = get_log_manager()
        log_manager.log_business(
            operation='user_password_reset',
            user_id=current_user_id,
            details={
                'reset_user_id': user_id,
                'username': user.username
            }
        )

        create_audit_log(
            user_id=current_user_id,
            action='reset_user_password',
            resource_type='user',
            resource_id=user_id,
            details={'username': user.username}
        )

        # 通过邮件安全下发新密码（邮件未配置时由管理员线下告知）
        email_sent = False
        if getattr(user, 'email', None):
            try:
                from enhanced_app import send_email_notification
                email_sent = bool(send_email_notification(
                    user.email,
                    'TOPO系统 - 密码已重置',
                    f'您的账号 {user.username} 密码已被管理员重置。\n新密码：{new_password}' +
                    ('' if password_specified else '\n请在登录后立即修改密码。')
                ))
            except Exception as mail_err:
                logger.warning(f'重置密码邮件发送失败: {mail_err}')

        # 不再在响应中返回明文密码
        if email_sent:
            return jsonify({'success': True, 'message': '密码已重置，新密码已发送至用户邮箱'}), 200
        return jsonify({'success': True, 'message': '密码已重置，请联系管理员获取新密码'}), 200
    except Exception as e:
        db.session.rollback()
        try:
            log_manager = get_log_manager()
            log_manager.log_error('reset_password_error', f"重置用户密码失败: {str(e)}")
        except Exception:
            pass
        return jsonify({'error': '重置密码失败'}), 500

# 批量删除用户
@users_bp.route('/batch-delete', methods=['POST'])
@jwt_required()
def batch_delete_users():
    # 延迟导入数据库模型
    db, User, UserRole, create_audit_log = get_db_and_models()
    
    data = request.get_json()
    
    if not data or 'user_ids' not in data or not isinstance(data['user_ids'], list):
        return jsonify({'error': '请提供有效的用户ID列表'}), 400
    
    user_ids = data['user_ids']

    # 检查是否包含管理员ID
    current_user_id = get_jwt_identity()
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    position_info = current_user.get_position_info()
    is_admin = current_user.is_super_admin or (position_info and position_info.is_admin)
    if not is_admin:
        return jsonify({'error': '权限不足，无法批量删除用户'}), 403

    admin_users = []
    for user_id in user_ids:
        user = db.session.query(User).get(user_id)
        if user:
            user_pos = user.get_position_info()
            if user_pos and user_pos.is_admin:
                admin_users.append(user.username)

    if admin_users:
        return jsonify({'error': f'无法删除管理员账号: {", ".join(admin_users)}'}), 403
    
    try:
        # 获取要删除的用户
        users = db.session.query(User).filter(User.id.in_(user_ids)).all()
        
        if not users:
            return jsonify({'error': '未找到要删除的用户'}), 404
        
        # 创建log
        current_user_id = get_jwt_identity()
        for user in users:
            create_audit_log(
                user_id=current_user_id,
                action='delete_user',
                resource_type='user',
                resource_id=user.id,
                details={'username': user.username, 'batch_delete': True}
            )
        
        # 批量删除
        db.session.query(User).filter(User.id.in_(user_ids)).delete(synchronize_session=False)
        db.session.commit()
        
        return jsonify({
            'message': f'成功删除 {len(users)} 个用户'
        }), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': '批量删除失败'}), 500


# 导出用户数据
@users_bp.route('/export/<format_type>', methods=['GET'])
@jwt_required()
def export_users(format_type):
    from flask import send_file, make_response, request
    from io import BytesIO
    import csv
    import datetime
    
    db = get_db()
    User, UserRole, Department, Position = get_models()

    current_user_id = get_jwt_identity()
    current_user = db.session.get(User, int(current_user_id))
    if not current_user:
        return error_response('用户不存在', 404)

    position_info = current_user.get_position_info()
    if not (current_user.is_super_admin or (position_info and position_info.is_admin)):
        return error_response('权限不足', 403)

    users = User.query.all()

    if format_type == 'csv':
        from io import StringIO
        output = StringIO()
        output.write('\ufeff')
        writer = csv.writer(output)
        writer.writerow(['ID', '用户名', '邮箱', '姓', '名', '部门', '职位', '工号', '公司电话', '手机号码', '移动电话', '生日', '性别', '工作语言', '状态', '创建时间'])
        for user in users:
            writer.writerow([
                user.id,
                user.username,
                user.email,
                user.last_name or '',
                user.first_name or '',
                user.department or '',
                user.position or '',
                getattr(user, 'employee_id', ''),
                getattr(user, 'company_phone', ''),
                getattr(user, 'mobile_phone', ''),
                getattr(user, 'mobile_phone', ''),
                user.birthday.strftime('%Y/%m/%d') if user.birthday else '',
                getattr(user, 'gender', ''),
                getattr(user, 'work_language', ''),
                '激活' if user.is_active else '禁用',
                user.created_at.strftime('%Y-%m-%d %H:%M:%S') if user.created_at else ''
            ])
        output.seek(0)
        # 将StringIO转换为BytesIO并编码为utf-8
        output_bytes = BytesIO(output.getvalue().encode('utf-8'))
        output_bytes.seek(0)
        response = make_response(send_file(
            output_bytes,
            mimetype='text/csv;charset=utf-8',
            as_attachment=True,
            download_name=f'users_export_{datetime.naive_now().strftime("%Y%m%d_%H%M%S")}.csv'
        ))
        filename = f'users_export_{datetime.naive_now().strftime("%Y%m%d_%H%M%S")}.csv'
        response.headers['Content-Disposition'] = f'attachment; filename="{filename}"'
        # CORS 由全局 after_request 白名单统一处理；仅暴露下载头供前端读取文件名
        response.headers['Access-Control-Expose-Headers'] = 'Content-Disposition'
        return response
    elif format_type == 'xlsx':
        try:
            import openpyxl
            from openpyxl.styles import Font, Alignment, PatternFill
            
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = '用户数据'

            headers = ['ID', '用户名', '邮箱', '姓', '名', '部门', '职位', '工号', '公司电话', '手机号码', '移动电话', '生日', '性别', '工作语言', '状态', '创建时间']
            header_fill = PatternFill(start_color='4472C4', end_color='4472C4', fill_type='solid')
            header_font = Font(bold=True, color='FFFFFF')

            for col, header in enumerate(headers, 1):
                cell = ws.cell(row=1, column=col, value=header)
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = Alignment(horizontal='center', vertical='center')

            for row, user in enumerate(users, 2):
                ws.cell(row=row, column=1, value=user.id)
                ws.cell(row=row, column=2, value=user.username)
                ws.cell(row=row, column=3, value=user.email)
                ws.cell(row=row, column=4, value=user.last_name or '')
                ws.cell(row=row, column=5, value=user.first_name or '')
                ws.cell(row=row, column=6, value=user.department or '')
                ws.cell(row=row, column=7, value=user.position or '')
                ws.cell(row=row, column=8, value=getattr(user, 'employee_id', ''))
                ws.cell(row=row, column=9, value=getattr(user, 'company_phone', ''))
                ws.cell(row=row, column=10, value=getattr(user, 'mobile_phone', ''))
                ws.cell(row=row, column=11, value=getattr(user, 'mobile_phone', ''))
                ws.cell(row=row, column=12, value=user.birthday.strftime('%Y/%m/%d') if user.birthday else '')
                ws.cell(row=row, column=13, value=getattr(user, 'gender', ''))
                ws.cell(row=row, column=14, value=getattr(user, 'work_language', ''))
                ws.cell(row=row, column=15, value='激活' if user.is_active else '禁用')
                ws.cell(row=row, column=16, value=user.created_at.strftime('%Y-%m-%d %H:%M:%S') if user.created_at else '')
            
            for column in ws.columns:
                max_length = 0
                column_letter = column[0].column_letter
                for cell in column:
                    try:
                        if len(str(cell.value)) > max_length:
                            max_length = len(str(cell.value))
                    except:
                        pass
                adjusted_width = min(max_length + 2, 50)
                ws.column_dimensions[column_letter].width = adjusted_width
            
            output = BytesIO()
            wb.save(output)
            output.seek(0)
            output_bytes = output.getvalue()
            output.close()
            output = BytesIO(output_bytes)
            filename = f'users_export_{datetime.naive_now().strftime("%Y%m%d_%H%M%S")}.xlsx'
            response = make_response(send_file(
                output,
                mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                as_attachment=True,
                download_name=filename
            ))
            response.headers['Content-Disposition'] = f'attachment; filename="{filename}"'
            # CORS 由全局 after_request 白名单统一处理
            response.headers['Access-Control-Expose-Headers'] = 'Content-Disposition'
            return response
        except ImportError:
            return jsonify({'error': 'Excel导出需要安装openpyxl库'}), 500
        except Exception as e:
            logger.error(f"导出xlsx错误: {str(e)}")
            return jsonify({'error': f'导出失败: {str(e)}'}), 500
    else:
        return jsonify({'error': '不支持的导出格式'}), 400

# 导入用户数据
@users_bp.route('/import', methods=['POST'])
@jwt_required()
def import_users():
    import csv
    from io import StringIO, BytesIO
    import datetime
    
    db = get_db()
    User, UserRole, Department, Position = get_models()
    create_audit_log = get_create_audit_log()

    current_user_id = get_jwt_identity()
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    position_info = current_user.get_position_info()
    if not (current_user.is_super_admin or (position_info and position_info.is_admin)):
        return error_response('权限不足', 403)

    if 'file' not in request.files:
        return jsonify({'error': '请上传文件'}), 400

    file = request.files['file']
    if file.filename == '':
        return jsonify({'error': '文件名为空'}), 400

    try:
        filename = file.filename.lower()
        if filename.endswith('.csv'):
            content = file.read().decode('utf-8')
            if content.startswith('\ufeff'):
                content = content[1:]
            input_file = StringIO(content)
            reader = csv.DictReader(input_file)

            required_columns = ['用户名', '邮箱']
            if not all(col in reader.fieldnames for col in required_columns):
                return jsonify({'error': f'CSV 文件缺少必要的列：{", ".join(required_columns)}'}), 400

            rows = list(reader)
        elif filename.endswith('.xlsx'):
            import openpyxl
            input_file = BytesIO(file.read())
            wb = openpyxl.load_workbook(input_file)
            ws = wb.active

            headers = [cell.value for cell in ws[1]]
            required_columns = ['用户名', '邮箱']
            if not all(col in headers for col in required_columns):
                return jsonify({'error': f'Excel 文件缺少必要的列：{", ".join(required_columns)}'}), 400
            
            # 读取数据行
            rows = []
            for row_idx, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
                if any(cell is not None for cell in row):  # 跳过空行
                    row_dict = {}
                    for col_idx, header in enumerate(headers):
                        if col_idx < len(row):
                            row_dict[header] = row[col_idx] if row[col_idx] is not None else ''
                        else:
                            row_dict[header] = ''
                    rows.append(row_dict)
        else:
            return jsonify({'error': '不支持的文件格式，请上传 CSV 或 Excel 文件'}), 400
        
        # 处理导入数据
        success_count = 0
        error_count = 0
        errors = []
        
        for row_idx, row in enumerate(rows, start=2):
            try:
                username = str(row.get('用户名', '')).strip()
                email = str(row.get('邮箱', '')).strip()

                if not username:
                    errors.append(f'第{row_idx}行：用户名为空')
                    error_count += 1
                    continue

                if not email:
                    errors.append(f'第{row_idx}行：邮箱为空')
                    error_count += 1
                    continue

                if not re.match(r'^[^\s@]+@[^\s@]+\.[^\s@]+$', email):
                    errors.append(f'第{row_idx}行：邮箱格式不正确：{email}')
                    error_count += 1
                    continue

                existing_user = db.session.query(User).filter_by(username=username).first()

                if existing_user:
                    if row.get('邮箱'):
                        existing_user.email = email
                    if row.get('姓'):
                        existing_user.last_name = str(row.get('姓', '')).strip()
                    if row.get('名'):
                        existing_user.first_name = str(row.get('名', '')).strip()
                    if row.get('部门'):
                        existing_user.department = str(row.get('部门', '')).strip()
                    if row.get('职位'):
                        existing_user.position = str(row.get('职位', '')).strip()
                    if '工号' in row:
                        setattr(existing_user, 'employee_id', str(row.get('工号', '')).strip())
                    if '公司电话' in row:
                        setattr(existing_user, 'company_phone', str(row.get('公司电话', '')).strip())
                    if '手机号码' in row:
                        setattr(existing_user, 'mobile_phone', str(row.get('手机号码', '')).strip())
                    if '移动电话' in row:
                        setattr(existing_user, 'mobile_phone', str(row.get('移动电话', '')).strip())
                    if '生日' in row and row.get('生日'):
                        try:
                            existing_user.birthday = datetime.datetime.strptime(str(row.get('生日')), '%Y/%m/%d')
                        except ValueError:
                            try:
                                existing_user.birthday = datetime.datetime.strptime(str(row.get('生日')), '%Y-%m-%d')
                            except ValueError:
                                errors.append(f'第{row_idx}行：生日格式不正确：{row.get("生日")}')
                    if '性别' in row:
                        setattr(existing_user, 'gender', str(row.get('性别', '')).strip())
                    if '工作语言' in row:
                        setattr(existing_user, 'work_language', str(row.get('工作语言', '')).strip())
                    if row.get('状态') == '激活':
                        existing_user.is_active = True
                    elif row.get('状态') == '禁用':
                        existing_user.is_active = False

                    db.session.add(existing_user)
                    success_count += 1
                else:
                    import secrets
                    from werkzeug.security import generate_password_hash

                    default_password = 'User@' + secrets.token_hex(4)

                    new_user = User(
                        username=username,
                        email=email,
                        password_hash=generate_password_hash(default_password),
                        salt=secrets.token_hex(16),
                        first_name=str(row.get('名', '')).strip(),
                        last_name=str(row.get('姓', '')).strip(),
                        department=str(row.get('部门', '')).strip() if row.get('部门') else '',
                        position=str(row.get('职位', '')).strip() if row.get('职位') else '',
                        is_active=(row.get('状态') != '禁用')
                    )
                    
                    # 设置其他字段
                    if '工号' in row:
                        setattr(new_user, 'employee_id', str(row.get('工号', '')).strip())
                    if '公司电话' in row:
                        setattr(new_user, 'company_phone', str(row.get('公司电话', '')).strip())
                    if '手机号码' in row:
                        setattr(new_user, 'mobile_phone', str(row.get('手机号码', '')).strip())
                    if '移动电话' in row:
                        setattr(new_user, 'mobile_phone', str(row.get('移动电话', '')).strip())
                    if '生日' in row and row.get('生日'):
                        try:
                            new_user.birthday = datetime.datetime.strptime(str(row.get('生日')), '%Y/%m/%d')
                        except ValueError:
                            try:
                                new_user.birthday = datetime.datetime.strptime(str(row.get('生日')), '%Y-%m-%d')
                            except ValueError:
                                pass
                    if '性别' in row:
                        setattr(new_user, 'gender', str(row.get('性别', '')).strip())
                    if '工作语言' in row:
                        setattr(new_user, 'work_language', str(row.get('工作语言', '')).strip())
                    
                    db.session.add(new_user)
                    success_count += 1
                    
            except Exception as e:
                errors.append(f'第{row_idx}行：处理失败 - {str(e)}')
                error_count += 1
        
        # 提交数据库事务
        db.session.commit()
        
        # 记录审计日志
        create_audit_log(
            user_id=current_user_id,
            action='import_users',
            resource_type='user',
            resource_id=0,
            details={
                'success_count': success_count,
                'error_count': error_count,
                'filename': file.filename
            }
        )
        
        # 返回结果
        result = {
            'message': f'导入完成，成功{success_count}条，失败{error_count}条',
            'processed': success_count + error_count,
            'success_count': success_count,
            'error_count': error_count
        }
        
        if errors:
            result['errors'] = errors[:10]  # 只返回前 10 个错误
        
        return jsonify(result), 200
        
    except Exception as e:
        db.session.rollback()
        logger.error(f"导入用户失败：{str(e)}")
        return jsonify({'error': f'导入失败：{str(e)}'}), 500

# 获取所有部门列表
@users_bp.route('/departments', methods=['GET'])
@jwt_required()
def get_departments():
    db = get_db()
    User, UserRole, Department, Position = get_models()
    
    current_user_id = get_jwt_identity()
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    position_info = current_user.get_position_info()
    if not (current_user.is_super_admin or (position_info and position_info.is_admin)):
        return error_response('权限不足', 403)

    departments = Department.query.order_by(Department.name).all()
    department_list = [d.name for d in departments]

    return jsonify({'departments': department_list}), 200

# 获取部门人员列表
@users_bp.route('/department/<path:department_name>/members', methods=['GET'])
@jwt_required()
def get_department_members(department_name):
    db = get_db()
    User, UserRole, Department, Position = get_models()

    current_user_id = get_jwt_identity()
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    position_info = current_user.get_position_info()
    if not (current_user.is_super_admin or (position_info and position_info.is_admin)):
        return error_response('权限不足', 403)
    
    page, per_page = clamp_pagination(request.args.get('page'), request.args.get('per_page'))
    
    query = db.session.query(User).filter_by(department=department_name)
    
    pagination = query.order_by(User.id.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    
    members_data = []
    for user in pagination.items:
        members_data.append({
            'id': user.id,
            'username': user.username,
            'email': user.email,
            'first_name': user.first_name,
            'last_name': user.last_name,
            'position': user.position,
            'department': user.department,
            'is_active': user.is_active,
            'created_at': to_utc_iso(user.created_at) if user.created_at else None,
            'last_login': to_utc_iso(user.last_login) if user.last_login else None,
            'employee_id': getattr(user, 'employee_id', ''),
            'company_phone': getattr(user, 'company_phone', ''),
            'mobile_phone': getattr(user, 'mobile_phone', ''),
            'birthday': user.birthday.strftime('%Y-%m-%d') if user.birthday else '',
            'gender': getattr(user, 'gender', ''),
            'work_language': getattr(user, 'work_language', '')
        })
    
    return jsonify({
        'department': department_name,
        'members': members_data,
        'total': pagination.total,
        'page': pagination.page,
        'pages': pagination.pages,
        'per_page': pagination.per_page
    }), 200

# 创建部门
@users_bp.route('/departments', methods=['POST'])
@jwt_required()
def create_department():
    db = get_db()
    User, UserRole, Department, Position = get_models()

    current_user_id = get_jwt_identity()
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    position_info = current_user.get_position_info()
    if not (current_user.is_super_admin or (position_info and position_info.is_admin)):
        return error_response('权限不足', 403)

    data = request.get_json()
    department_name = data.get('department', '').strip()
    
    if not department_name:
        return jsonify({'error': '部门名称不能为空'}), 400
    
    existing_department = Department.query.filter_by(name=department_name).first()
    
    if existing_department:
        return jsonify({'error': '部门已存在'}), 400
    
    new_department = Department(name=department_name)
    db.session.add(new_department)
    db.session.commit()
    
    return jsonify({
        'message': '部门创建成功',
        'department': department_name
    }), 201

# 更新部门名称
@users_bp.route('/departments/<path:old_department_name>', methods=['PUT'])
@jwt_required()
def update_department(old_department_name):
    db = get_db()
    User, UserRole, Department, Position = get_models()

    current_user_id = get_jwt_identity()
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    position_info = current_user.get_position_info()
    if not (current_user.is_super_admin or (position_info and position_info.is_admin)):
        return error_response('权限不足', 403)

    data = request.get_json()
    new_department_name = data.get('department', '').strip()
    
    if not new_department_name:
        return jsonify({'error': '部门名称不能为空'}), 400
    
    if old_department_name == new_department_name:
        return jsonify({'message': '部门名称未变化'}), 200
    
    existing_department = Department.query.filter_by(name=new_department_name).first()
    
    if existing_department:
        return jsonify({'error': '新部门名称已存在'}), 400
    
    department = Department.query.filter_by(name=old_department_name).first()
    if department:
        department.name = new_department_name
    
    users_to_update = db.session.query(User).filter_by(department=old_department_name).all()
    for user in users_to_update:
        user.department = new_department_name
    
    db.session.commit()
    
    return jsonify({
        'message': '部门更新成功',
        'old_department': old_department_name,
        'new_department': new_department_name,
        'updated_count': len(users_to_update)
    }), 200

# 删除部门
@users_bp.route('/departments/<path:department_name>', methods=['DELETE'])
@jwt_required()
def delete_department(department_name):
    db = get_db()
    User, UserRole, Department, Position = get_models()
    
    current_user_id = get_jwt_identity()
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    position_info = current_user.get_position_info()
    if not (current_user.is_super_admin or (position_info and position_info.is_admin)):
        return error_response('权限不足', 403)

    users_in_department = db.session.query(User).filter_by(department=department_name).all()

    if users_in_department:
        return jsonify({
            'error': '该部门下还有成员，无法删除',
            'member_count': len(users_in_department)
        }), 400

    department = Department.query.filter_by(name=department_name).first()
    if department:
        db.session.delete(department)
        db.session.commit()

    return jsonify({
        'message': '部门删除成功',
        'department': department_name
    }), 200

# 批量添加用户到部门
@users_bp.route('/departments/<path:department_name>/members/batch-add', methods=['POST'])
@jwt_required()
def batch_add_department_members(department_name):
    db = get_db()
    User, UserRole, Department, Position = get_models()

    current_user_id = get_jwt_identity()
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    position_info = current_user.get_position_info()
    if not (current_user.is_super_admin or (position_info and position_info.is_admin)):
        return error_response('权限不足', 403)

    data = request.get_json()
    user_ids = data.get('user_ids', [])
    
    if not user_ids or not isinstance(user_ids, list):
        return jsonify({'error': '请提供有效的用户ID列表'}), 400
    
    success_count = 0
    failed_users = []
    
    for user_id in user_ids:
        try:
            user = db.session.query(User).get(user_id)
            if user:
                user.department = department_name
                success_count += 1
            else:
                failed_users.append({'id': user_id, 'reason': '用户不存在'})
        except Exception as e:
            failed_users.append({'id': user_id, 'reason': str(e)})
    
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': f'批量添加失败: {str(e)}'}), 500
    
    return jsonify({
        'message': f'成功添加 {success_count} 个用户到部门',
        'success_count': success_count,
        'failed_users': failed_users
    }), 200

# 批量移除部门用户
@users_bp.route('/departments/<path:department_name>/members/batch-remove', methods=['POST'])
@jwt_required()
def batch_remove_department_members(department_name):
    db = get_db()
    User, UserRole, Department, Position = get_models()

    current_user_id = get_jwt_identity()
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    position_info = current_user.get_position_info()
    if not (current_user.is_super_admin or (position_info and position_info.is_admin)):
        return error_response('权限不足', 403)

    data = request.get_json()
    user_ids = data.get('user_ids', [])

    if not user_ids or not isinstance(user_ids, list):
        return jsonify({'error': '请提供有效的用户ID列表'}), 400

    success_count = 0
    failed_users = []

    for user_id in user_ids:
        try:
            user = db.session.query(User).get(user_id)
            if user and user.department == department_name:
                user.department = ''
                success_count += 1
            else:
                failed_users.append({'id': user_id, 'reason': '用户不存在或不在该部门'})
        except Exception as e:
            failed_users.append({'id': user_id, 'reason': str(e)})
    
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': f'批量移除失败: {str(e)}'}), 500
    
    return jsonify({
        'message': f'成功从部门移除 {success_count} 个用户',
        'success_count': success_count,
        'failed_users': failed_users
    }), 200

# 获取所有职位列表
@users_bp.route('/positions', methods=['GET'])
@jwt_required()
def get_positions():
    db = get_db()
    User, UserRole, Department, Position = get_models()
    
    current_user_id = get_jwt_identity()
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)
    
    positions = Position.query.order_by(Position.name).all()
    position_list = [p.name for p in positions]
    
    return jsonify({'positions': position_list}), 200

# 获取职位人员列表
@users_bp.route('/position/<path:position_name>/members', methods=['GET'])
@jwt_required()
def get_position_members(position_name):
    db = get_db()
    User, UserRole, Department, Position = get_models()

    current_user_id = get_jwt_identity()
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    position_info = current_user.get_position_info()
    if not (current_user.is_super_admin or (position_info and position_info.is_admin)):
        return error_response('权限不足', 403)

    page, per_page = clamp_pagination(request.args.get('page'), request.args.get('per_page'))

    query = db.session.query(User).filter_by(position=position_name)

    pagination = query.order_by(User.id.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )

    members_data = []
    for user in pagination.items:
        members_data.append({
            'id': user.id,
            'username': user.username,
            'email': user.email,
            'first_name': user.first_name,
            'last_name': user.last_name,
            'position': user.position,
            'department': user.department,
            'is_active': user.is_active,
            'created_at': to_utc_iso(user.created_at) if user.created_at else None,
            'last_login': to_utc_iso(user.last_login) if user.last_login else None,
            'employee_id': getattr(user, 'employee_id', ''),
            'company_phone': getattr(user, 'company_phone', ''),
            'mobile_phone': getattr(user, 'mobile_phone', ''),
            'birthday': user.birthday.strftime('%Y-%m-%d') if user.birthday else '',
            'gender': getattr(user, 'gender', ''),
            'work_language': getattr(user, 'work_language', '')
        })

    return jsonify({
        'position': position_name,
        'members': members_data,
        'total': pagination.total,
        'page': pagination.page,
        'pages': pagination.pages,
        'per_page': pagination.per_page
    }), 200

# 创建职位
@users_bp.route('/positions', methods=['POST'])
@jwt_required()
def create_position():
    db = get_db()
    User, UserRole, Department, Position = get_models()

    current_user_id = get_jwt_identity()
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    position_info = current_user.get_position_info()
    if not (current_user.is_super_admin or (position_info and position_info.is_admin)):
        return error_response('权限不足', 403)

    data = request.get_json()
    position_name = data.get('position', '').strip()

    if not position_name:
        return jsonify({'error': '职位名称不能为空'}), 400

    existing_position = db.session.query(Position).filter_by(name=position_name).first()

    if existing_position:
        return jsonify({'error': '职位已存在'}), 400

    new_position = Position(name=position_name)
    db.session.add(new_position)
    db.session.commit()

    return jsonify({
        'message': '职位创建成功',
        'position': position_name
    }), 201

# 更新职位名称
@users_bp.route('/positions/<path:old_position_name>', methods=['PUT'])
@jwt_required()
def update_position(old_position_name):
    db = get_db()
    User, UserRole, Department, Position = get_models()

    current_user_id = get_jwt_identity()
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    position_info = current_user.get_position_info()
    if not (current_user.is_super_admin or (position_info and position_info.is_admin)):
        return error_response('权限不足', 403)

    data = request.get_json()
    new_position_name = data.get('position', '').strip()

    if not new_position_name:
        return jsonify({'error': '职位名称不能为空'}), 400

    if old_position_name == new_position_name:
        return jsonify({'message': '职位名称未变化'}), 200

    existing_position = db.session.query(Position).filter_by(name=new_position_name).first()

    if existing_position:
        return jsonify({'error': '新职位名称已存在'}), 400

    position = db.session.query(Position).filter_by(name=old_position_name).first()
    if position:
        position.name = new_position_name

    users_to_update = db.session.query(User).filter_by(position=old_position_name).all()
    for user in users_to_update:
        user.position = new_position_name

    db.session.commit()

    return jsonify({
        'message': '职位更新成功',
        'old_position': old_position_name,
        'new_position': new_position_name,
        'updated_count': len(users_to_update)
    }), 200

# 删除职位
@users_bp.route('/positions/<path:position_name>', methods=['DELETE'])
@jwt_required()
def delete_position(position_name):
    db = get_db()
    User, UserRole, Department, Position = get_models()

    current_user_id = get_jwt_identity()
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    position_info = current_user.get_position_info()
    if not (current_user.is_super_admin or (position_info and position_info.is_admin)):
        return error_response('权限不足', 403)

    users_with_position = db.session.query(User).filter_by(position=position_name).all()

    if users_with_position:
        return jsonify({
            'error': '该职位下还有成员，无法删除',
            'member_count': len(users_with_position)
        }), 400
    
    position = db.session.query(Position).filter_by(name=position_name).first()
    if position:
        db.session.delete(position)
        db.session.commit()
    
    return jsonify({
        'message': '职位删除成功',
        'position': position_name
    }), 200

# 获取所有可用权限列表
@users_bp.route('/permissions', methods=['GET'])
@jwt_required()
def get_all_permissions():
    """获取所有可分配的权限列表"""
    db = get_db()
    User, UserRole, Department, Position = get_models()

    current_user_id = get_jwt_identity()
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    if not _check_module_perm(current_user, 'module_perm:view'):
        return jsonify({'error': '权限不足', 'code': 'PERMISSION_DENIED', 'required_permission': 'module_perm:view'}), 403

    from models.permissions import DEFAULT_ROLES, get_permission_categories
    permission_categories = get_permission_categories()

    return jsonify({
        'permissions': permission_categories,
        'roles': DEFAULT_ROLES
    }), 200

# 获取用户的自定义权限
@users_bp.route('/<int:user_id>/permissions', methods=['GET'])
@jwt_required()
def get_user_permissions(user_id):
    """获取指定用户的自定义权限"""
    from models.permissions import DEFAULT_ROLES

    db = get_db()
    User, UserRole, Department, Position = get_models()

    current_user_id = get_jwt_identity()
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    if not _check_module_perm(current_user, 'module_perm:view'):
        return jsonify({'error': '权限不足', 'code': 'PERMISSION_DENIED', 'required_permission': 'module_perm:view'}), 403

    target_user = db.session.query(User).get(user_id)
    if not target_user:
        return error_response('用户不存在', 404)

    target_position = target_user.get_position_info()
    custom_perms = target_user.get_custom_permissions()

    return jsonify({
        'user_id': user_id,
        'username': target_user.username,
        'position': target_user.position,
        'is_super_admin': target_user.is_super_admin,
        'custom_permissions': custom_perms,
        'all_permissions': custom_perms.get('allowed', []) + custom_perms.get('denied', [])
    }), 200

# 更新用户的自定义权限
@users_bp.route('/<int:user_id>/permissions', methods=['PUT'])
@log_api_call
@log_business_operation
@jwt_required()
def update_user_permissions(user_id):
    """更新指定用户的自定义权限"""
    db, User, UserRole, create_audit_log = get_db_and_models()

    data = request.get_json()

    current_user_id = get_jwt_identity()
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    if not _check_module_perm(current_user, 'module_perm:edit'):
        return jsonify({'error': '权限不足', 'code': 'PERMISSION_DENIED', 'required_permission': 'module_perm:edit'}), 403

    target_user = db.session.query(User).get(user_id)
    if not target_user:
        return error_response('用户不存在', 404)

    target_position = target_user.get_position_info()
    if target_position and target_position.is_admin:
        return jsonify({'error': '无法修改管理员的权限'}), 403

    if target_user.is_super_admin:
        return jsonify({'error': '无法修改系统管理员的权限'}), 403

    if 'allowed' in data:
        if not isinstance(data['allowed'], list):
            return jsonify({'error': 'allowed权限必须为列表'}), 400

    if 'denied' in data:
        if not isinstance(data['denied'], list):
            return jsonify({'error': 'denied权限必须为列表'}), 400

    custom_perms = {
        'allowed': data.get('allowed', []),
        'denied': data.get('denied', [])
    }

    target_user.set_custom_permissions(custom_perms)

    try:
        db.session.commit()

        log_manager = get_log_manager()
        log_manager.log_business(
            operation='user_permissions_updated',
            user_id=current_user_id,
            details={
                'target_user_id': user_id,
                'username': target_user.username,
                'new_permissions': custom_perms
            }
        )

        create_audit_log(
            user_id=current_user_id,
            action='update_user_permissions',
            resource_type='user',
            resource_id=user_id,
            details={'username': target_user.username, 'permissions': custom_perms}
        )

        return jsonify({
            'message': '权限更新成功',
            'user_id': user_id,
            'username': target_user.username,
            'custom_permissions': custom_perms
        }), 200
    except Exception as e:
        db.session.rollback()
        log_manager = get_log_manager()
        log_manager.log_error('update_user_permissions_error', f"更新用户权限失败: {str(e)}")
        return jsonify({'error': '更新权限失败'}), 500

# 批量更新用户角色
@users_bp.route('/batch-update-role', methods=['POST'])
@log_api_call
@jwt_required()
def batch_update_user_role():
    """批量更新用户角色"""
    db = get_db()
    User, UserRole, Department, Position = get_models()

    data = request.get_json()

    if not data or 'user_ids' not in data or 'role' not in data:
        return jsonify({'error': '请提供用户ID列表和新角色'}), 400

    user_ids = data['user_ids']
    new_position = data.get('position', '')

    current_user_id = get_jwt_identity()
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    position_info = current_user.get_position_info()
    if not (current_user.is_super_admin or (position_info and position_info.is_admin)):
        return error_response('权限不足', 403)

    if not new_position:
        return jsonify({'error': '职位不能为空'}), 400

    existing_position = db.session.query(Position).filter_by(name=new_position).first()
    if not existing_position:
        return jsonify({'error': '无效的职位'}), 400

    success_count = 0
    failed_users = []

    for user_id in user_ids:
        try:
            user = db.session.query(User).get(user_id)
            if not user:
                failed_users.append({'id': user_id, 'reason': '用户不存在'})
                continue
            if user.is_super_admin:
                failed_users.append({'id': user_id, 'reason': '无法修改系统管理员职位'})
                continue
            user.position = new_position
            success_count += 1
        except Exception as e:
            failed_users.append({'id': user_id, 'reason': str(e)})

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': f'批量更新失败: {str(e)}'}), 500

    return jsonify({
        'message': f'成功更新 {success_count} 个用户的职位',
        'success_count': success_count,
        'failed_users': failed_users
    }), 200

# 获取职位列表
@users_bp.route('/positions', methods=['GET'])
@jwt_required()
def get_position_list():
    """获取所有职位列表"""
    db = get_db()
    User, UserRole, Department, Position = get_models()

    current_user_id = get_jwt_identity()
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    position_info = current_user.get_position_info()
    if not (current_user.is_super_admin or (position_info and position_info.is_admin)):
        return error_response('权限不足', 403)

    positions = Position.query.all()
    positions_data = []
    for pos in positions:
        user_count = db.session.query(User).filter_by(position=pos.name).count()
        positions_data.append({
            'name': pos.name,
            'description': pos.description,
            'is_admin': pos.is_admin,
            'is_manager': pos.is_manager,
            'user_count': user_count
        })

    return jsonify({'positions': positions_data}), 200

def _build_user_data(user):
    """构建用户数据字典"""
    return {
        'id': user.id,
        'username': user.username,
        'email': user.email,
        'first_name': user.first_name,
        'last_name': user.last_name,
        'position': user.position,
        'department': user.department,
        'is_active': user.is_active,
        'created_at': to_utc_iso(user.created_at) if user.created_at else None,
        'last_login': to_utc_iso(user.last_login) if user.last_login else None,
        'employee_id': getattr(user, 'employee_id', ''),
        'company_phone': getattr(user, 'company_phone', ''),
        'mobile_phone': getattr(user, 'mobile_phone', ''),
        'birthday': user.birthday.strftime('%Y-%m-%d') if user.birthday else '',
        'gender': getattr(user, 'gender', ''),
        'work_language': getattr(user, 'work_language', '')
    }


def _get_department_members(db, User, department_name, page=1, per_page=20, search=''):
    """获取部门成员列表"""
    query = db.session.query(User).filter_by(department=department_name)

    if search:
        query = query.filter(
            (User.username.contains(search)) |
            (User.email.contains(search)) |
            (User.first_name.contains(search)) |
            (User.last_name.contains(search))
        )

    pagination = query.order_by(User.id.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )

    members_data = [_build_user_data(user) for user in pagination.items]

    return {
        'members': members_data,
        'total': pagination.total,
        'page': pagination.page,
        'pages': pagination.pages,
        'per_page': pagination.per_page,
        'statistics': {
            'total': pagination.total,
            'active': db.session.query(User).filter_by(department=department_name, is_active=True).count(),
            'inactive': db.session.query(User).filter_by(department=department_name, is_active=False).count()
        }
    }


@users_bp.route('/my-department', methods=['GET'])
@jwt_required()
def get_my_department():
    """
    获取我的部门信息

    权限规则：
    1. 系统管理员（is_super_admin=True）：查看所有部门和所有人员
    2. 部门经理（position.is_manager=True）：查看自己部门的成员
    3. 普通员工：只能查看自己的部门信息，不能查看成员列表
    """
    db = get_db()
    User, UserRole, Department, Position = get_models()

    current_user_id = get_jwt_identity()
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    page, per_page = clamp_pagination(request.args.get('page'), request.args.get('per_page'))
    search = request.args.get('search', '').strip()
    department_filter = request.args.get('department', '').strip()

    current_user_data = {
        'id': current_user.id,
        'username': current_user.username,
        'position': current_user.position,
        'department': current_user.department
    }

    if current_user.is_system_admin():
        departments = Department.query.order_by(Department.name).all()
        departments_data = [
            {
                'id': dept.id,
                'name': dept.name,
                'description': dept.description,
                'member_count': db.session.query(User).filter_by(department=dept.name).count()
            }
            for dept in departments
        ]

        query = User.query
        if department_filter:
            query = query.filter_by(department=department_filter)
        if search:
            query = query.filter(
                (User.username.contains(search)) |
                (User.email.contains(search)) |
                (User.first_name.contains(search)) |
                (User.last_name.contains(search))
            )

        pagination = query.order_by(User.id.desc()).paginate(
            page=page, per_page=per_page, error_out=False
        )

        members_data = [_build_user_data(user) for user in pagination.items]

        total_users = User.query.count()
        active_users = db.session.query(User).filter_by(is_active=True).count()
        inactive_users = db.session.query(User).filter_by(is_active=False).count()

        return jsonify({
            'has_department': True,
            'is_manager': True,
            'is_system_admin': True,
            'can_view_all': True,
            'departments': departments_data,
            'members': members_data,
            'total_members': pagination.total,
            'page': pagination.page,
            'pages': pagination.pages,
            'per_page': pagination.per_page,
            'current_user': current_user_data,
            'statistics': {
                'total': total_users,
                'active': active_users,
                'inactive': inactive_users
            }
        }), 200

    if not current_user.department:
        return jsonify({
            'has_department': False,
            'is_manager': False,
            'is_system_admin': False,
            'can_view_all': False,
            'current_user': current_user_data,
            'message': '你尚未加入任何部门'
        }), 200

    department = Department.query.filter_by(name=current_user.department).first()

    response_data = {
        'has_department': True,
        'is_manager': current_user.is_department_manager(),
        'is_system_admin': False,
        'can_view_all': False,
        'department': {
            'id': department.id if department else None,
            'name': current_user.department,
            'description': department.description if department else None
        },
        'current_user': current_user_data
    }

    if current_user.is_department_manager():
        members_result = _get_department_members(
            db, User, current_user.department,
            page=page, per_page=per_page, search=search
        )
        response_data.update(members_result)
    else:
        response_data['message'] = '你不是部门经理，无法查看部门员工列表'

    return jsonify(response_data), 200


# ==================== 大功能模块（侧边栏一级菜单）可见性管理 ====================

def _module_codes():
    """获取所有大功能模块编码集合（用于校验入参）"""
    from models.permissions import get_module_catalog
    return {m['code'] for m in get_module_catalog()}


def _serialize_module(module):
    """序列化单个模块信息"""
    return {
        'code': module['code'],
        'name': module['name'],
        'icon': module.get('icon', ''),
        'path': module.get('path', ''),
        'description': module.get('description', ''),
        'default': module.get('default', False)
    }


@users_bp.route('/module-permissions/catalog', methods=['GET'])
@jwt_required()
def get_module_permissions_catalog():
    """获取系统所有的大功能模块列表（用于配置页面的选项）"""
    db = get_db()
    User, _, _, _ = get_models()

    current_user_id = get_jwt_identity()
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    # 需要 module_perm:view 权限
    if not _check_module_perm(current_user, 'module_perm:view'):
        return jsonify({'error': '权限不足', 'code': 'PERMISSION_DENIED', 'required_permission': 'module_perm:view'}), 403

    from models.permissions import get_module_catalog
    modules = [_serialize_module(m) for m in get_module_catalog()]
    return jsonify({'modules': modules}), 200


@users_bp.route('/module-permissions/users', methods=['GET'])
@jwt_required()
def list_users_module_permissions():
    """获取用户的模块可见性概览列表

    Query 参数:
        keyword: 模糊搜索用户名/邮箱
        page, per_page: 分页
    """
    db = get_db()
    User, _, _, _ = get_models()

    current_user_id = get_jwt_identity()
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    if not _check_module_perm(current_user, 'module_perm:view_all'):
        return error_response('权限不足', 403, code='PERMISSION_DENIED')

    from models.permissions import get_module_catalog
    catalog = get_module_catalog()
    total_module_count = len(catalog)

    keyword = request.args.get('keyword', '').strip()
    page, per_page = clamp_pagination(request.args.get('page'), request.args.get('per_page'))

    query = User.query
    if keyword:
        query = query.filter(
            (User.username.contains(keyword)) |
            (User.email.contains(keyword)) |
            (User.first_name.contains(keyword)) |
            (User.last_name.contains(keyword))
        )

    pagination = query.order_by(User.id.asc()).paginate(
        page=page, per_page=per_page, error_out=False
    )

    items = []
    for user in pagination.items:
        accessible = user.get_accessible_modules()
        is_admin_user = user.is_system_admin()
        items.append({
            'id': user.id,
            'username': user.username,
            'email': user.email,
            'first_name': user.first_name,
            'last_name': user.last_name,
            'position': user.position,
            'department': user.department,
            'is_active': user.is_active,
            'is_super_admin': user.is_super_admin,
            'is_admin': is_admin_user,
            'accessible_modules': accessible,
            'accessible_count': len(accessible),
            'total_module_count': total_module_count,
            'is_default': not bool(user.accessible_modules)
        })

    # 统计：自定义配置用户数（排除系统管理员）
    custom_count = User.query.filter(
        User.accessible_modules.isnot(None),
        User.accessible_modules != '',
        User.is_super_admin == False  # noqa: E712
    ).count()

    return jsonify({
        'items': items,
        'total': pagination.total,
        'custom_count': custom_count,
        'page': pagination.page,
        'pages': pagination.pages,
        'per_page': pagination.per_page
    }), 200


@users_bp.route('/<int:user_id>/module-permissions', methods=['GET'])
@jwt_required()
def get_user_module_permissions(user_id):
    """获取指定用户的可访问模块（含全量模块信息）和细分权限（额外/限制）"""
    db = get_db()
    User, _, _, _ = get_models()

    current_user_id = get_jwt_identity()
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    if not _check_module_perm(current_user, 'module_perm:view'):
        return jsonify({'error': '权限不足', 'code': 'PERMISSION_DENIED', 'required_permission': 'module_perm:view'}), 403

    target_user = db.session.query(User).get(user_id)
    if not target_user:
        return error_response('用户不存在', 404)

    from models.permissions import get_module_catalog
    catalog = get_module_catalog()
    accessible = set(target_user.get_accessible_modules())
    modules = []
    for m in catalog:
        item = _serialize_module(m)
        item['accessible'] = m['code'] in accessible
        modules.append(item)

    custom_perms = target_user.get_custom_permissions() or {}
    return jsonify({
        'user_id': user_id,
        'username': target_user.username,
        'is_super_admin': target_user.is_super_admin,
        'is_admin': target_user.is_system_admin(),
        'is_default': not bool(target_user.accessible_modules),
        'modules': modules,
        'custom_permissions': {
            'allowed': custom_perms.get('allowed', []) or [],
            'denied': custom_perms.get('denied', []) or []
        }
    }), 200


@users_bp.route('/<int:user_id>/module-permissions', methods=['PUT'])
@log_api_call
@log_business_operation
@jwt_required()
def update_user_module_permissions(user_id):
    """更新指定用户的可访问模块和细分权限

    Body:
        {
            "modules": ["module:project", "module:bug", ...],   // 可见模块编码
            "allowed": ["attendance:view", ...],                 // 额外权限
            "denied": ["attendance:leave_approve", ...]          // 限制权限
        }
    """
    db, User, _, create_audit_log = get_db_and_models()

    data = request.get_json() or {}
    modules = data.get('modules', [])

    if not isinstance(modules, list):
        return jsonify({'error': 'modules 字段必须为列表'}), 400

    current_user_id = get_jwt_identity()
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    if not _check_module_perm(current_user, 'module_perm:edit'):
        return jsonify({'error': '权限不足', 'code': 'PERMISSION_DENIED', 'required_permission': 'module_perm:edit'}), 403

    target_user = db.session.query(User).get(user_id)
    if not target_user:
        return error_response('用户不存在', 404)

    # 系统管理员本身始终拥有所有模块，配置无效
    if target_user.is_super_admin:
        return jsonify({'error': '系统管理员默认拥有所有模块，无需配置'}), 400

    valid_codes = _module_codes()
    invalid = [m for m in modules if m not in valid_codes]
    if invalid:
        return jsonify({'error': f'包含无效的模块编码: {", ".join(invalid)}'}), 400

    # 处理细分权限
    allowed_perms = data.get('allowed', None)
    denied_perms = data.get('denied', None)
    if allowed_perms is not None and not isinstance(allowed_perms, list):
        return jsonify({'error': 'allowed 字段必须为列表'}), 400
    if denied_perms is not None and not isinstance(denied_perms, list):
        return jsonify({'error': 'denied 字段必须为列表'}), 400

    # 空数组视为重置为系统默认
    target_user.set_accessible_modules(modules)

    # 合并保存细分权限：未传 allowed/denied 时保留原有值
    if allowed_perms is not None or denied_perms is not None:
        existing = target_user.get_custom_permissions() or {}
        new_custom = {
            'allowed': list(allowed_perms) if allowed_perms is not None else list(existing.get('allowed', []) or []),
            'denied': list(denied_perms) if denied_perms is not None else list(existing.get('denied', []) or [])
        }
        target_user.set_custom_permissions(new_custom)

    try:
        db.session.commit()

        try:
            log_manager = get_log_manager()
            log_manager.log_business(
                operation='user_module_permissions_updated',
                user_id=current_user_id,
                details={
                    'target_user_id': user_id,
                    'username': target_user.username,
                    'modules': modules,
                    'reset_to_default': len(modules) == 0
                }
            )
        except Exception:
            pass

        try:
            create_audit_log(
                user_id=current_user_id,
                action='update_user_module_permissions',
                resource_type='user',
                resource_id=user_id,
                details={'username': target_user.username, 'modules': modules}
            )
        except Exception:
            pass

        return jsonify({
            'message': '模块权限更新成功',
            'user_id': user_id,
            'username': target_user.username,
            'modules': modules
        }), 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"更新用户模块权限失败: {e}")
        return jsonify({'error': '更新失败'}), 500


@users_bp.route('/<int:user_id>/module-permissions/reset', methods=['POST'])
@log_api_call
@jwt_required()
def reset_user_module_permissions(user_id):
    """将指定用户的模块可见性重置为系统默认"""
    db, User, _, create_audit_log = get_db_and_models()

    current_user_id = get_jwt_identity()
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    if not _check_module_perm(current_user, 'module_perm:reset'):
        return jsonify({'error': '权限不足', 'code': 'PERMISSION_DENIED', 'required_permission': 'module_perm:reset'}), 403

    target_user = db.session.query(User).get(user_id)
    if not target_user:
        return error_response('用户不存在', 404)

    if target_user.is_super_admin:
        return jsonify({'error': '系统管理员无需重置'}), 400

    target_user.reset_accessible_modules()
    # 同时清空细分权限
    target_user.set_custom_permissions({'allowed': [], 'denied': []})
    try:
        db.session.commit()

        try:
            create_audit_log(
                user_id=current_user_id,
                action='reset_user_module_permissions',
                resource_type='user',
                resource_id=user_id,
                details={'username': target_user.username}
            )
        except Exception:
            pass

        return jsonify({
            'message': '已重置为系统默认模块可见性',
            'user_id': user_id,
            'username': target_user.username
        }), 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"重置用户模块权限失败: {e}")
        return jsonify({'error': '重置失败'}), 500


# =============================================================================
# 权限模板管理
# =============================================================================
def _check_template_perm(user, perm_code):
    """校验用户是否可执行权限模板的某项操作

    规则：
    - 系统管理员（is_super_admin=True）放行
    - 职位是 admin/manager 放行
    - 否则要求 check_permission(perm_code) 为 True
    """
    if not user:
        return False
    if user.is_super_admin:
        return True
    pos = user.get_position_info()
    if pos and pos.is_admin:
        return True
    return user.check_permission(perm_code)


def _load_template_model():
    """延迟加载 PermissionTemplate 模型，避免循环导入

    注意：不能从 models.user 引入，因为 models.user 中定义了与 enhanced_app 重复的 User 类，
    会触发 SQLAlchemy "Multiple classes found for path 'User'" 错误。
    """
    from models.permission_template import PermissionTemplate
    return PermissionTemplate


def _load_user_model():
    from enhanced_app import User
    return User


@users_bp.route('/permission-templates', methods=['GET'])
@jwt_required()
def list_permission_templates():
    """获取权限模板列表

    Query:
        keyword: 模板名/描述模糊搜索
        category: 按分类过滤 (builtin / role / custom)
        include_content: 是否包含完整内容（默认 false，只返回概要）
    """
    db = get_db()
    User = _load_user_model()
    PermissionTemplate = _load_template_model()

    current_user_id = get_jwt_identity()
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    if not _check_template_perm(current_user, 'template:view'):
        return jsonify({'error': '权限不足', 'code': 'PERMISSION_DENIED', 'required_permission': 'template:view'}), 403

    keyword = (request.args.get('keyword') or '').strip()
    category = (request.args.get('category') or '').strip()
    include_content = request.args.get('include_content', 'false').lower() == 'true'

    query = db.session.query(PermissionTemplate)
    if category:
        query = query.filter(PermissionTemplate.category == category)
    if keyword:
        query = query.filter(
            (PermissionTemplate.name.ilike(f'%{keyword}%')) |
            (PermissionTemplate.description.ilike(f'%{keyword}%'))
        )

    query = query.order_by(PermissionTemplate.is_builtin.desc(), PermissionTemplate.sort_order.asc(), PermissionTemplate.id.asc())
    items = [t.to_dict(with_content=include_content) for t in query.all()]

    return jsonify({
        'items': items,
        'total': len(items)
    }), 200


@users_bp.route('/permission-templates/<int:template_id>', methods=['GET'])
@jwt_required()
def get_permission_template(template_id):
    """获取单个权限模板详情"""
    db = get_db()
    User = _load_user_model()
    PermissionTemplate = _load_template_model()

    current_user_id = get_jwt_identity()
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    if not _check_template_perm(current_user, 'template:view'):
        return jsonify({'error': '权限不足', 'code': 'PERMISSION_DENIED', 'required_permission': 'template:view'}), 403

    tpl = db.session.query(PermissionTemplate).get(template_id)
    if not tpl:
        return jsonify({'error': '模板不存在'}), 404

    return jsonify(tpl.to_dict(with_content=True)), 200


@users_bp.route('/permission-templates', methods=['POST'])
@jwt_required()
def create_permission_template():
    """创建权限模板"""
    db = get_db()
    User = _load_user_model()
    PermissionTemplate = _load_template_model()

    current_user_id = get_jwt_identity()
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    if not _check_template_perm(current_user, 'template:create'):
        return jsonify({'error': '权限不足', 'code': 'PERMISSION_DENIED', 'required_permission': 'template:create'}), 403

    data = request.get_json() or {}
    name = (data.get('name') or '').strip()
    if not name:
        return jsonify({'error': '模板名称不能为空'}), 400

    if db.session.query(PermissionTemplate).filter_by(name=name).first():
        return jsonify({'error': '模板名称已存在'}), 400

    tpl = PermissionTemplate(
        name=name,
        description=(data.get('description') or '').strip(),
        category=(data.get('category') or 'custom').strip() or 'custom',
        icon=(data.get('icon') or 'Document').strip() or 'Document',
        is_builtin=False,
        is_active=True,
        sort_order=int(data.get('sort_order') or 100),
        created_by=current_user_id
    )
    tpl.role = (data.get('role') or '').strip() or None
    tpl.set_modules(data.get('modules') or [])
    tpl.set_allowed_permissions(data.get('allowed_permissions') or [])
    tpl.set_denied_permissions(data.get('denied_permissions') or [])

    try:
        db.session.add(tpl)
        db.session.commit()
        return jsonify(tpl.to_dict(with_content=True)), 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"创建权限模板失败: {e}")
        return jsonify({'error': '创建失败'}), 500


@users_bp.route('/permission-templates/<int:template_id>', methods=['PUT'])
@jwt_required()
def update_permission_template(template_id):
    """更新权限模板"""
    db = get_db()
    User = _load_user_model()
    PermissionTemplate = _load_template_model()

    current_user_id = get_jwt_identity()
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    if not _check_template_perm(current_user, 'template:edit'):
        return jsonify({'error': '权限不足', 'code': 'PERMISSION_DENIED', 'required_permission': 'template:edit'}), 403

    tpl = db.session.query(PermissionTemplate).get(template_id)
    if not tpl:
        return jsonify({'error': '模板不存在'}), 404

    # 内置模板允许有 template:edit 权限的用户编辑

    data = request.get_json() or {}

    if 'name' in data:
        new_name = (data.get('name') or '').strip()
        if not new_name:
            return jsonify({'error': '模板名称不能为空'}), 400
        # 唯一性校验
        exists = db.session.query(PermissionTemplate).filter(PermissionTemplate.name == new_name, PermissionTemplate.id != template_id).first()
        if exists:
            return jsonify({'error': '模板名称已存在'}), 400
        tpl.name = new_name

    if 'description' in data:
        tpl.description = (data.get('description') or '').strip()
    if 'icon' in data:
        tpl.icon = (data.get('icon') or 'Document').strip() or 'Document'
    if 'category' in data:
        tpl.category = (data.get('category') or 'custom').strip() or 'custom'
    if 'is_active' in data:
        tpl.is_active = bool(data.get('is_active'))
    if 'sort_order' in data:
        try:
            tpl.sort_order = int(data.get('sort_order') or 0)
        except (TypeError, ValueError):
            pass
    if 'role' in data:
        tpl.role = (data.get('role') or '').strip() or None

    if 'modules' in data:
        tpl.set_modules(data.get('modules') or [])
    if 'allowed_permissions' in data:
        tpl.set_allowed_permissions(data.get('allowed_permissions') or [])
    if 'denied_permissions' in data:
        tpl.set_denied_permissions(data.get('denied_permissions') or [])

    try:
        db.session.commit()
        return jsonify(tpl.to_dict(with_content=True)), 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"更新权限模板失败: {e}")
        return jsonify({'error': '更新失败'}), 500


@users_bp.route('/permission-templates/<int:template_id>', methods=['DELETE'])
@jwt_required()
def delete_permission_template(template_id):
    """删除权限模板"""
    db = get_db()
    User = _load_user_model()
    PermissionTemplate = _load_template_model()

    current_user_id = get_jwt_identity()
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    if not _check_template_perm(current_user, 'template:delete'):
        return jsonify({'error': '权限不足', 'code': 'PERMISSION_DENIED', 'required_permission': 'template:delete'}), 403

    tpl = db.session.query(PermissionTemplate).get(template_id)
    if not tpl:
        return jsonify({'error': '模板不存在'}), 404

    if tpl.is_builtin:
        return jsonify({'error': '内置模板不允许删除'}), 400

    try:
        db.session.delete(tpl)
        db.session.commit()
        return jsonify({'message': '已删除'}), 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"删除权限模板失败: {e}")
        return jsonify({'error': '删除失败'}), 500


@users_bp.route('/permission-templates/<int:template_id>/apply', methods=['POST'])
@jwt_required()
def apply_permission_template(template_id):
    """把模板一键应用到一个或多个用户

    Body:
        { "user_ids": [1, 2, 3] }
    """
    db = get_db()
    User = _load_user_model()
    PermissionTemplate = _load_template_model()

    current_user_id = get_jwt_identity()
    current_user = db.session.query(User).get(current_user_id)
    if not current_user:
        return error_response('用户不存在', 404)

    if not _check_template_perm(current_user, 'template:apply'):
        return jsonify({'error': '权限不足', 'code': 'PERMISSION_DENIED', 'required_permission': 'template:apply'}), 403

    tpl = db.session.query(PermissionTemplate).get(template_id)
    if not tpl:
        return jsonify({'error': '模板不存在'}), 404
    if not tpl.is_active:
        return jsonify({'error': '模板已停用'}), 400

    data = request.get_json() or {}
    user_ids = data.get('user_ids') or []
    if not isinstance(user_ids, list) or not user_ids:
        return jsonify({'error': 'user_ids 必须为非空数组'}), 400

    # 系统管理员不应用模板（已是全部权限）
    targets = db.session.query(User).filter(User.id.in_(user_ids)).all()
    if not targets:
        return jsonify({'error': '未找到目标用户'}), 404

    applied = []
    skipped = []
    for u in targets:
        if u.is_super_admin:
            skipped.append({'user_id': u.id, 'username': u.username, 'reason': '系统管理员不应用模板'})
            continue
        try:
            tpl.apply_to_user(u)
            applied.append({'user_id': u.id, 'username': u.username})
        except Exception as e:
            logger.error(f"应用模板到用户 {u.id} 失败: {e}")
            skipped.append({'user_id': u.id, 'username': u.username, 'reason': '应用失败'})

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"提交模板应用失败: {e}")
        return jsonify({'error': '应用失败'}), 500

    # 审计日志
    try:
        from enhanced_app import create_audit_log
        create_audit_log(
            user_id=current_user_id,
            action='apply_permission_template',
            resource_type='permission_template',
            resource_id=template_id,
            details={
                'template_name': tpl.name,
                'applied_user_ids': [a['user_id'] for a in applied],
                'skipped': skipped
            }
        )
    except Exception:
        pass

    return jsonify({
        'message': f'已成功应用模板到 {len(applied)} 个用户',
        'template_id': template_id,
        'template_name': tpl.name,
        'applied': applied,
        'skipped': skipped,
        'applied_count': len(applied),
        'skipped_count': len(skipped)
    }), 200
