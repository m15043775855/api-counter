# -*- coding: utf-8 -*-
"""店铺接口并发测试 - 按 msg 判断，不靠 shopId 解析"""
import concurrent.futures
import requests
from collections import Counter

KEY = "40bd6f3af3de400d90193fae6eea9987"
URL = "http://localhost:5001/api/call"
shop_ids = ["112664420", "496470295", "353522411"]
tasks = [shop_ids[i % len(shop_ids)] for i in range(30)]


def call(shop_id):
    try:
        r = requests.post(URL, headers={"X-Api-Key": KEY, "Content-Type": "application/json"},
                          json={"params": {"shop_id": shop_id, "page": "1"}}, timeout=50)
        d = r.json()
        b = d.get("body") or {}
        return {"shop": shop_id, "success": d.get("success"), "msg": b.get("msg")}
    except Exception as e:
        return {"shop": shop_id, "error": str(e)}


with concurrent.futures.ThreadPoolExecutor(max_workers=30) as ex:
    results = list(ex.map(call, tasks))

ok = sum(1 for r in results if r.get("success"))
print(f"共 {len(results)} 个并发请求，成功扣费 {ok} 个\n")
# 按 msg 分类统计
msgs = Counter(r.get("msg") or ("错误:" + r.get("error", "")) for r in results)
print("按返回 msg 分布:")
for m, c in msgs.items():
    print(f"  {c}次: {m}")
