"""
Flask扩展初始化模块
集中管理所有Flask扩展的初始化
"""
from flask import jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_jwt_extended import JWTManager
from flask_cors import CORS

# 初始化扩展（不绑定到应用）
db = SQLAlchemy()
jwt = JWTManager()
cors = CORS()

# 已撤销 token 的 jti：持久化到本地文件，避免重启/多进程后登出失效
import json
import os
import time
import threading

_REVOKED_LOCK = threading.Lock()
_REVOKED_FILE = os.path.abspath(os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    'instance', 'revoked_tokens.json'
))


def _load_revoked_tokens():
    try:
        with open(_REVOKED_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        pass
    return {}


def _save_revoked_tokens(data):
    os.makedirs(os.path.dirname(_REVOKED_FILE), exist_ok=True)
    with open(_REVOKED_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f)
    try:
        os.chmod(_REVOKED_FILE, 0o600)
    except OSError:
        pass


def revoke_token(jti, expires_at=None):
    """将 token 标记为已撤销；expires_at 为 Unix 时间戳。"""
    if not jti:
        return
    try:
        expiry = float(expires_at) if expires_at else time.time() + 7 * 24 * 3600
    except (TypeError, ValueError):
        expiry = time.time() + 7 * 24 * 3600
    with _REVOKED_LOCK:
        data = _load_revoked_tokens()
        data[str(jti)] = expiry
        _save_revoked_tokens(data)


def is_token_revoked(jti):
    jti = str(jti)
    with _REVOKED_LOCK:
        data = _load_revoked_tokens()
        expiry = data.get(jti)
        if expiry is None:
            return False
        try:
            if float(expiry) < time.time():
                data.pop(jti, None)
                _save_revoked_tokens(data)
                return False
        except (TypeError, ValueError):
            data.pop(jti, None)
            _save_revoked_tokens(data)
            return False
        return True


def init_extensions(app):
    """
    初始化所有Flask扩展

    Args:
        app: Flask应用实例
    """
    # 初始化数据库
    db.init_app(app)

    # 初始化JWT
    jwt.init_app(app)

    # 注册JWT异常处理回调，确保未授权/过期/无效的token都返回401 + JSON，
    # 而不是让异常向上层抛出（会导致 flask_restful 返回空响应体的 500）
    @jwt.unauthorized_loader
    def _unauthorized_callback(reason):
        return jsonify({
            'success': False,
            'error': '未授权访问，请先登录',
            'message': reason,
            'code': 'AUTHENTICATION_ERROR'
        }), 401

    @jwt.invalid_token_loader
    def _invalid_token_callback(reason):
        return jsonify({
            'success': False,
            'error': '无效的认证凭据',
            'message': reason,
            'code': 'AUTHENTICATION_ERROR'
        }), 401

    @jwt.token_in_blocklist_loader
    def _check_if_token_revoked(jwt_header, jwt_data):
        return is_token_revoked(jwt_data.get('jti'))

    @jwt.revoked_token_loader
    def _revoked_token_callback(jwt_header, jwt_data):
        return jsonify({
            'success': False,
            'error': '令牌已被撤销，请重新登录',
            'code': 'AUTHENTICATION_ERROR'
        }), 401

    @jwt.expired_token_loader
    def _expired_token_callback(jwt_header, jwt_data):
        # 独立错误码：前端据此尝试用 refresh token 无感续期
        return jsonify({
            'success': False,
            'error': '登录已过期，请重新登录',
            'code': 'TOKEN_EXPIRED'
        }), 401

    # 初始化CORS：未配置白名单时默认拒绝跨域，禁止通配符回显
    cors.init_app(app, resources={
        r"/api/*": {
            "origins": app.config.get('CORS_ORIGINS', []),
            "methods": app.config.get('CORS_METHODS', ["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"]),
            "allow_headers": app.config.get('CORS_ALLOW_HEADERS', ["Content-Type", "Authorization"]),
            "supports_credentials": False,
            "max_age": app.config.get('CORS_MAX_AGE', 86400),
            "send_wildcard": False,
            "automatic_options": True
        },
        r"/auth/*": {
            "origins": app.config.get('CORS_ORIGINS', []),
            "methods": ["GET", "POST", "OPTIONS"],
            "allow_headers": app.config.get('CORS_ALLOW_HEADERS', ["Content-Type", "Authorization"]),
            "supports_credentials": False,
            "max_age": app.config.get('CORS_MAX_AGE', 86400),
            "send_wildcard": False
        },
        r"/uploads/*": {
            "origins": app.config.get('CORS_ORIGINS', []),
            "methods": ["GET", "POST", "OPTIONS"],
            "allow_headers": app.config.get('CORS_ALLOW_HEADERS', ["Content-Type", "Authorization"]),
            "supports_credentials": False,
            "max_age": app.config.get('CORS_MAX_AGE', 86400),
            "send_wildcard": False
        }
    })


def get_db_instance():
    """
    获取全局数据库实例
    
    Returns:
        SQLAlchemy: 数据库实例
    """
    return db
