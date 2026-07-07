# -*- coding: utf-8 -*-
"""
线程安全的按 Key 配额计数器。
每个客户有独立的 API Key，配额按 Key 隔离。
"""
import threading
import logging

logger = logging.getLogger(__name__)


class QuotaCounter:
    """
    按 API Key 的预充值配额计数器（线程安全）。

    内存结构: { 'key_xxx': {'remaining': int, 'total_recharged': int, 'total_consumed': int} }
    """
    _lock = threading.Lock()
    _quotas = {}

    @classmethod
    def consume(cls, api_key):
        """
        扣减1次配额（线程安全，不超扣）

        :param api_key: API Key
        :return: True=扣减成功, False=余额不足
        """
        with cls._lock:
            quota = cls._quotas.get(api_key)
            if not quota or quota['remaining'] <= 0:
                return False
            quota['remaining'] -= 1
            quota['total_consumed'] += 1
            cls._persist_async(api_key, quota.copy())
            return True

    @classmethod
    def has_quota(cls, api_key):
        """检查是否有剩余配额（不扣减）"""
        with cls._lock:
            quota = cls._quotas.get(api_key)
            return quota is not None and quota['remaining'] > 0

    @classmethod
    def recharge(cls, api_key, amount):
        """
        充值

        :param api_key: API Key
        :param amount: 充值次数（0 表示仅初始化）
        :return: 充值后的剩余次数
        """
        with cls._lock:
            if api_key not in cls._quotas:
                cls._quotas[api_key] = {'remaining': 0, 'total_recharged': 0, 'total_consumed': 0}
            if amount > 0:
                cls._quotas[api_key]['remaining'] += amount
                cls._quotas[api_key]['total_recharged'] += amount
                # 持久化到数据库，否则列表显示旧值
                cls._persist_async(api_key, cls._quotas[api_key].copy())
            return cls._quotas[api_key]['remaining']

    @classmethod
    def adjust(cls, api_key, delta):
        """
        增减剩余次数（正数增加，负数减少）。
        减少后不会低于0。

        :param api_key: API Key
        :param delta: 增减量（可正可负）
        :return: 调整后的剩余次数
        """
        with cls._lock:
            if api_key not in cls._quotas:
                cls._quotas[api_key] = {'remaining': 0, 'total_recharged': 0, 'total_consumed': 0}
            q = cls._quotas[api_key]
            new_remaining = q['remaining'] + delta
            if new_remaining < 0:
                new_remaining = 0
            q['remaining'] = new_remaining
            # 增加时累计到充值总量
            if delta > 0:
                q['total_recharged'] += delta
            cls._persist_async(api_key, q.copy())
            return q['remaining']

    @classmethod
    def set_remaining(cls, api_key, value):
        """
        直接设置剩余次数为指定值

        :param api_key: API Key
        :param value: 目标次数（>= 0）
        :return: 设置后的剩余次数
        """
        if value < 0:
            raise ValueError("剩余次数不能为负数")

        with cls._lock:
            if api_key not in cls._quotas:
                cls._quotas[api_key] = {'remaining': 0, 'total_recharged': 0, 'total_consumed': 0}
            cls._quotas[api_key]['remaining'] = value
            cls._persist_async(api_key, cls._quotas[api_key].copy())
            return value

    @classmethod
    def get_quota(cls, api_key):
        """查询单个 Key 的配额"""
        with cls._lock:
            quota = cls._quotas.get(api_key)
            if not quota:
                return {'remaining': 0, 'total_recharged': 0, 'total_consumed': 0}
            return quota.copy()

    @classmethod
    def remove(cls, api_key):
        """删除某个 Key 的内存配额（删除 Key 时调用）"""
        with cls._lock:
            cls._quotas.pop(api_key, None)

    @classmethod
    def load_from_db(cls):
        """从数据库恢复所有 Key 的配额"""
        try:
            from app import db
            from app.models import ApiKey

            keys = ApiKey.query.filter_by(enabled=True).all()
            with cls._lock:
                cls._quotas.clear()
                for k in keys:
                    cls._quotas[k.key] = {
                        'remaining': k.remaining,
                        'total_recharged': k.total_recharged,
                        'total_consumed': k.total_consumed
                    }

            logger.info("从数据库恢复配额完成，共 %d 个 Key", len(cls._quotas))
        except Exception as e:
            logger.error("从数据库恢复配额失败: %s", str(e))

    @classmethod
    def _persist_async(cls, api_key, quota_data):
        """异步持久化到数据库"""
        from flask import current_app
        app = current_app._get_current_object()

        def _save():
            try:
                with app.app_context():
                    from app import db
                    from app.models import ApiKey

                    record = ApiKey.query.filter_by(key=api_key).first()
                    if record:
                        record.remaining = quota_data['remaining']
                        record.total_recharged = quota_data['total_recharged']
                        record.total_consumed = quota_data['total_consumed']
                        db.session.commit()
            except Exception as e:
                logger.error("持久化配额失败 [%s]: %s", api_key[:8], str(e))

        t = threading.Thread(target=_save, daemon=True)
        t.start()


class ConcurrencyLimiter:
    """
    按 Key 的并发限制器（线程安全）。
    记录每个 Key 当前进行中的请求数，超过上限则拒绝。
    """
    _lock = threading.Lock()
    # 当前进行中的请求数: { 'api_key': int }
    _active = {}
    # 每个 Key 的并发上限: { 'api_key': int }，0 表示不限制
    _limits = {}

    @classmethod
    def set_limit(cls, api_key, limit):
        """设置某个 Key 的并发上限（0 表示不限制）"""
        with cls._lock:
            cls._limits[api_key] = limit

    @classmethod
    def acquire(cls, api_key):
        """
        尝试占用一个并发名额。

        :return: True=占用成功可继续, False=超过并发上限被拒绝
        """
        with cls._lock:
            limit = cls._limits.get(api_key, 0)
            active = cls._active.get(api_key, 0)
            # limit <= 0 表示不限制
            if limit > 0 and active >= limit:
                return False
            cls._active[api_key] = active + 1
            return True

    @classmethod
    def release(cls, api_key):
        """释放一个并发名额"""
        with cls._lock:
            active = cls._active.get(api_key, 0)
            if active > 0:
                cls._active[api_key] = active - 1

    @classmethod
    def get_active(cls, api_key):
        """查询当前进行中的请求数"""
        with cls._lock:
            return cls._active.get(api_key, 0)

    @classmethod
    def remove(cls, api_key):
        """删除某个 Key 的并发状态（删除 Key 时调用）"""
        with cls._lock:
            cls._limits.pop(api_key, None)
            cls._active.pop(api_key, None)

    @classmethod
    def load_limits(cls):
        """从数据库加载各 Key 的并发上限（应用启动时调用）"""
        try:
            from app.models import ApiKey
            keys = ApiKey.query.all()
            with cls._lock:
                cls._limits.clear()
                for k in keys:
                    cls._limits[k.key] = k.max_concurrency or 0
            logger.info("加载并发限制完成，共 %d 个 Key", len(cls._limits))
        except Exception as e:
            logger.error("加载并发限制失败: %s", str(e))
