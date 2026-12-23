#!/usr/bin/env python3
"""Demo against a running server: python3 app.py  then  python3 examples/demo.py"""
import json, urllib.request
BASE = "http://127.0.0.1:8765/v1/namespaces/shop-demo"
def call(method, path, body=None):
    req = urllib.request.Request(BASE + path, method=method,
        data=json.dumps(body).encode() if body else None,
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r: return json.loads(r.read())
print(call("POST", "/memories", {"content": "Rina loves red saree, budget 3000 taka, lives in Chittagong"}))
print(call("POST", "/search", {"query": "Rina budget saree", "limit": 3}))
print(call("GET", "/profile"))
