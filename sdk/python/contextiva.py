"""Contextiva Python SDK — stdlib only (urllib), $0.

    from contextiva import Contextiva
    em = Contextiva("http://127.0.0.1:8765", api_key="...")  # key optional local
    em.add("user-1", "Rina loves red saree, budget 3000 taka")
    em.search("user-1", "what does Rina like to buy?")
"""
import json, urllib.request, urllib.parse

class ContextivaError(Exception):
    pass

class Contextiva:
    def __init__(self, base_url="http://127.0.0.1:8765", api_key=None, timeout=30):
        self.base = base_url.rstrip("/"); self.api_key = api_key; self.timeout = timeout

    def _call(self, method, path, body=None):
        req = urllib.request.Request(self.base + path, method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Content-Type": "application/json",
                     **({"Authorization": f"Bearer {self.api_key}"} if self.api_key else {})})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            raise ContextivaError(f"{e.code}: {e.read().decode(errors='replace')}") from e

    def _ns(self, ns, action=""):
        return f"/v1/namespaces/{urllib.parse.quote(ns, safe='')}/{action}"

    def health(self): return self._call("GET", "/health")
    def add(self, namespace, content, metadata=None, custom_id=None, importance=None):
        return self._call("POST", self._ns(namespace, "memories"),
            {"content": content, "metadata": metadata, "custom_id": custom_id, "importance": importance})
    def add_messages(self, namespace, messages, metadata=None):
        return self._call("POST", self._ns(namespace, "episodes"), {"messages": messages, "metadata": metadata})
    def batch_add(self, namespace, items):
        return self._call("POST", self._ns(namespace, "batch"), {"items": items})
    def search(self, namespace, query, limit=5, mode="hybrid", filters=None, as_of=None):
        return self._call("POST", self._ns(namespace, "search"),
            {"query": query, "limit": limit, "mode": mode, "filters": filters, "as_of": as_of})["results"]
    def context(self, namespace, query="", limit=8):
        return self._call("POST", self._ns(namespace, "context"), {"query": query, "limit": limit})
    def profile(self, namespace): return self._call("GET", self._ns(namespace, "profile"))
    def list(self, namespace): return self._call("GET", self._ns(namespace, "memories"))["results"]
    def delete(self, namespace, memory_id):
        return self._call("DELETE", self._ns(namespace, f"memories/{urllib.parse.quote(memory_id, safe='')}"))
    def contradictions(self, namespace): return self._call("GET", self._ns(namespace, "contradictions"))["results"]
    def graph(self, namespace): return self._call("GET", self._ns(namespace, "graph"))
    def export(self, namespace): return self._call("GET", self._ns(namespace, "export"))
    def import_data(self, namespace, data, mode="merge"):
        return self._call("POST", self._ns(namespace, "import"), {"data": data, "mode": mode})
    def usage(self, namespace): return self._call("GET", self._ns(namespace, "usage"))

Evermind = Contextiva  # legacy alias (formerly Evermind)
