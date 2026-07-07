# -*- coding: utf-8 -*-
"""认证模块 - 登录、登出、会话校验"""
from functools import wraps
from flask import Blueprint, request, jsonify, session
from werkzeug.security import generate_password_hash, check_password_hash

from app import db
from app.models import Admin

auth_bp = Blueprint('auth', __name__)


def login_required(f):
    """
    登录校验装饰器。
    未登录返回 401。
    """
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get('username'):
            return jsonify({'error': '未登录或会话已过期'}), 401
        return f(*args, **kwargs)
    return decorated


@auth_bp.route('/login', methods=['POST'])
def login():
    """
    登录

    请求体: {"username": "admin", "password": "admin123"}
    """
    data = request.get_json()
    if not data:
        return jsonify({'error': '请求体不能为空'}), 400

    username = data.get('username')
    password = data.get('password')
    if not username or not password:
        return jsonify({'error': '用户名和密码不能为空'}), 400

    admin = Admin.query.filter_by(username=username).first()
    if not admin or not check_password_hash(admin.password_hash, password):
        return jsonify({'error': '用户名或密码错误'}), 401

    session['username'] = username
    return jsonify({'success': True, 'username': username})


@auth_bp.route('/logout', methods=['POST'])
def logout():
    """登出"""
    session.clear()
    return jsonify({'success': True})


@auth_bp.route('/me', methods=['GET'])
def me():
    """查询当前登录用户"""
    username = session.get('username')
    if not username:
        return jsonify({'error': '未登录'}), 401
    return jsonify({'username': username})


@auth_bp.route('/change-password', methods=['POST'])
@login_required
def change_password():
    """
    修改密码

    请求体: {"old_password": "xxx", "new_password": "yyy"}
    """
    data = request.get_json()
    if not data:
        return jsonify({'error': '请求体不能为空'}), 400

    old_pwd = data.get('old_password')
    new_pwd = data.get('new_password')
    if not old_pwd or not new_pwd:
        return jsonify({'error': '旧密码和新密码不能为空'}), 400
    if len(new_pwd) < 6:
        return jsonify({'error': '新密码长度不能少于6位'}), 400

    admin = Admin.query.filter_by(username=session['username']).first()
    if not check_password_hash(admin.password_hash, old_pwd):
        return jsonify({'error': '旧密码错误'}), 400

    admin.password_hash = generate_password_hash(new_pwd)
    db.session.commit()
    return jsonify({'success': True})


def init_default_admin():
    """
    初始化默认管理员。
    初始密码优先取环境变量 ADMIN_PASSWORD，未设置时用 admin123（仅限本地开发）。
    生产环境务必设置 ADMIN_PASSWORD，或首次登录后立即改密码。
    """
    import os
    if not Admin.query.filter_by(username='admin').first():
        init_pwd = os.environ.get('ADMIN_PASSWORD', 'admin123')
        admin = Admin(
            username='admin',
            password_hash=generate_password_hash(init_pwd)
        )
        db.session.add(admin)
        db.session.commit()
