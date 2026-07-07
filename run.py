# -*- coding: utf-8 -*-
"""启动入口（开发用）"""
from app import create_app

app = create_app()

if __name__ == '__main__':
    # threaded=True 开启多线程，支持并发请求
    # 生产环境请用 gunicorn（见 README），并发能力更强
    app.run(host='0.0.0.0', port=5001, debug=True, threaded=True)
