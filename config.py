# -*- coding: utf-8 -*-
"""应用配置"""
import os

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

# 加载同目录下的 .env 文件（若存在），把里面的键值注入环境变量。
# 这样部署时把配置写在 .env 即可，无需在启动命令里逐个 export。
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(BASE_DIR, '.env'))
except ImportError:
    # 未安装 python-dotenv 时跳过（本地开发可直接用系统环境变量）
    pass


class Config:
    """基础配置"""
    # SQLite 数据库路径
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        'DATABASE_URL',
        f'sqlite:///{os.path.join(BASE_DIR, "data", "api_counter.db")}'
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # 外部调用默认超时（秒）
    EXTERNAL_CALL_TIMEOUT = int(os.environ.get('EXTERNAL_CALL_TIMEOUT', '10'))

    # 日志级别
    LOG_LEVEL = os.environ.get('LOG_LEVEL', 'INFO')

    # 运行环境：development / production
    ENV = os.environ.get('APP_ENV', 'development')

    # Session 密钥
    # 生产环境（APP_ENV=production）必须通过环境变量 SECRET_KEY 设置一个随机值，
    # 否则用默认值会导致 Session 可被伪造。开发环境允许用默认值方便调试。
    _default_secret = 'api-counter-secret-key-change-in-prod'
    SECRET_KEY = os.environ.get('SECRET_KEY', _default_secret)
    if ENV == 'production' and SECRET_KEY == _default_secret:
        raise RuntimeError(
            '生产环境（APP_ENV=production）必须设置环境变量 SECRET_KEY！'
            '可用命令生成：python -c "import secrets;print(secrets.token_hex(32))"'
        )

    # Session Cookie 安全设置
    # 生产建议走 HTTPS，此时 SESSION_COOKIE_SECURE=True 让 Cookie 只在 HTTPS 下传输。
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    SESSION_COOKIE_SECURE = os.environ.get('SESSION_COOKIE_SECURE', 'false').lower() == 'true'

    # Session 有效期（秒），默认2小时
    PERMANENT_SESSION_LIFETIME = int(os.environ.get('SESSION_LIFETIME', '7200'))
