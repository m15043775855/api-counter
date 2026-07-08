# -*- coding: utf-8 -*-
"""数据模型"""
import json
import uuid
from datetime import datetime
from app import db


class Admin(db.Model):
    """后台管理员账号"""
    __tablename__ = 'admin'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    username = db.Column(db.String(50), nullable=False, unique=True, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class ApiEndpoint(db.Model):
    """
    接口定义表 - 后台可维护的接口资源。

    params 字段存储参数定义（JSON数组），每个参数格式：
      {
        "name": "参数名",
        "location": "query" | "body" | "header",   # 参数位置
        "source": "fixed" | "dynamic",               # 固定值 或 客户传入
        "value": "固定值（source=fixed时使用）",
        "required": true/false                        # 客户是否必传（source=dynamic时）
      }
    """
    __tablename__ = 'api_endpoint'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    name = db.Column(db.String(100), nullable=False, unique=True)
    url = db.Column(db.String(500), nullable=False)
    method = db.Column(db.String(10), nullable=False, default='GET')
    description = db.Column(db.String(255), nullable=True)
    # 参数定义（JSON字符串）
    params = db.Column(db.Text, nullable=True)
    # 超时时间（秒），0 或 null 表示用全局默认
    timeout = db.Column(db.Integer, nullable=True)
    # 需要从响应中删除的字段（JSON数组，支持点号嵌套如 a.b），保护敏感信息不返回给客户
    strip_fields = db.Column(db.Text, nullable=True)
    # 字段重命名映射（JSON对象），把第三方返回的字段名替换成自定义名称
    # 格式: {"第三方原字段名": "自定义新字段名", ...}
    # 深度遍历响应，所有层级中匹配到的字段名都会被替换
    rename_fields = db.Column(db.Text, nullable=True)
    # 成功判断规则（JSON字符串）
    # {
    #   "require_json": true/false,   # 是否要求响应必须是合法JSON，否则不算成功
    #   "field": "code",              # 要检查的JSON字段（可选，支持点号嵌套 a.b.c）
    #   "op": "eq"|"ne"|"in",         # 比较方式
    #   "expect": 200                 # 期望值（in 时为数组）
    # }
    # 为空则只看 HTTP 2xx
    success_rule = db.Column(db.Text, nullable=True)
    # 查询第三方接口剩余数量的 URL（管理端点击「查询数量」时请求此地址并返回其 JSON）
    quota_query_url = db.Column(db.String(500), nullable=True)
    enabled = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    def get_params(self):
        """解析参数定义为 list"""
        if not self.params:
            return []
        try:
            return json.loads(self.params)
        except (ValueError, TypeError):
            return []

    def get_success_rule(self):
        """解析成功判断规则为 dict"""
        if not self.success_rule:
            return {}
        try:
            return json.loads(self.success_rule)
        except (ValueError, TypeError):
            return {}

    def get_strip_fields(self):
        """解析要删除的响应字段为 list"""
        if not self.strip_fields:
            return []
        try:
            return json.loads(self.strip_fields)
        except (ValueError, TypeError):
            return []

    def get_rename_fields(self):
        """解析字段重命名映射为 dict {原名: 新名}"""
        if not self.rename_fields:
            return {}
        try:
            data = json.loads(self.rename_fields)
            return data if isinstance(data, dict) else {}
        except (ValueError, TypeError):
            return {}

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'url': self.url,
            'method': self.method,
            'description': self.description,
            'params': self.get_params(),
            'success_rule': self.get_success_rule(),
            'strip_fields': self.get_strip_fields(),
            'rename_fields': self.get_rename_fields(),
            'quota_query_url': self.quota_query_url,
            'timeout': self.timeout,
            'enabled': self.enabled,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None
        }


class ApiKey(db.Model):
    """API Key 表 - 每个客户一个 Key，绑定一个接口"""
    __tablename__ = 'api_key'

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    key = db.Column(db.String(64), nullable=False, unique=True, index=True)
    name = db.Column(db.String(100), nullable=False)
    endpoint_id = db.Column(db.Integer, db.ForeignKey('api_endpoint.id'), nullable=False)
    endpoint = db.relationship('ApiEndpoint', backref='keys')
    remaining = db.Column(db.Integer, nullable=False, default=0)
    # 最大并发数（同时进行中的请求上限，0 或 null 表示不限制）
    max_concurrency = db.Column(db.Integer, nullable=False, default=0)
    total_recharged = db.Column(db.Integer, nullable=False, default=0)
    total_consumed = db.Column(db.Integer, nullable=False, default=0)
    enabled = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    @staticmethod
    def generate_key():
        return uuid.uuid4().hex

    def to_dict(self):
        return {
            'id': self.id,
            'key': self.key,
            'name': self.name,
            'endpoint_id': self.endpoint_id,
            'endpoint': self.endpoint.to_dict() if self.endpoint else None,
            'remaining': self.remaining,
            'max_concurrency': self.max_concurrency,
            'total_recharged': self.total_recharged,
            'total_consumed': self.total_consumed,
            'enabled': self.enabled,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None
        }


class DailyStat(db.Model):
    """
    按天聚合的调用统计。
    每个 (api_key, 日期) 一条记录，统计当天调用次数。
    """
    __tablename__ = 'daily_stat'
    __table_args__ = (
        db.UniqueConstraint('api_key', 'stat_date', name='uq_key_date'),
    )

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    # API Key
    api_key = db.Column(db.String(64), nullable=False, index=True)
    # 统计日期（YYYY-MM-DD）
    stat_date = db.Column(db.String(10), nullable=False, index=True)
    # 当天总调用次数
    total = db.Column(db.Integer, nullable=False, default=0)
    # 当天成功次数
    success = db.Column(db.Integer, nullable=False, default=0)
    # 当天失败次数
    fail = db.Column(db.Integer, nullable=False, default=0)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            'api_key': self.api_key,
            'stat_date': self.stat_date,
            'total': self.total,
            'success': self.success,
            'fail': self.fail
        }

    # 调用记录保留天数（超过则删除）
    RETENTION_DAYS = 30

    @classmethod
    def cleanup_old(cls, retention_days=None):
        """
        删除超过保留期限的调用统计记录。
        默认保留最近 30 天（含今天往前数 30 天），更早的全部删除。

        :return: 删除的记录条数
        """
        from datetime import timedelta
        from app import db

        days = retention_days if retention_days is not None else cls.RETENTION_DAYS
        # 保留 [今天-(days-1), 今天] 这 days 天，早于该日期的删除
        cutoff = (datetime.now().date() - timedelta(days=days - 1)).strftime('%Y-%m-%d')
        deleted = cls.query.filter(cls.stat_date < cutoff).delete(synchronize_session=False)
        db.session.commit()
        return deleted
