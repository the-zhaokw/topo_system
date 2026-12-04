"""
应用配置模块
集中管理所有应用配置项
"""
import os
import secrets
from datetime import timedelta


def _secret_from_env(name, min_length=32):
    """从环境变量读取密钥；未配置时生成随机密钥（进程重启后失效，避免硬编码弱密钥）。"""
    value = os.environ.get(name)
    if value and len(value) >= min_length:
        return value
    return secrets.token_urlsafe(48)


class Config:
    """应用配置类"""
    
    # 基础配置
    SECRET_KEY = _secret_from_env('SECRET_KEY')
    
    # 数据库配置
    _db_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'instance', 'topo_system.db')
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL', f'sqlite:///{_db_path}')
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    
    # JWT配置（禁止硬编码默认密钥，避免攻击者伪造任意用户 token）
    JWT_SECRET_KEY = _secret_from_env('JWT_SECRET_KEY')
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
    
    # CORS配置：默认仅允许本地开发来源，生产通过 CORS_ORIGINS 环境变量配置
    CORS_ORIGINS = os.environ.get('CORS_ORIGINS', 'http://localhost:3333,http://localhost:5173,http://127.0.0.1:3333,http://127.0.0.1:5173').split(',')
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
