"""
应用配置模块
集中管理所有应用配置项
"""
import os
import secrets
from datetime import timedelta


def get_or_create_secret(name, min_length=32):
    """优先读取环境变量；否则使用 instance 目录下的持久化密钥文件。

    环境变量 > 持久化文件 > 首次生成的随机密钥。
    这样既避免硬编码弱密钥，又不会因为进程重启导致已签发的 JWT 全部失效。
    """
    value = os.environ.get(name)
    if value and len(value) >= min_length:
        return value

    instance_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'instance'))
    secret_path = os.path.join(instance_dir, f'.{name.lower()}.key')
    try:
        os.makedirs(instance_dir, exist_ok=True)
        if os.path.exists(secret_path):
            with open(secret_path, 'r', encoding='utf-8') as f:
                stored = f.read().strip()
            if len(stored) >= min_length:
                return stored

        secret = secrets.token_urlsafe(48)
        with open(secret_path, 'w', encoding='utf-8') as f:
            f.write(secret)
        try:
            os.chmod(secret_path, 0o600)
        except OSError:
            pass
        return secret
    except OSError:
        return secrets.token_urlsafe(48)


class Config:
    """应用配置类"""
    
    # 基础配置
    SECRET_KEY = get_or_create_secret('SECRET_KEY')
    
    # 数据库配置
    _db_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'instance', 'topo_system.db')
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL', f'sqlite:///{_db_path}')
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    
    # JWT配置（禁止硬编码默认密钥，避免攻击者伪造任意用户 token）
    JWT_SECRET_KEY = get_or_create_secret('JWT_SECRET_KEY')
    # access token 缩短为 2 小时，配合 refresh token（7 天）无感续期
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(hours=2)
    JWT_REFRESH_TOKEN_EXPIRES = timedelta(days=7)
    JWT_TOKEN_LOCATION = ['headers']
    JWT_HEADER_NAME = 'Authorization'
    JWT_HEADER_TYPE = 'Bearer'
    
    # 文件上传配置
    UPLOAD_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'uploads')
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16MB
    
    # JSON配置
    JSON_SORT_KEYS = False
    
    # CORS配置：默认允许本地开发来源与单端口托管本身（5000），生产通过 CORS_ORIGINS 环境变量配置
    CORS_ORIGINS = os.environ.get(
        'CORS_ORIGINS',
        'http://localhost:3333,http://localhost:5173,http://127.0.0.1:3333,http://127.0.0.1:5173,'
        'http://localhost:5000,http://127.0.0.1:5000'
    ).split(',')
    CORS_METHODS = ["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"]
    CORS_ALLOW_HEADERS = ["Content-Type", "Authorization", "X-Requested-With", "Accept", "Origin"]
    CORS_MAX_AGE = 86400


class DevelopmentConfig(Config):
    """开发环境配置"""
    DEBUG = True
    

class ProductionConfig(Config):
    """生产环境配置"""
    DEBUG = False
    # 生产环境必须显式配置允许的来源，禁止默认通配符
    CORS_ORIGINS = [o.strip() for o in os.environ.get('CORS_ORIGINS', '').split(',') if o.strip()]


class TestingConfig(Config):
    """测试环境配置"""
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'


# 配置映射
config_by_name = {
    'development': DevelopmentConfig,
    'production': ProductionConfig,
    'testing': TestingConfig,
    'default': DevelopmentConfig
}
