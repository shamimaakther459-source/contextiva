#!/usr/bin/env python3
"""Contextiva MCP server — stdio JSON-RPC 2.0, stdlib only, $0 local.

Works with MCP clients (Claude Code, Cursor, etc.) once Shamima approves
public launch/config. Run: python3 mcp_server.py
Env: CONTEXTIVA_DB, CONTEXTIVA_NAMESPACE (default namespace, default "default").
"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app import Store

DEFAULT_NS = os.environ.get("CONTEXTIVA_NAMESPACE", "default")
_store = None
def store():
    global _store
    if _store is None:
        _store = Store(os.environ.get("CONTEXTIVA_DB") or os.environ.get("EVERMIND_DB") or os.path.join(os.path.dirname(__file__), "contextiva.db"))
    return _store

TOOLS = [
    {"name": "contextiva_add", "description": "Save a memory for a user/agent namespace. Returns contradictions if the new memory conflicts with an old one.",
     "inputSchema": {"type": "object", "properties": {
         "content": {"type": "string"}, "namespace": {"type": "string"},
         "metadata": {"type": "object"}, "custom_id": {"type": "string"},
         "importance": {"type": "number"}}, "required": ["content"]}},
    {"name": "contextiva_search", "description": "Hybrid lexical+semantic search over a namespace's memories.",
     "inputSchema": {"type": "object", "properties": {
         "query": {"type": "string"}, "namespace": {"type": "string"},
         "limit": {"type": "integer"}, "mode": {"type": "string", "enum": ["hybrid", "lexical", "semantic"]}},
         "required": ["query"]}},
    {"name": "contextiva_context", "description": "Assemble prompt-ready context (blocks + relevant memories) for a query.",
     "inputSchema": {"type": "object", "properties": {
         "query": {"type": "string"}, "namespace": {"type": "string"}, "limit": {"type": "integer"}}}},
    {"name": "contextiva_profile", "description": "Profile summary: memory count, top terms, recent memories.",
     "inputSchema": {"type": "object", "properties": {"namespace": {"type": "string"}}}},
    {"name": "contextiva_contradictions", "description": "List conflicting memories in a namespace.",
     "inputSchema": {"type": "object", "properties": {"namespace": {"type": "string"}}}},
    {"name": "contextiva_graph", "description": "Free entity graph (entities + relation edges) for a namespace.",
     "inputSchema": {"type": "object", "properties": {"namespace": {"type": "string"}}}},
    {"name": "contextiva_export", "description": "Portable export (contextiva.portable.v1 JSON, with history) — no lock-in.",
     "inputSchema": {"type": "object", "properties": {"namespace": {"type": "string"}}}},
    {"name": "contextiva_delete", "description": "Delete one memory by id.",
     "inputSchema": {"type": "object", "properties": {
         "memory_id": {"type": "string"}, "namespace": {"type": "string"}}, "required": ["memory_id"]}},
]

def call_tool(name, args):
    name = name.replace("evermind_", "contextiva_", 1) if name.startswith("evermind_") else name  # legacy alias
    s = store(); ns = args.get("namespace") or DEFAULT_NS
    if name == "contextiva_add":
        return s.add(ns, args["content"], args.get("metadata"), args.get("custom_id"), args.get("importance"))
    if name == "contextiva_search":
        return {"results": s.search(ns, args["query"], int(args.get("limit", 5)), mode=args.get("mode", "hybrid"))}
    if name == "contextiva_context":
        return s.context(ns, args.get("query", ""), int(args.get("limit", 8)))
    if name == "contextiva_profile":
        return s.profile(ns)
    if name == "contextiva_contradictions":
        return {"results": s.contradictions(ns)}
    if name == "contextiva_graph":
        return s.graph(ns)
    if name == "contextiva_export":
        return s.export(ns)
    if name == "contextiva_delete":
        return {"deleted": s.delete(ns, args["memory_id"])}
    raise ValueError(f"unknown tool: {name}")

def handle(msg):
    method, mid, params = msg.get("method"), msg.get("id"), msg.get("params") or {}
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": mid, "result": {
            "protocolVersion": params.get("protocolVersion", "2024-11-05"),
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "contextiva", "version": "0.3.0"}}}
    if method in ("notifications/initialized", "notifications/cancelled"):
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": mid, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        try:
            result = call_tool(params.get("name"), params.get("arguments") or {})
            return {"jsonrpc": "2.0", "id": mid, "result": {
                "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}],
                "isError": False}}
        except Exception as e:
            return {"jsonrpc": "2.0", "id": mid, "result": {
                "content": [{"type": "text", "text": f"error: {e}"}], "isError": True}}
    if mid is not None:
        return {"jsonrpc": "2.0", "id": mid,
                "error": {"code": -32601, "message": f"method not found: {method}"}}
    return None

def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            resp = handle(json.loads(line))
        except Exception as e:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(e)}}
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n"); sys.stdout.flush()

if __name__ == "__main__":
    main()
