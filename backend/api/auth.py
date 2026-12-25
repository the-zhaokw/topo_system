from flask import Blueprint, request, jsonify
from flask_jwt_extended import (
    create_access_token, create_refresh_token, jwt_required,
    get_jwt_identity, get_jwt, decode_token,
)
from werkzeug.security import check_password_hash, generate_password_hash
from datetime import datetime, timedelta
from utils.time_utils import to_utc_iso, now_china, parse_iso_date
import re
import json
import time
import threading
import logging
import traceback

logger = logging.getLogger(__name__)

# 登录失败锁定（内存级，无需数据库迁移）：按 IP + 用户名计数
_LOGIN_FAILURES = {}
_LOGIN_FAILURES_LOCK = threading.Lock()
LOGIN_MAX_FAILURES = 5
LOGIN_LOCK_SECONDS = 15 * 60


def _login_key(username):
    return (request.remote_addr or 'unknown', username)


def _is_login_locked(username):
    key = _login_key(username)
    with _LOGIN_FAILURES_LOCK:
        state = _LOGIN_FAILURES.get(key)
        if not state:
            return 0
        if state['locked_until'] and state['locked_until'] > time.time():
            return int(state['locked_until'] - time.time()) + 1
        # 锁定已过期，重置
        if state['locked_until'] and state['locked_until'] <= time.time():
            _LOGIN_FAILURES.pop(key, None)
        return 0


def _record_login_failure(username):
    key = _login_key(username)
    with _LOGIN_FAILURES_LOCK:
        state = _LOGIN_FAILURES.setdefault(key, {'count': 0, 'locked_until': 0})
        state['count'] += 1
        if state['count'] >= LOGIN_MAX_FAILURES:
            state['locked_until'] = time.time() + LOGIN_LOCK_SECONDS
            logger.warning(f"登录失败次数过多，账号 {username} 来自 {request.remote_addr} 已锁定 {LOGIN_LOCK_SECONDS} 秒")
        return state['count']


def _clear_login_failures(username):
    with _LOGIN_FAILURES_LOCK:
        _LOGIN_FAILURES.pop(_login_key(username), None)

auth_bp = Blueprint('auth', __name__, url_prefix='/auth')


def validate_password_strength(password):
    """统一密码强度校验，返回 (是否通过, 错误信息)。"""
    if not isinstance(password, str) or len(password) < 8:
        return False, '密码长度至少为8个字符'
    if not re.search(r'[a-zA-Z]', password):
        return False, '密码必须包含至少一个字母'
    if not re.search(r'\d', password):
        return False, '密码必须包含至少一个数字'
    if not re.match(r'^[a-zA-Z0-9]+$', password):
        return False, '密码只能包含字母和数字'
    return True, None

# 全局错误处理
@auth_bp.errorhandler(500)
def internal_error(error):
    logger.error(f"Auth 500 error: {error}")
    return jsonify({
        'success': False,
        'error': '服务器内部错误',
        'code': 'INTERNAL_ERROR'
    }), 500

@auth_bp.errorhandler(Exception)
def handle_exception(error):
    # JWT 认证异常应返回 401，而不是被包装成 500
    from flask_jwt_extended.exceptions import JWTExtendedException
    if isinstance(error, JWTExtendedException):
        return jsonify({
            'success': False,
            'error': str(error) or '未提供有效的认证信息',
            'code': 'UNAUTHORIZED'
        }), 401

    # 其他 HTTP 异常（404/405 等）保留原始状态码
    from werkzeug.exceptions import HTTPException
    if isinstance(error, HTTPException):
        return jsonify({
            'success': False,
            'error': error.description,
            'code': (error.name or 'HTTP_ERROR').upper().replace(' ', '_')
        }), error.code or 500

    logger.error(f"Auth unhandled exception: {error}\n{traceback.format_exc()}")
    return jsonify({
        'success': False,
        'error': '服务器内部错误，请稍后重试',
        'code': 'UNHANDLED_ERROR'
    }), 500

# 延迟导入数据库和模型，避免循环导入
def get_db():
    """延迟获取数据库实例，避免循环导入"""
    from enhanced_app import db
    return db

def get_models():
    """延迟获取数据库模型"""
    from enhanced_app import User, UserRole
    return User, UserRole

def get_create_audit_log():
    """延迟获取log函数"""
    from enhanced_app import create_audit_log
    return create_audit_log


def _strip_scope_suffix(items):
    """把 'bug:view@PROJECT' 归一化成 'bug:view'，去重保序。

    前端 hasPerm 按权限码精确比较，带 @scope 会让所有码失配。
    """
    out, seen = [], set()
    for item in items or []:
        if not isinstance(item, str):
            continue
        code = item.split('@', 1)[0].strip()
        if code and code not in seen:
            seen.add(code)
            out.append(code)
    return out


def _effective_permissions(user, position_info):
    """返回该用户在前端可见的权限码全集。

    平台管理员（users.is_super_admin / users.is_admin）直接返回全部权限码，
    否则按职位 grants 展开。避免管理员职位 permissions 为空时前端按钮全隐藏。
    """
    if user and (getattr(user, 'is_super_admin', False) or getattr(user, 'is_admin', False)):
        from models.permissions import get_all_permission_codes
        return sorted(get_all_permission_codes())
    return _parse_position_permissions(position_info)


def _effective_scopes(user, position_info):
    """返回 {权限码: scope}，供前端做范围感知（例如按他人缺陷隐藏编辑入口）。

    平台管理员用 '*' 表示不限制。
    """
    if user and (getattr(user, 'is_super_admin', False) or getattr(user, 'is_admin', False)):
        return {'*': 'ALL'}

    default_scope = (getattr(position_info, 'scope', None) or 'SELF').upper()
    scopes = {}
    try:
        from utils.grants import parse_grants
        for code, scope in parse_grants(getattr(position_info, 'permissions', None), default_scope):
            scopes[code] = scope
    except Exception:
        pass

    try:
        custom = user.get_custom_permissions() if user else {}
    except Exception:
        custom = {}
    for code in custom.get('allowed') or []:
        scopes.setdefault(code, default_scope)
    for code in custom.get('denied') or []:
        scopes.pop(code, None)
    return scopes


def _parse_position_permissions(position_info):
    """安全解析职位权限，兼容 'all'、JSON 数组及历史脏数据。

    返回纯权限码列表（不含 @scope 后缀），供前端做按钮级显隐。
    """
    if not position_info:
        return []

    raw = getattr(position_info, 'permissions', None)
    if not raw:
        return []
    if isinstance(raw, (list, tuple, set)):
        return _strip_scope_suffix(raw)
    if not isinstance(raw, str):
        return []

    value = raw.strip()
    if not value:
        return []
    if value == 'all':
        from models.permissions import get_all_permission_codes
        return sorted(get_all_permission_codes())

    try:
        parsed = json.loads(value)
    except (ValueError, TypeError):
        return []

    if isinstance(parsed, list):
        return _strip_scope_suffix(parsed)
    if isinstance(parsed, dict):
        allowed = parsed.get('allowed') or parsed.get('permissions') or []
        return _strip_scope_suffix(allowed if isinstance(allowed, list) else [])
    return []


# 用户注册
@auth_bp.route('/register', methods=['POST'])
def register():
    data = request.get_json()
    
    # 验证输入
    if not data:
        return jsonify({
            'success': False,
            'error': '请求数据不能为空',
            'code': 'VALIDATION_ERROR'
        }), 400
    
    required_fields = ['username', 'email', 'password']
    for field in required_fields:
        if field not in data or not data[field]:
            return jsonify({
                'success': False,
                'error': f'{field} 字段为必填项',
                'code': 'VALIDATION_ERROR'
            }), 400
    
    # 验证邮箱格式
    email_pattern = r'^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$'
    if not re.match(email_pattern, data['email']):
        return jsonify({
            'success': False,
            'error': '邮箱格式不正确',
            'code': 'VALIDATION_ERROR'
        }), 400
    
    # 验证用户名
    username = data['username']
    if len(username) < 3 or len(username) > 20:
        return jsonify({
            'success': False,
            'error': '用户名长度应在3-20个字符之间',
            'code': 'VALIDATION_ERROR'
        }), 400
    # 验证用户名只包含允许的字符（字母、数字、下划线）
    if not re.match(r'^[a-zA-Z0-9_]+$', username):
        return jsonify({
            'success': False,
            'error': '用户名只能包含字母、数字和下划线',
            'code': 'VALIDATION_ERROR'
        }), 400
    
    # 验证密码强度
    password = data['password']
    ok, pwd_error = validate_password_strength(password)
    if not ok:
        return jsonify({
            'success': False,
            'error': pwd_error,
            'code': 'VALIDATION_ERROR'
        }), 400
    
    # 延迟导入数据库模型和函数
    db = get_db()
    User, UserRole = get_models()
    create_audit_log = get_create_audit_log()
    
    # 在应用上下文中执行数据库操作
    from enhanced_app import app
    with app.app_context():
        # 检查用户名和邮箱是否已存在
        if User.query.filter_by(username=data['username']).first():
            return jsonify({
                'success': False,
                'error': '用户名已存在',
                'code': 'USERNAME_EXISTS'
            }), 400
        
        if User.query.filter_by(email=data['email']).first():
            return jsonify({
                'success': False,
                'error': '邮箱已被注册',
                'code': 'EMAIL_EXISTS'
            }), 400
        
        # 创建新用户
        try:
            # 直接在应用上下文中创建用户对象
            new_user = User()
            new_user.username = data['username']
            new_user.email = data['email']
            
            # salt 必须由服务端生成，禁止接受客户端传入值（避免弱 salt/设计混乱）
            import secrets
            new_user.salt = secrets.token_hex(16)
            
            # 使用User模型的set_password方法设置密码
            new_user.set_password(data['password'])
            
            # 处理角色分配，确保安全性
            # 对于普通注册，无论请求中提供什么角色，都使用默认角色USER
            # 只有管理员用户才能创建其他管理员用户，这需要单独的API
            new_user.role = UserRole.USER.value
            
            new_user.department = data.get('department', '')
            new_user.position = data.get('position', '')
            new_user.phone = data.get('phone', '')
            
            db.session.add(new_user)
            db.session.flush()  # 获取新用户的ID但不提交事务
            
            # 创建log
            create_audit_log(
                user_id=new_user.id,
                action='user_register',
                resource_type='user',
                resource_id=new_user.id,
                details=f'用户注册: {new_user.username}',
                request=request
            )
            
            db.session.commit()

            # 注册成功后直接创建访问令牌 + 刷新令牌，实现自动登录
            access_token = create_access_token(identity=new_user.id)
            refresh_token = create_refresh_token(identity=new_user.id)

            # 获取职位信息
            try:
                position_info = new_user.get_position_info()
                # 身份只看 users 表；职位只提供权限码与数据范围
                is_admin = bool(new_user.is_super_admin or new_user.is_admin)
            except Exception as pos_err:
                logger.warning(f"获取职位信息失败: {pos_err}")
                is_admin = bool(new_user.is_super_admin or new_user.is_admin)

            return jsonify({
                'success': True,
                'message': '注册成功',
                'data': {
                    'access_token': access_token,
                    'refresh_token': refresh_token,
                    'user': {
                        'id': new_user.id,
                        'username': new_user.username,
                        'email': new_user.email,
                        'role': new_user.role.value if hasattr(new_user.role, 'value') else str(new_user.role),
                        'department': new_user.department,
                        'position': new_user.position,
                        'is_super_admin': new_user.is_super_admin,
                        'is_admin': is_admin,
                        # 严格意义上的系统管理员（超级管理员或 is_admin 标记），不含部门经理职位
                        'is_system_admin': bool(new_user.is_super_admin or new_user.is_admin),
                        'phone': new_user.phone,
                        'first_name': new_user.first_name,
                        'last_name': new_user.last_name,
                        'employee_id': new_user.employee_id,
                        'company_phone': new_user.company_phone,
                        'mobile_phone': new_user.mobile_phone,
                        'birthday': to_utc_iso(new_user.birthday) if new_user.birthday else None,
                        'gender': new_user.gender,
                        'work_language': new_user.work_language,
                        'avatar': new_user.avatar,
                        'status': new_user.status or 'online',
                        'created_at': to_utc_iso(new_user.created_at) if new_user.created_at else None,
                    }
                }
            }), 201
        except Exception as e:
            db.session.rollback()
            return jsonify({
                'success': False,
                'error': f'注册失败: {str(e)}',
                'code': 'REGISTRATION_ERROR'
            }), 500

# 用户登录
@auth_bp.route('/login', methods=['POST'])
def login():
    try:
        data = request.get_json(silent=True)

        if not data or 'username' not in data or 'password' not in data:
            return jsonify({
                'success': False,
                'error': '用户名和密码为必填项',
                'code': 'VALIDATION_ERROR'
            }), 400

        username = data.get('username', '').strip() if isinstance(data.get('username'), str) else data.get('username')
        password = data.get('password', '')

        if not username or not password:
            return jsonify({
                'success': False,
                'error': '用户名和密码为必填项',
                'code': 'VALIDATION_ERROR'
            }), 400

        # 暴力破解防护：检查是否处于锁定状态
        remaining = _is_login_locked(username)
        if remaining:
            return jsonify({
                'success': False,
                'error': '登录失败次数过多，请稍后再试',
                'code': 'ACCOUNT_LOCKED',
                'retry_after': remaining
            }), 429

        # 延迟导入数据库模型和函数
        from enhanced_app import app
        db = get_db()
        User, UserRole = get_models()
        create_audit_log = get_create_audit_log()

        with app.app_context():
            session = db.session
            # 查找用户
            user = session.query(User).filter_by(username=username).first()

            if not user:
                _record_login_failure(username)
                return jsonify({
                    'success': False,
                    'error': '用户名或密码错误',
                    'code': 'AUTHENTICATION_ERROR'
                }), 401

            # 禁用账号禁止登录（is_active=False 的账号不可获取 token）
            if not getattr(user, 'is_active', True):
                return jsonify({
                    'success': False,
                    'error': '账号已被禁用，请联系管理员',
                    'code': 'ACCOUNT_DISABLED'
                }), 403

            # 验证密码
            if not user.check_password(password):
                _record_login_failure(username)
                return jsonify({
                    'success': False,
                    'error': '用户名或密码错误',
                    'code': 'AUTHENTICATION_ERROR'
                }), 401

            # 登录成功，清除失败计数
            _clear_login_failures(username)

            # 更新用户的last_login时间和状态为在线
            try:
                user.last_login = now_china().replace(tzinfo=None)
                user.status = 'online'
                user.last_activity = now_china().replace(tzinfo=None)
            except Exception as field_err:
                logger.warning(f"更新用户状态字段失败（忽略继续）: {field_err}")

            # 创建访问令牌 + 刷新令牌
            access_token = create_access_token(identity=user.id)
            refresh_token = create_refresh_token(identity=user.id)

            # 创建审计日志（审计失败不阻断登录，但明确记录）
            audit_result = create_audit_log(
                user_id=user.id,
                action='user_login',
                resource_type='user',
                resource_id=user.id,
                details=f'用户登录: {user.username}',
                request=request
            )
            if audit_result is None:
                logger.error(f"登录审计日志写入失败: user_id={user.id}")

            # 提交所有更改
            try:
                db.session.commit()
            except Exception as commit_err:
                logger.error(f"提交登录事务失败: {commit_err}")
                db.session.rollback()
                return jsonify({
                    'success': False,
                    'error': '登录状态保存失败，请重试',
                    'code': 'COMMIT_ERROR'
                }), 500

            # 获取职位信息
            try:
                position_info = user.get_position_info()
                # 身份只看 users 表；职位只提供权限码与数据范围
                is_admin = bool(user.is_super_admin or user.is_admin)
            except Exception as pos_err:
                logger.warning(f"获取职位信息失败: {pos_err}")
                position_info = None
                is_admin = bool(user.is_super_admin or user.is_admin)

            # 返回用户信息和令牌
            return jsonify({
                'success': True,
                'message': '登录成功',
                'data': {
                    'access_token': access_token,
                    'refresh_token': refresh_token,
                    'user': {
                        'id': user.id,
                        'username': user.username,
                        'email': user.email,
                        'role': user.role.value if hasattr(user.role, 'value') else str(user.role),
                        'department': user.department,
                        'position': user.position,
                        'is_super_admin': user.is_super_admin,
                        'is_admin': is_admin,
                        # 严格意义上的系统管理员（超级管理员或 is_admin 标记），不含部门经理职位
                        'is_system_admin': bool(user.is_super_admin or user.is_admin),
                        'phone': user.phone,
                        'first_name': user.first_name,
                        'last_name': user.last_name,
                        'employee_id': user.employee_id,
                        'company_phone': user.company_phone,
                        'mobile_phone': user.mobile_phone,
                        'birthday': to_utc_iso(user.birthday) if user.birthday else None,
                        'gender': user.gender,
                        'work_language': user.work_language,
                        'avatar': user.avatar,
                        'status': user.status or 'online',
                        'created_at': to_utc_iso(user.created_at) if user.created_at else None,
                        'updated_at': to_utc_iso(user.updated_at) if user.updated_at else None,
                        'last_login': to_utc_iso(user.last_login) if user.last_login else None,
                        'accessible_modules': user.get_accessible_modules(),
                        'custom_permissions': user.get_custom_permissions(),
                        'must_change_password': getattr(user, 'must_change_password', False) or False
                    }
                }
            }), 200
    except Exception as e:
        logger.error(f"登录异常: {e}\n{traceback.format_exc()}")
        return jsonify({
            'success': False,
            'error': f'登录失败: {str(e)}',
            'code': 'INTERNAL_ERROR'
        }), 500

# 获取当前用户信息
@auth_bp.route('/me', methods=['GET'])
@jwt_required()
def get_current_user():
    # 延迟导入数据库模型
    User, UserRole = get_models()
    
    current_user_id = get_jwt_identity()
    
    # 在应用上下文中查找用户
    from enhanced_app import app
    with app.app_context():
        user = User.query.get(current_user_id)
        if not user:
            return jsonify({
                'success': False,
                'error': '用户不存在',
                'code': 'USER_NOT_FOUND'
            }), 404
        
        # 获取职位信息
        position_info = user.get_position_info()
        # 身份只看 users 表；职位只提供权限码与数据范围
        is_admin = bool(user.is_super_admin or user.is_admin)

        return jsonify({
            'success': True,
            'message': '获取用户信息成功',
            'data': {
                'user': {
                    'id': user.id,
                    'username': user.username,
                    'email': user.email,
                    'role': user.role,  # 现在role是字符串，直接返回
                    'department': user.department,
                    'position': user.position,
                    'is_super_admin': user.is_super_admin,
                    'is_admin': is_admin,
                    # 严格意义上的系统管理员（超级管理员或 is_admin 标记），不含部门经理职位
                    'is_system_admin': bool(user.is_super_admin or user.is_admin),
                    'phone': user.phone,  # 保留原字段，用于向后兼容
                    'first_name': user.first_name,
                    'last_name': user.last_name,
                    'employee_id': user.employee_id,
                    'company_phone': user.company_phone,
                    'mobile_phone': user.mobile_phone,
                    'birthday': to_utc_iso(user.birthday) if user.birthday else None,
                    'gender': user.gender,
                    'work_language': user.work_language,
                    'avatar': user.avatar,
                    'status': user.status or 'online',
                    'created_at': to_utc_iso(user.created_at) if user.created_at else None,
                    'updated_at': to_utc_iso(user.updated_at) if user.updated_at else None,
                    'last_login': to_utc_iso(user.last_login) if user.last_login else None,
                    'accessible_modules': user.get_accessible_modules(),
                    'custom_permissions': user.get_custom_permissions(),
                    'position_permissions': _effective_permissions(user, position_info),
                    'permission_scopes': _effective_scopes(user, position_info),
                    'must_change_password': getattr(user, 'must_change_password', False) or False
                }
            }
        }), 200


@auth_bp.route('/refresh', methods=['POST'])
@jwt_required(refresh=True)
def refresh_access_token():
    """用 refresh token 换取新的 access token（无感续期）。"""
    try:
        current_user_id = get_jwt_identity()
        db = get_db()
        User, UserRole = get_models()

        user = db.session.query(User).get(int(current_user_id))

        if not user:
            return jsonify({'success': False, 'error': '用户不存在', 'code': 'USER_NOT_FOUND'}), 404
        if not getattr(user, 'is_active', True):
            return jsonify({'success': False, 'error': '账号已被禁用', 'code': 'ACCOUNT_DISABLED'}), 403
        if getattr(user, 'must_change_password', False):
            return jsonify({'success': False, 'error': '请先修改初始密码', 'code': 'MUST_CHANGE_PASSWORD'}), 403

        new_access_token = create_access_token(identity=user.id)
        return jsonify({
            'success': True,
            'access_token': new_access_token,
            'expires_in': 7200
        }), 200
    except Exception as e:
        logger.error(f"刷新令牌失败: {e}\n{traceback.format_exc()}")
        return jsonify({'success': False, 'error': '刷新令牌失败', 'code': 'INTERNAL_ERROR'}), 500


# 更新个人资料
@auth_bp.route('/me', methods=['PUT'])
@jwt_required()
def update_profile():
    import logging
    logger = logging.getLogger(__name__)
    logger.info("=== update_profile 函数开始执行 ===")
    
    try:
        current_user_id = get_jwt_identity()
        logger.info(f"当前用户ID: {current_user_id}")
    except Exception as e:
        logger.error(f"获取JWT identity失败: {str(e)}")
        return jsonify({'error': f'认证失败: {str(e)}'}), 401
    
    try:
        data = request.get_json()
        logger.info(f"update_profile接收到的数据: {data}")
        logger.info(f"Content-Type: {request.content_type}")
    except Exception as e:
        logger.error(f"解析JSON数据失败: {str(e)}")
        return jsonify({'error': '请求数据格式错误'}), 400

    if not data:
        logger.error("接收到的数据为空")
        return jsonify({'error': '请求数据不能为空'}), 400
    
    # 记录所有接收到的数据
    logger.info(f"update_profile接收到的完整数据: {data}")
    logger.info(f"数据类型: {type(data)}")
    for key, value in data.items():
        logger.info(f"  字段: {key}, 值: {value}, 类型: {type(value)}")
    
    # 在应用上下文中执行数据库操作
    from enhanced_app import app
    with app.app_context():
        try:
            db = get_db()
            User, UserRole = get_models()
            create_audit_log = get_create_audit_log()
        except Exception as e:
            logger.error(f"获取数据库连接失败: {str(e)}")
            return jsonify({'error': '服务器配置错误'}), 500
        
        try:
            user = User.query.get(current_user_id)
            if not user:
                return jsonify({'error': '用户不存在'}), 404
        except Exception as e:
            logger.error(f"查询用户失败: {str(e)}")
            return jsonify({'error': '数据库查询失败'}), 500
        
        # 更新用户信息
        if 'email' in data and data['email'] and data['email'] != '':
            # 验证邮箱格式
            email_pattern = r'^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$'
            if not re.match(email_pattern, data['email']):
                logger.error(f"邮箱格式验证失败: {data['email']}")
                return jsonify({'error': '邮箱格式不正确'}), 400
        
            # 检查邮箱是否已被其他用户使用
            try:
                existing_user = User.query.filter_by(email=data['email']).first()
                if existing_user and existing_user.id != current_user_id:
                    logger.error(f"邮箱已被其他用户使用: {data['email']}")
                    return jsonify({'error': '邮箱已被其他用户使用'}), 400
            except Exception as e:
                logger.error(f"查询邮箱失败: {str(e)}")
                return jsonify({'error': '数据库查询失败'}), 500
            
            user.email = data['email']
        
        # 更新其他非敏感信息
        updatable_fields = [
            'department', 'position', 'phone',  # 保留原字段，用于向后兼容
            'first_name', 'last_name', 'employee_id', 
            'company_phone', 'mobile_phone', 'birthday', 
            'gender', 'work_language', 'avatar'
        ]

        for field in updatable_fields:
            if field in data:
                logger.info(f"处理字段: {field}, 值: {data[field]}, 类型: {type(data[field])}")
                # 处理日期字段特殊情况
                if field == 'birthday':
                    if data[field] is None or data[field] == '' or data[field] == 'null':
                        user.birthday = None
                        logger.info(f"将birthday设置为None")
                    else:
                        from datetime import datetime
                        try:
                            if isinstance(data[field], str):
                                # 支持多种日期格式
                                if 'T' in data[field]:
                                    # ISO format with time
                                    user.birthday = parse_iso_date(data[field])
                                elif '/' in data[field]:
                                    # YYYY/MM/DD format
                                    user.birthday = datetime.strptime(data[field], '%Y/%m/%d')
                                else:
                                    # YYYY-MM-DD format
                                    user.birthday = datetime.strptime(data[field], '%Y-%m-%d')
                            else:
                                user.birthday = data[field]
                            logger.info(f"成功解析 birthday: {user.birthday}")
                        except ValueError as e:
                            logger.error(f"生日格式解析失败：{data[field]}, 错误：{str(e)}")
                            return jsonify({'error': '生日格式不正确，应为 YYYY-MM-DD 或 YYYY/MM/DD'}), 400
                        except Exception as e:
                            logger.error(f"生日解析异常：{str(e)}")
                            return jsonify({'error': f'生日格式不正确：{str(e)}'}), 400
                elif data[field] is not None and data[field] != '':
                    try:
                        setattr(user, field, data[field])
                        logger.info(f"成功设置字段 {field} = {data[field]}")
                    except Exception as e:
                        logger.error(f"设置字段 {field} 失败: {str(e)}, 类型: {type(data[field])}")
                        return jsonify({'error': f'更新字段 {field} 失败: {str(e)}'}), 500
                else:
                    # 设置为空值
                    try:
                        setattr(user, field, None)
                        logger.info(f"成功设置字段 {field} = None")
                    except Exception as e:
                        logger.error(f"设置字段 {field} 为None失败: {str(e)}")
        
        try:
            logger.info("准备提交数据库更改...")
            db.session.commit()
            logger.info("数据库提交成功")
            
            logger.info("准备返回成功响应")
            return jsonify({
            'message': '个人资料更新成功',
            'user': {
                'id': user.id,
                'username': user.username,
                'email': user.email,
                'role': user.role,  # 现在role是字符串，直接返回
                'department': user.department,
                'position': user.position,
                'phone': user.phone,  # 保留原字段，用于向后兼容
                'first_name': user.first_name,
                'last_name': user.last_name,
                'employee_id': user.employee_id,
                'company_phone': user.company_phone,
                'mobile_phone': user.mobile_phone,
                'birthday': to_utc_iso(user.birthday) if user.birthday else None,
                'gender': user.gender,
                'work_language': user.work_language,
                'avatar': user.avatar,
                'created_at': to_utc_iso(user.created_at) if user.created_at else None,
                'updated_at': to_utc_iso(user.updated_at) if user.updated_at else None,
                'last_login': to_utc_iso(user.last_login) if user.last_login else None
            }
        }), 200
        except Exception as e:
            db.session.rollback()
            logger.error(f"更新个人资料时发生异常: {str(e)}", exc_info=True)
            return jsonify({'error': f'更新失败: {str(e)}'}), 500

# 修改密码
@auth_bp.route('/change-password', methods=['PUT'])
@jwt_required()
def change_password():
    """修改当前登录用户的密码"""
    User, UserRole = get_models()
    db = get_db()
    current_user_id = get_jwt_identity()

    data = request.get_json(silent=True) or {}
    current_password = data.get('current_password') or data.get('old_password')
    new_password = data.get('new_password')

    if not current_password or not new_password:
        return jsonify({
            'success': False,
            'error': '当前密码和新密码为必填项',
            'code': 'VALIDATION_ERROR'
        }), 400

    ok, pwd_error = validate_password_strength(new_password)
    if not ok:
        return jsonify({
            'success': False,
            'error': f'新密码不符合要求：{pwd_error}',
            'code': 'VALIDATION_ERROR'
        }), 400

    user = User.query.get(int(current_user_id))
    if not user:
        return jsonify({'success': False, 'error': '用户不存在', 'code': 'USER_NOT_FOUND'}), 404

    if not user.check_password(current_password):
        return jsonify({
            'success': False,
            'error': '当前密码不正确',
            'code': 'AUTHENTICATION_ERROR'
        }), 400

    try:
        user.set_password(new_password)
        # 密码修改成功后，清除强制修改标记
        try:
            user.must_change_password = False
        except Exception:
            pass  # 兼容未迁移的数据库
        db.session.commit()

        try:
            create_audit_log = get_create_audit_log()
            audit_result = create_audit_log(
                user_id=user.id,
                action='change_password',
                resource_type='user',
                resource_id=user.id,
                details='用户修改密码',
                request=request
            )
            if audit_result is None:
                logger.error(f"修改密码审计日志写入失败: user_id={user.id}")
        except Exception as log_err:
            logger.error(f"创建审计日志异常: {log_err}")

        return jsonify({'success': True, 'message': '密码修改成功'}), 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"修改密码失败: {str(e)}\n{traceback.format_exc()}")
        return jsonify({'success': False, 'error': '修改密码失败', 'code': 'INTERNAL_ERROR'}), 500

# 用户登出
@auth_bp.route('/logout', methods=['POST'])
@jwt_required()
def logout():
    User, UserRole = get_models()
    db = get_db()
    current_user_id = get_jwt_identity()

    from enhanced_app import app
    with app.app_context():
        user = User.query.get(current_user_id)
        if user:
            user.status = 'offline'
            db.session.commit()

    # 将当前 access token 与 refresh token 一并加入黑名单，防止登出后继续被使用
    try:
        from config.extensions import revoke_token
        jwt_claims = get_jwt()
        revoke_token(jwt_claims.get('jti'), jwt_claims.get('exp'))
        # 前端登出时携带 refresh_token，同步吊销
        refresh_token = (request.get_json(silent=True) or {}).get('refresh_token')
        if not refresh_token:
            refresh_token = request.headers.get('X-Refresh-Token')
        if refresh_token:
            try:
                refresh_claims = decode_token(refresh_token)
                revoke_token(refresh_claims.get('jti'), refresh_claims.get('exp'))
            except Exception:
                pass
    except Exception:
        pass

    return jsonify({'success': True, 'message': '登出成功'}), 200