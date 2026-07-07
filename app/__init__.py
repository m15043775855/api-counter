# -*- coding: utf-8 -*-
"""Flask 应用工厂"""
from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_compress import Compress
import os
import logging

db = SQLAlchemy()
# 响应压缩（gzip/br），按需压缩 JSON 等文本响应，减少带宽占用
compress = Compress()


def create_app():
    """创建并配置 Flask 应用"""
    app = Flask(__name__, static_folder='../static', static_url_path='')
    app.config.from_object('config.Config')

    # 让 JSON 响应直接输出 UTF-8 中文，不转义成 \uXXXX
    # Flask 2.3+ 用 app.json.ensure_ascii；旧版用 JSON_AS_ASCII
    try:
        app.json.ensure_ascii = False
    except AttributeError:
        app.config['JSON_AS_ASCII'] = False

    # 确保数据目录存在
    data_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'data')
    os.makedirs(data_dir, exist_ok=True)

    # 初始化数据库
    db.init_app(app)

    # 启用响应压缩（客户端请求头带 Accept-Encoding: gzip/br 时才压缩，兼容不支持的客户端）
    # 只压缩 JSON / 文本类响应，且超过一定大小才压（小响应压缩反而不划算）
    app.config.setdefault('COMPRESS_MIMETYPES', [
        'application/json',
        'text/html', 'text/css', 'text/plain',
        'application/javascript', 'text/javascript'
    ])
    app.config.setdefault('COMPRESS_LEVEL', 6)        # gzip 压缩级别 1~9，6 是速度/压缩比的平衡点
    app.config.setdefault('COMPRESS_MIN_SIZE', 500)   # 小于 500 字节不压缩
    compress.init_app(app)

    # 配置日志
    logging.basicConfig(
        level=getattr(logging, app.config.get('LOG_LEVEL', 'INFO')),
        format='%(asctime)s [%(levelname)s] %(name)s: %(message)s'
    )

    # 注册蓝图
    from app.routes import api_bp
    from app.auth import auth_bp
    app.register_blueprint(api_bp, url_prefix='/api')
    app.register_blueprint(auth_bp, url_prefix='/api/auth')

    # 首页跳转到管理界面
    @app.route('/')
    def index():
        return app.send_static_file('index.html')

    # 创建数据库表
    with app.app_context():
        from app import models  # noqa
        db.create_all()

        # 初始化默认管理员
        from app.auth import init_default_admin
        init_default_admin()

        # 启动时从数据库恢复配额数据
        from app.counter import QuotaCounter, ConcurrencyLimiter
        QuotaCounter.load_from_db()
        # 加载各 Key 的并发限制
        ConcurrencyLimiter.load_limits()

        # 启动时清理超过30天的调用统计记录
        try:
            from app.models import DailyStat
            removed = DailyStat.cleanup_old()
            if removed:
                logging.getLogger(__name__).info("启动清理过期调用记录，共删除 %d 条", removed)
        except Exception as e:
            logging.getLogger(__name__).error("清理过期调用记录失败: %s", str(e))

    return app
