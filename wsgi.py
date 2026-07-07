# -*- coding: utf-8 -*-
"""
WSGI 生产入口，供 gunicorn 使用。

启动命令（推荐）：
    gunicorn -c gunicorn_conf.py wsgi:app

或手动指定：
    gunicorn -w 4 --threads 8 -b 0.0.0.0:5001 wsgi:app
"""
from app import create_app

app = create_app()
