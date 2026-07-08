# -*- coding: utf-8 -*-
"""API 路由"""
import json
from flask import Blueprint, request, jsonify, session

from app import db
from app.models import ApiEndpoint, ApiKey, DailyStat
from app.counter import QuotaCounter, ConcurrencyLimiter
from app.service import ExternalCallService, ExternalCallException, QuotaExhaustedException

api_bp = Blueprint('api', __name__)


@api_bp.before_request
def require_admin_login():
    """
    统一登录校验。
    客户接口（/api/call 调用、/api/balance 查余额）用 API Key 认证，不需要管理员登录；
    其余管理接口都需要登录。
    """
    if request.path in ('/api/call', '/api/balance'):
        return None
    if not session.get('username'):
        return jsonify({'error': '未登录或会话已过期'}), 401
    return None


@api_bp.route('/balance', methods=['GET', 'POST'])
def query_balance():
    """
    客户查询剩余调用次数（用 API Key 认证，无需管理员登录）。

    Header: X-Api-Key: xxx
    或 GET 参数 ?api_key=xxx
    或 POST body {"api_key": "xxx"}

    返回: {"success": true, "name": "客户名", "remaining": 剩余次数,
           "total_consumed": 已用, "total_recharged": 累计充值}
    """
    api_key = request.headers.get('X-Api-Key')
    if not api_key:
        if request.method == 'GET':
            api_key = request.args.get('api_key')
        else:
            data = request.get_json(silent=True) or {}
            api_key = data.get('api_key') or request.args.get('api_key')
    if not api_key:
        return jsonify({'success': False, 'error': '缺少 API Key'}), 401

    record = ApiKey.query.filter_by(key=api_key).first()
    if not record:
        return jsonify({'success': False, 'error': 'API Key 无效'}), 401
    if not record.enabled:
        return jsonify({'success': False, 'error': 'API Key 已禁用'}), 403

    quota = QuotaCounter.get_quota(api_key)
    return jsonify({
        'success': True,
        'name': record.name,
        'remaining': quota['remaining']
    })


# ==================== 参数定义校验 ====================

def _strip_field(obj, field):
    """
    从响应对象中删除指定字段，支持点号嵌套（如 a.b.c）。
    field 不含点号时直接删顶层字段。
    """
    if not isinstance(obj, dict):
        return
    parts = str(field).split('.')
    cur = obj
    for p in parts[:-1]:
        if isinstance(cur, dict) and p in cur:
            cur = cur[p]
        else:
            return
    if isinstance(cur, dict):
        cur.pop(parts[-1], None)


def _rename_fields(obj, mapping):
    """
    深度遍历响应对象，把所有匹配的字段名按 mapping 替换成自定义名称。
    mapping: {原字段名: 新字段名}
    支持任意嵌套的 dict / list 结构。
    """
    if not mapping:
        return obj
    if isinstance(obj, dict):
        new_obj = {}
        for k, v in obj.items():
            new_key = mapping.get(k, k)  # 命中映射则换名，否则保留原名
            new_obj[new_key] = _rename_fields(v, mapping)
        return new_obj
    if isinstance(obj, list):
        return [_rename_fields(item, mapping) for item in obj]
    return obj


def validate_params_def(params):
    """
    校验参数定义格式。
    每个参数: {name, location(query/body/header), source(fixed/dynamic), value, required}
    """
    if not isinstance(params, list):
        return '参数定义必须是数组'
    for p in params:
        if not isinstance(p, dict):
            return '每个参数必须是对象'
        if not p.get('name'):
            return '参数缺少 name'
        if p.get('location') not in ('query', 'body', 'header'):
            return f"参数 {p.get('name')} 的 location 必须是 query/body/header"
        if p.get('source') not in ('fixed', 'dynamic'):
            return f"参数 {p.get('name')} 的 source 必须是 fixed/dynamic"
        if p['source'] == 'fixed' and p.get('value') is None:
            return f"固定参数 {p['name']} 必须提供 value"
    return None


# ==================== 接口管理 ====================

@api_bp.route('/endpoints', methods=['GET'])
def list_endpoints():
    """查询所有接口"""
    endpoints = ApiEndpoint.query.order_by(ApiEndpoint.created_at.desc()).all()
    return jsonify([e.to_dict() for e in endpoints])


@api_bp.route('/endpoints', methods=['POST'])
def create_endpoint():
    """
    创建接口

    请求体:
      {
        "name": "天气查询",
        "url": "https://api.example.com/weather",
        "method": "GET",
        "description": "...",
        "params": [
          {"name": "appkey", "location": "query", "source": "fixed", "value": "密钥"},
          {"name": "city", "location": "query", "source": "dynamic", "required": true}
        ]
      }
    """
    data = request.get_json()
    if not data or not data.get('name'):
        return jsonify({'error': 'name 为必填参数'}), 400
    if not data.get('url'):
        return jsonify({'error': 'url 为必填参数'}), 400

    method = data.get('method', 'GET').upper()
    if method not in ('GET', 'POST'):
        return jsonify({'error': 'method 只支持 GET 或 POST'}), 400

    params = data.get('params', [])
    err = validate_params_def(params)
    if err:
        return jsonify({'error': err}), 400

    if ApiEndpoint.query.filter_by(name=data['name']).first():
        return jsonify({'error': f"接口名称 [{data['name']}] 已存在"}), 400

    timeout = data.get('timeout')
    if timeout is not None and (not isinstance(timeout, int) or timeout < 0):
        return jsonify({'error': 'timeout 必须为非负整数（秒）'}), 400

    endpoint = ApiEndpoint(
        name=data['name'],
        url=data['url'],
        method=method,
        description=data.get('description'),
        params=json.dumps(params) if params else None,
        success_rule=json.dumps(data['success_rule']) if data.get('success_rule') else None,
        timeout=timeout if timeout else None,
        strip_fields=json.dumps(data['strip_fields']) if data.get('strip_fields') else None,
        rename_fields=json.dumps(data['rename_fields'], ensure_ascii=False) if data.get('rename_fields') else None,
        quota_query_url=(data.get('quota_query_url') or '').strip() or None
    )
    db.session.add(endpoint)
    db.session.commit()
    return jsonify({'success': True, 'endpoint': endpoint.to_dict()}), 201


@api_bp.route('/endpoints/<int:endpoint_id>', methods=['GET'])
def get_endpoint(endpoint_id):
    """查询单个接口"""
    endpoint = ApiEndpoint.query.get(endpoint_id)
    if not endpoint:
        return jsonify({'error': '接口不存在'}), 404
    return jsonify(endpoint.to_dict())


@api_bp.route('/endpoints/<int:endpoint_id>', methods=['PUT'])
def update_endpoint(endpoint_id):
    """修改接口"""
    data = request.get_json()
    if not data:
        return jsonify({'error': '请求体不能为空'}), 400

    endpoint = ApiEndpoint.query.get(endpoint_id)
    if not endpoint:
        return jsonify({'error': '接口不存在'}), 404

    if data.get('name'):
        exist = ApiEndpoint.query.filter(
            ApiEndpoint.name == data['name'], ApiEndpoint.id != endpoint_id
        ).first()
        if exist:
            return jsonify({'error': f"接口名称 [{data['name']}] 已存在"}), 400
        endpoint.name = data['name']
    if data.get('url'):
        endpoint.url = data['url']
    if data.get('method'):
        method = data['method'].upper()
        if method not in ('GET', 'POST'):
            return jsonify({'error': 'method 只支持 GET 或 POST'}), 400
        endpoint.method = method
    if 'description' in data:
        endpoint.description = data['description']
    if 'enabled' in data:
        endpoint.enabled = bool(data['enabled'])
    if 'params' in data:
        err = validate_params_def(data['params'])
        if err:
            return jsonify({'error': err}), 400
        endpoint.params = json.dumps(data['params']) if data['params'] else None
    if 'success_rule' in data:
        endpoint.success_rule = json.dumps(data['success_rule']) if data['success_rule'] else None
    if 'timeout' in data:
        t = data['timeout']
        if t is not None and (not isinstance(t, int) or t < 0):
            return jsonify({'error': 'timeout 必须为非负整数（秒）'}), 400
        endpoint.timeout = t if t else None
    if 'strip_fields' in data:
        endpoint.strip_fields = json.dumps(data['strip_fields']) if data['strip_fields'] else None
    if 'rename_fields' in data:
        endpoint.rename_fields = json.dumps(data['rename_fields'], ensure_ascii=False) if data['rename_fields'] else None
    if 'quota_query_url' in data:
        endpoint.quota_query_url = (data.get('quota_query_url') or '').strip() or None

    db.session.commit()
    return jsonify({'success': True, 'endpoint': endpoint.to_dict()})


@api_bp.route('/endpoints/<int:endpoint_id>/toggle', methods=['POST'])
def toggle_endpoint(endpoint_id):
    """启用/禁用接口（切换状态）"""
    endpoint = ApiEndpoint.query.get(endpoint_id)
    if not endpoint:
        return jsonify({'error': '接口不存在'}), 404
    endpoint.enabled = not endpoint.enabled
    db.session.commit()
    return jsonify({
        'success': True,
        'enabled': endpoint.enabled,
        'message': f"接口 [{endpoint.name}] 已{'启用' if endpoint.enabled else '禁用'}"
    })


@api_bp.route('/endpoints/<int:endpoint_id>/query-quota', methods=['GET', 'POST'])
def query_endpoint_quota(endpoint_id):
    """
    查询第三方接口剩余数量（管理端使用）。
    请求接口配置的 quota_query_url，直接返回第三方响应的 JSON（或文本）。
    """
    import requests

    endpoint = ApiEndpoint.query.get(endpoint_id)
    if not endpoint:
        return jsonify({'error': '接口不存在'}), 404
    if not endpoint.quota_query_url:
        return jsonify({'error': '该接口未配置「剩余数量查询 URL」'}), 400

    try:
        resp = requests.get(endpoint.quota_query_url, timeout=15)
    except requests.exceptions.Timeout:
        return jsonify({'success': False, 'error': '查询第三方接口超时'}), 504
    except requests.exceptions.RequestException as e:
        return jsonify({'success': False, 'error': f'请求第三方接口失败: {e}'}), 502

    # 尝试解析 JSON，失败则返回原始文本
    try:
        body = resp.json()
    except ValueError:
        body = resp.text

    return jsonify({
        'success': resp.ok,
        'status_code': resp.status_code,
        'query_url': endpoint.quota_query_url,
        'body': body
    })


@api_bp.route('/endpoints/<int:endpoint_id>', methods=['DELETE'])
def delete_endpoint(endpoint_id):
    """删除接口（如果有 Key 绑定则禁止删除）"""
    endpoint = ApiEndpoint.query.get(endpoint_id)
    if not endpoint:
        return jsonify({'error': '接口不存在'}), 404

    key_count = ApiKey.query.filter_by(endpoint_id=endpoint_id).count()
    if key_count > 0:
        return jsonify({'error': f'该接口已被 {key_count} 个 Key 绑定，无法删除，可先禁用'}), 400

    db.session.delete(endpoint)
    db.session.commit()
    return jsonify({'success': True, 'message': f'接口 [{endpoint.name}] 已删除'})


# ==================== Key 管理 ====================

@api_bp.route('/keys', methods=['GET'])
def list_keys():
    """查询所有 API Key（配额取内存最新值，避免异步持久化延迟导致显示旧值）"""
    keys = ApiKey.query.order_by(ApiKey.created_at.desc()).all()
    result = []
    for k in keys:
        d = k.to_dict()
        quota = QuotaCounter.get_quota(k.key)
        d['remaining'] = quota['remaining']
        d['total_consumed'] = quota['total_consumed']
        d['total_recharged'] = quota['total_recharged']
        result.append(d)
    return jsonify(result)


@api_bp.route('/keys', methods=['POST'])
def create_key():
    """创建 API Key，绑定接口"""
    data = request.get_json()
    if not data or not data.get('name'):
        return jsonify({'error': 'name 为必填参数'}), 400
    if not data.get('endpoint_id'):
        return jsonify({'error': 'endpoint_id 为必填参数'}), 400

    endpoint = ApiEndpoint.query.get(data['endpoint_id'])
    if not endpoint:
        return jsonify({'error': '绑定的接口不存在'}), 404
    if not endpoint.enabled:
        return jsonify({'error': '绑定的接口已禁用'}), 400

    initial = data.get('initial_quota', 0)
    max_conc = data.get('max_concurrency', 0)
    key = ApiKey(
        key=ApiKey.generate_key(),
        name=data['name'],
        endpoint_id=endpoint.id,
        remaining=initial,
        max_concurrency=max_conc if isinstance(max_conc, int) and max_conc > 0 else 0
    )
    if initial > 0:
        key.total_recharged = initial

    db.session.add(key)
    db.session.commit()
    QuotaCounter.recharge(key.key, initial if initial > 0 else 0)
    ConcurrencyLimiter.set_limit(key.key, key.max_concurrency)
    return jsonify({'success': True, 'key': key.to_dict()}), 201


@api_bp.route('/keys/<key_id>/concurrency', methods=['POST'])
def set_concurrency(key_id):
    """
    设置 Key 的最大并发数

    请求体: {"max_concurrency": 5}  (0 表示不限制)
    """
    data = request.get_json()
    if not data or 'max_concurrency' not in data:
        return jsonify({'error': 'max_concurrency 为必填参数'}), 400
    value = data['max_concurrency']
    if not isinstance(value, int) or value < 0:
        return jsonify({'error': 'max_concurrency 必须为非负整数'}), 400

    record = ApiKey.query.filter((ApiKey.id == key_id) | (ApiKey.key == key_id)).first()
    if not record:
        return jsonify({'error': 'Key 不存在'}), 404

    record.max_concurrency = value
    db.session.commit()
    ConcurrencyLimiter.set_limit(record.key, value)
    return jsonify({'success': True, 'name': record.name, 'max_concurrency': value})


@api_bp.route('/keys/<key_id>/endpoint', methods=['PUT'])
def rebind_endpoint(key_id):
    """修改 Key 绑定的接口"""
    data = request.get_json()
    if not data or not data.get('endpoint_id'):
        return jsonify({'error': 'endpoint_id 为必填参数'}), 400

    record = ApiKey.query.filter((ApiKey.id == key_id) | (ApiKey.key == key_id)).first()
    if not record:
        return jsonify({'error': 'Key 不存在'}), 404

    endpoint = ApiEndpoint.query.get(data['endpoint_id'])
    if not endpoint:
        return jsonify({'error': '绑定的接口不存在'}), 404
    if not endpoint.enabled:
        return jsonify({'error': '绑定的接口已禁用'}), 400

    record.endpoint_id = endpoint.id
    db.session.commit()
    return jsonify({'success': True, 'key': record.to_dict()})


@api_bp.route('/keys/<key_id>/recharge', methods=['POST'])
def recharge_key(key_id):
    """充值 - 请求体: {"amount": 1000}"""
    data = request.get_json()
    if not data or not data.get('amount'):
        return jsonify({'error': 'amount 为必填参数'}), 400
    amount = data['amount']
    if not isinstance(amount, int) or amount <= 0:
        return jsonify({'error': 'amount 必须为正整数'}), 400

    record = ApiKey.query.filter((ApiKey.id == key_id) | (ApiKey.key == key_id)).first()
    if not record:
        return jsonify({'error': 'Key 不存在'}), 404

    remaining = QuotaCounter.recharge(record.key, amount)
    return jsonify({'success': True, 'name': record.name, 'recharged': amount, 'remaining': remaining})


@api_bp.route('/keys/<key_id>/adjust', methods=['POST'])
def adjust_quota(key_id):
    """增减次数 - 请求体: {"delta": 50} 或 {"delta": -20}"""
    data = request.get_json()
    if not data or 'delta' not in data:
        return jsonify({'error': 'delta 为必填参数'}), 400
    delta = data['delta']
    if not isinstance(delta, int):
        return jsonify({'error': 'delta 必须为整数'}), 400

    record = ApiKey.query.filter((ApiKey.id == key_id) | (ApiKey.key == key_id)).first()
    if not record:
        return jsonify({'error': 'Key 不存在'}), 404

    remaining = QuotaCounter.adjust(record.key, delta)
    return jsonify({'success': True, 'name': record.name, 'delta': delta, 'remaining': remaining})


@api_bp.route('/keys/<key_id>/set-quota', methods=['POST'])
def set_quota(key_id):
    """设置次数 - 请求体: {"remaining": 500}"""
    data = request.get_json()
    if not data or 'remaining' not in data:
        return jsonify({'error': 'remaining 为必填参数'}), 400
    value = data['remaining']
    if not isinstance(value, int) or value < 0:
        return jsonify({'error': 'remaining 必须为非负整数'}), 400

    record = ApiKey.query.filter((ApiKey.id == key_id) | (ApiKey.key == key_id)).first()
    if not record:
        return jsonify({'error': 'Key 不存在'}), 404

    remaining = QuotaCounter.set_remaining(record.key, value)
    return jsonify({'success': True, 'name': record.name, 'remaining': remaining})


@api_bp.route('/keys/<key_id>', methods=['GET'])
def get_key(key_id):
    """查询单个 Key 详情"""
    record = ApiKey.query.filter((ApiKey.id == key_id) | (ApiKey.key == key_id)).first()
    if not record:
        return jsonify({'error': 'Key 不存在'}), 404

    quota = QuotaCounter.get_quota(record.key)
    result = record.to_dict()
    result['remaining'] = quota['remaining']
    result['total_consumed'] = quota['total_consumed']
    result['total_recharged'] = quota['total_recharged']
    return jsonify(result)


@api_bp.route('/keys/<key_id>/doc', methods=['GET'])
def get_key_doc(key_id):
    """
    生成客户对接文档（含 curl 示例）。
    根据 Key 绑定的接口参数定义，生成客户能直接看懂的调用说明。
    """
    record = ApiKey.query.filter(
        (ApiKey.id == key_id) | (ApiKey.key == key_id)
    ).first()
    if not record:
        return jsonify({'error': 'Key 不存在'}), 404

    endpoint = record.endpoint
    if not endpoint:
        return jsonify({'error': '该 Key 未绑定接口'}), 400

    # 调用地址（客户请求的是本网关，不是真实目标接口）
    base_url = request.host_url.rstrip('/')
    call_url = f"{base_url}/api/call"
    balance_url = f"{base_url}/api/balance"

    # 收集客户需要传的动态参数
    dynamic_params = [p for p in endpoint.get_params() if p.get('source') == 'dynamic']

    # 构造示例 body
    example_params = {}
    for p in dynamic_params:
        example_params[p['name']] = f"<{p['name']}值>"

    import json as _json
    body_obj = {'params': example_params} if example_params else {}
    body_str = _json.dumps(body_obj, ensure_ascii=False)

    # curl 示例
    curl = (
        f"curl -X POST '{call_url}' \\\n"
        f"  -H 'X-Api-Key: {record.key}' \\\n"
        f"  -H 'Content-Type: application/json' \\\n"
        f"  -d '{body_str}'"
    )

    # 查询剩余次数的 curl 示例（key 直接拼在 URL 上，无需 Header）
    balance_full_url = f"{balance_url}?api_key={record.key}"
    balance_curl = f"curl '{balance_full_url}'"

    # 参数说明表
    param_docs = []
    for p in dynamic_params:
        param_docs.append({
            'name': p['name'],
            'required': p.get('required', False),
            'desc': f"传入 {p['name']}"
        })

    doc = {
        'api_key': record.key,
        'customer_name': record.name,
        'call_url': call_url,
        'method': 'POST',
        'headers': {
            'X-Api-Key': record.key,
            'Content-Type': 'application/json'
        },
        'dynamic_params': param_docs,
        'body_example': body_obj,
        'curl_example': curl,
        'balance_url': balance_full_url,
        'balance_curl': balance_curl,
        'remaining': QuotaCounter.get_quota(record.key)['remaining'],
        'notes': [
            '每次成功调用扣减 1 次配额，配额用完返回 403。',
            '超时、接口报错、无有效数据等失败情况不扣配额。',
            '返回字段 success 表示本次调用是否成功，remaining 为剩余可用次数。',
            '可随时调用「查询剩余次数」接口查看余额，此接口不消耗配额。'
        ]
    }
    return jsonify(doc)


@api_bp.route('/keys/<key_id>/toggle', methods=['POST'])
def toggle_key(key_id):
    """启用/禁用 Key（切换状态）"""
    record = ApiKey.query.filter((ApiKey.id == key_id) | (ApiKey.key == key_id)).first()
    if not record:
        return jsonify({'error': 'Key 不存在'}), 404
    record.enabled = not record.enabled
    db.session.commit()
    return jsonify({
        'success': True,
        'enabled': record.enabled,
        'message': f"Key [{record.name}] 已{'启用' if record.enabled else '禁用'}"
    })


@api_bp.route('/keys/<key_id>', methods=['DELETE'])
def delete_key(key_id):
    """
    彻底删除 Key（同时清理内存配额、并发状态和该 Key 的每日统计）。
    删除后不可恢复。
    """
    record = ApiKey.query.filter((ApiKey.id == key_id) | (ApiKey.key == key_id)).first()
    if not record:
        return jsonify({'error': 'Key 不存在'}), 404

    key_value = record.key
    name = record.name

    # 删除该 Key 的每日统计记录
    DailyStat.query.filter_by(api_key=key_value).delete()
    # 删除 Key 本身
    db.session.delete(record)
    db.session.commit()

    # 清理内存状态
    QuotaCounter.remove(key_value)
    ConcurrencyLimiter.remove(key_value)

    return jsonify({'success': True, 'message': f'Key [{name}] 已删除'})


# ==================== 外部调用接口（客户使用）====================

@api_bp.route('/call', methods=['POST'])
def proxy_call():
    """
    代理外部调用。
    客户传 API Key + 动态参数，系统按接口参数定义组装请求。

    Header: X-Api-Key: xxx
    请求体（可选）: 客户传动态参数，格式 {"参数名": "值", ...}
    """
    api_key = request.headers.get('X-Api-Key')
    data = request.get_json(silent=True) or {}
    if not api_key:
        api_key = data.get('api_key')
    if not api_key:
        return jsonify({'error': '缺少 API Key'}), 401

    key_record = ApiKey.query.filter_by(key=api_key, enabled=True).first()
    if not key_record:
        return jsonify({'error': 'API Key 无效或已禁用'}), 401

    endpoint = key_record.endpoint
    if not endpoint or not endpoint.enabled:
        return jsonify({'error': '绑定的接口不存在或已禁用'}), 400

    # 并发限制：尝试占用一个名额
    if not ConcurrencyLimiter.acquire(api_key):
        return jsonify({
            'success': False,
            'error': f'超过最大并发限制（{key_record.max_concurrency}），请稍后重试'
        }), 429

    # 客户传入的动态参数（扁平结构，如 {"city": "北京"}）
    client_values = data.get('params') or {}
    # 兼容：如果客户直接把参数放在顶层
    if not client_values:
        client_values = {k: v for k, v in data.items() if k not in ('api_key', 'params')}

    # 根据接口参数定义组装请求
    query_params = {}
    body_params = {}
    headers = {}

    for p in endpoint.get_params():
        name = p['name']
        location = p['location']
        if p['source'] == 'fixed':
            val = p.get('value')
        else:
            # 动态参数从客户取
            val = client_values.get(name)
            if val is None:
                if p.get('required'):
                    return jsonify({'error': f'缺少必填参数: {name}'}), 400
                continue  # 非必填且未传，跳过

        if location == 'query':
            query_params[name] = val
        elif location == 'body':
            body_params[name] = val
        elif location == 'header':
            headers[name] = str(val)

    try:
        result = ExternalCallService.call(
            api_key, endpoint.url, endpoint.method,
            headers=headers or None,
            params=query_params or None,
            json_body=body_params or None,
            success_rule=endpoint.get_success_rule(),
            timeout=endpoint.timeout
        )
        # 过滤敏感字段（如 request_info），不返回给客户
        body = result['body']
        for field in endpoint.get_strip_fields():
            _strip_field(body, field)
        # 字段重命名：把第三方字段名替换成自定义名称（在过滤之后做）
        rename_map = endpoint.get_rename_fields()
        if rename_map:
            body = _rename_fields(body, rename_map)

        quota = QuotaCounter.get_quota(api_key)
        return jsonify({
            'success': True,
            'status_code': result['status_code'],
            'body': body,
            'remaining': quota['remaining']
        })
    except QuotaExhaustedException:
        return jsonify({'success': False, 'error': '调用配额已用完，请充值', 'remaining': 0}), 403
    except ExternalCallException as e:
        quota = QuotaCounter.get_quota(api_key)
        return jsonify({
            'success': False, 'error': e.message,
            'status_code': e.status_code, 'remaining': quota['remaining']
        }), 502
    finally:
        # 无论成功失败都释放并发名额
        ConcurrencyLimiter.release(api_key)


# ==================== 每日调用统计 ====================

@api_bp.route('/stats/daily', methods=['GET'])
def daily_stats():
    """
    按天查询调用统计

    参数:
      - api_key: 可选，按 Key 筛选
      - start_date / end_date: 可选，日期范围 YYYY-MM-DD
    """
    api_key = request.args.get('api_key')
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')

    query = DailyStat.query
    if api_key:
        query = query.filter_by(api_key=api_key)
    if start_date:
        query = query.filter(DailyStat.stat_date >= start_date)
    if end_date:
        query = query.filter(DailyStat.stat_date <= end_date)

    query = query.order_by(DailyStat.stat_date.desc())
    stats = query.all()

    # 附上 Key 的客户名
    key_names = {k.key: k.name for k in ApiKey.query.all()}
    result = []
    for s in stats:
        d = s.to_dict()
        d['key_name'] = key_names.get(s.api_key, '未知')
        result.append(d)

    return jsonify(result)
