# -*- coding: utf-8 -*-
import concurrent.futures
import requests

KEY = "b5d36067b9b44ad781c3c90c74f7171b"
URL = "http://localhost:5001/api/call"
ids = ["1020556549530","884649927665","893329714179","815956305644","801461764328",
       "990850583318","936281854401","610452636292","1053084657838","900255480964"]

# 每个 id 发 2 次，共 20 个并发请求
tasks = []
for i in ids:
    tasks.append(i)
    tasks.append(i)


def call(item_id):
    try:
        r = requests.post(URL, headers={"X-Api-Key": KEY, "Content-Type": "application/json"},
                          json={"params": {"id": item_id}}, timeout=15)
        d = r.json()
        body = d.get("body") or {}
        data = body.get("data") if isinstance(body, dict) else None
        ret_id = data.get("itemId") if isinstance(data, dict) else None
        msg = body.get("msg") if isinstance(body, dict) else None
        title = (data.get("title") if isinstance(data, dict) else None) or msg
        return {
            "req_id": item_id,
            "success": d.get("success"),
            "ret_id": ret_id,
            "match": (ret_id == item_id) if ret_id else None,
            "msg": msg,
            "title": (title or "")[:28],
        }
    except Exception as e:
        return {"req_id": item_id, "error": str(e)}


with concurrent.futures.ThreadPoolExecutor(max_workers=20) as ex:
    results = list(ex.map(call, tasks))

ok = sum(1 for r in results if r.get("success"))
mismatch = [r for r in results if r.get("ret_id") and r.get("match") is False]
print(f"共发出 {len(results)} 个并发请求")
print(f"扣费(success): {ok} / {len(results)}")
print(f"数据串号: {len(mismatch)} 个")
print("-" * 60)
for r in results:
    if "error" in r:
        print(f"请求={r['req_id']} 出错: {r['error']}")
        continue
    if r["match"] is True:
        flag = "扣费 OK"
    elif r["success"]:
        flag = "扣费(无itemId)"
    else:
        flag = "不扣费"
    print(f"请求={r['req_id']} [{flag}] | {r['title']}")
