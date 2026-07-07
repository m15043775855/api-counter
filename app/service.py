# -*- coding: utf-8 -*-
"""外部调用服务 - 按 API Key 扣减配额，按天聚合统计"""
import time
import logging
import threading
import requests
from datetime import datetime
from flask import current_app

from app import db
from app.counter import QuotaCounter

logger = logging.getLogger(__name__)


class QuotaExhaustedException(Exception):
    """配额耗尽异常"""
    def __init__(self, api_key):
        super().__init__(f"API Key [{api_key[:8]}...] 调用配额已用完")
        self.api_key = api_key


class ExternalCallException(Exception):
    """外部调用异常"""
    def __init__(self, message, status_code=None):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


class ExternalCallService:
    """
    外部 HTTP 调用封装。
    只有成功（2xx）才扣减配额，超时/错误不扣。
    调用统计按天聚合，不保存每条明细。
    """

    @staticmethod
    def call(api_key, url, method, headers=None, params=None, json_body=None,
             timeout=None, success_rule=None):
        """
        统一调用入口

        :param api_key: API Key
        :param url: 目标地址
        :param method: GET / POST
        :param headers: 请求头
        :param params: URL query 参数
        :param json_body: POST 请求体
        :param timeout: 超时时间
        :param success_rule: 成功判断规则 dict，决定是否扣次数
        :return: {'status_code', 'body', 'headers'}
        """
        if timeout is None:
            timeout = current_app.config.get('EXTERNAL_CALL_TIMEOUT', 10)

        # 检查余额（不扣减）
        if not QuotaCounter.has_quota(api_key):
            raise QuotaExhaustedException(api_key)

        start_time = time.time()

        try:
            if method == 'GET':
                resp = requests.get(url, headers=headers, params=params, timeout=timeout)
            else:
                resp = requests.post(url, headers=headers, params=params,
                                     json=json_body, timeout=timeout)

            status_code = resp.status_code

            # 先尝试解析 JSON（供成功规则判断和返回）
            try:
                body = resp.json()
                is_json = True
            except ValueError:
                body = resp.text
                is_json = False

            # 智能判断是否"真正成功"
            ok, reason = ExternalCallService._is_success(
                status_code, body, is_json, success_rule
            )

            if ok:
                # 真正成功才扣减
                if not QuotaCounter.consume(api_key):
                    raise QuotaExhaustedException(api_key)
                ExternalCallService._record_daily_async(api_key, success=True)
                return {'status_code': status_code, 'body': body, 'headers': dict(resp.headers)}
            else:
                # 判定为失败 — 不扣次数
                ExternalCallService._record_daily_async(api_key, success=False)
                raise ExternalCallException(
                    f"调用未通过成功校验（{reason}）", status_code=status_code
                )

        except requests.Timeout:
            ExternalCallService._record_daily_async(api_key, success=False)
            raise ExternalCallException(f"请求超时（>{timeout}秒）")

        except requests.ConnectionError as e:
            ExternalCallService._record_daily_async(api_key, success=False)
            raise ExternalCallException(f"连接失败: {str(e)[:200]}")

        except (QuotaExhaustedException, ExternalCallException):
            raise

        except Exception as e:
            ExternalCallService._record_daily_async(api_key, success=False)
            raise ExternalCallException(f"未知错误: {str(e)[:200]}")

    @staticmethod
    def _is_success(status_code, body, is_json, rule):
        """
        智能判断本次调用是否算"真正成功"（决定是否扣次数）。

        :param status_code: HTTP 状态码
        :param body: 解析后的响应体（dict 或 str）
        :param is_json: 响应是否为合法 JSON
        :param rule: 成功判断规则 dict
        :return: (是否成功: bool, 原因: str)
        """
        # 第一关：HTTP 状态码必须 2xx
        if not (200 <= status_code < 300):
            return False, f"HTTP {status_code}"

        rule = rule or {}

        # 第二关：如果要求必须是合法 JSON
        if rule.get('require_json') and not is_json:
            return False, "响应不是合法JSON"

        # 第三关：字段值判断
        field = rule.get('field')
        if field:
            if not is_json:
                return False, "响应不是JSON，无法校验字段"

            op = rule.get('op', 'eq')

            # 支持点号嵌套取值 a.b.c
            actual = body
            field_missing = False
            for part in str(field).split('.'):
                if isinstance(actual, dict) and part in actual:
                    actual = actual[part]
                else:
                    field_missing = True
                    break

            if field_missing:
                # 字段缺失时：
                # ne（不等于）→ 缺失肯定不等于禁止值，视为通过
                # empty（为空）→ 缺失视为空，通过
                # 其他（eq/in/not_empty）→ 缺字段判失败
                if op in ('ne', 'not_in', 'empty'):
                    return True, "ok"
                return False, f"响应缺少字段 {field}"
            expect = rule.get('expect')

            if op == 'eq':
                # 宽松比较，兼容字符串/数字（如 "200" == 200）
                if str(actual) != str(expect):
                    return False, f"{field}={actual}，期望 {expect}"
            elif op == 'ne':
                if str(actual) == str(expect):
                    return False, f"{field}={actual}，不应等于 {expect}"
            elif op == 'in':
                expect_list = expect if isinstance(expect, list) else [expect]
                if str(actual) not in [str(x) for x in expect_list]:
                    return False, f"{field}={actual}，不在允许值 {expect_list} 内"
            elif op == 'not_in':
                # 不属于禁止值列表才算成功
                expect_list = expect if isinstance(expect, list) else [expect]
                if str(actual) in [str(x) for x in expect_list]:
                    return False, f"{field}={actual}，属于禁止值"
            elif op == 'not_empty':
                # 非空判断：None、空字符串、空列表、空字典都算空
                if actual is None or actual == '' or actual == [] or actual == {}:
                    return False, f"{field} 为空（无数据）"
            elif op == 'empty':
                # 为空判断
                if not (actual is None or actual == '' or actual == [] or actual == {}):
                    return False, f"{field} 不为空"

        return True, "ok"

    @staticmethod
    def _record_daily_async(api_key, success):
        """
        按天聚合统计（后台线程）。
        每个 (key, 日期) 一条记录，累加当天次数。
        """
        app = current_app._get_current_object()
        today = datetime.now().strftime('%Y-%m-%d')

        def _save():
            try:
                with app.app_context():
                    from app.models import DailyStat
                    # 加锁避免并发插入冲突（SQLite 用行级更新）
                    with _daily_lock:
                        stat = DailyStat.query.filter_by(api_key=api_key, stat_date=today).first()
                        if not stat:
                            stat = DailyStat(api_key=api_key, stat_date=today,
                                             total=0, success=0, fail=0)
                            db.session.add(stat)
                        stat.total += 1
                        if success:
                            stat.success += 1
                        else:
                            stat.fail += 1
                        db.session.commit()

                    # 每天首次写入时清理超过30天的旧记录（避免长期运行不重启也能自动清理）
                    global _last_cleanup_date
                    if _last_cleanup_date != today:
                        _last_cleanup_date = today
                        try:
                            removed = DailyStat.cleanup_old()
                            if removed:
                                logger.info("清理过期调用记录，共删除 %d 条", removed)
                        except Exception as e:
                            logger.error("清理过期调用记录失败: %s", str(e))
            except Exception as e:
                logger.error("按天统计失败: %s", str(e))

        t = threading.Thread(target=_save, daemon=True)
        t.start()


# 按天统计的写锁（避免并发插入同一天记录冲突）
_daily_lock = threading.Lock()
# 记录上次清理过期记录的日期（每天只清一次）
_last_cleanup_date = None
