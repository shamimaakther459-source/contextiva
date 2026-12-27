import json, os, subprocess, sys, tempfile, threading, unittest
from http.server import ThreadingHTTPServer
ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT); sys.path.insert(0, os.path.join(ROOT, "sdk", "python"))
sys.path.insert(0, os.path.join(ROOT, "connectors"))
import app as appmod
from app import Store
from embeddings import embed, cosine, semantic_score

class TestSemantic(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False); self.tmp.close()
        self.s = Store(self.tmp.name)
    def tearDown(self): os.unlink(self.tmp.name)
    def test_concept_bridge_no_shared_words(self):
        self.assertGreater(semantic_score("mom", "mother"), 0.3)
        self.assertGreater(semantic_score("মা", "আম্মা পছন্দ"), 0.1)
        self.assertLess(semantic_score("mom", "quantum rocket fuel"), 0.08)
    def test_semantic_search_finds_meaning(self):
        self.s.add("u", "Her mother prefers affordable clothes")
        self.s.add("u", "Delivery truck schedule for Tuesday")
        hits = self.s.search("u", "what does mom like to buy cheap", mode="semantic")
        self.assertTrue(hits and "mother" in hits[0]["content"])
        self.assertIn("semantic_score", hits[0])
        # lexical alone cannot bridge mom->mother / cheap->affordable
        lex = self.s.search("u", "mom cheap", mode="lexical")
        self.assertEqual(lex, [])
    def test_hybrid_keeps_exact_match_first(self):
        self.s.add("u", "Customer Rina loves red saree, budget 3000 taka")
        self.s.add("u", "Her mother prefers affordable clothes")
        hits = self.s.search("u", "Rina saree budget")
        self.assertIn("red saree", hits[0]["content"])

class TestMCP(unittest.TestCase):
    def test_mcp_stdio_roundtrip(self):
        tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False); tmp.close()
        msgs = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params":
                {"name": "contextiva_add", "arguments": {"namespace": "u", "content": "Rina loves red saree"}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params":
                {"name": "contextiva_search", "arguments": {"namespace": "u", "query": "what does Rina like"}}},
        ]
        env = {**os.environ, "CONTEXTIVA_DB": tmp.name}
        p = subprocess.run([sys.executable, os.path.join(ROOT, "mcp_server.py")],
                           input="\n".join(json.dumps(m) for m in msgs),
                           capture_output=True, text=True, env=env, timeout=30)
        os.unlink(tmp.name)
        self.assertEqual(p.returncode, 0, p.stderr)
        out = [json.loads(l) for l in p.stdout.strip().splitlines()]
        self.assertEqual(len(out), 4)
        self.assertEqual(out[0]["result"]["serverInfo"]["name"], "contextiva")
        self.assertGreaterEqual(len(out[1]["result"]["tools"]), 8)
        self.assertFalse(out[2]["result"]["isError"])
        self.assertIn("red saree", out[3]["result"]["content"][0]["text"])

class TestSDKAndConnectors(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False); cls.tmp.close()
        appmod.STORE = Store(cls.tmp.name)
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), appmod.Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); os.unlink(cls.tmp.name)
    def test_python_sdk_live(self):
        from contextiva import Contextiva
        em = Contextiva(f"http://127.0.0.1:{self.port}")
        self.assertTrue(em.health()["ok"])
        em.add("sdk-u", "Her mother prefers affordable clothes")
        hits = em.search("sdk-u", "mom cheap buy", mode="semantic")
        self.assertTrue(hits and "mother" in hits[0]["content"])
        self.assertEqual(em.profile("sdk-u")["memory_count"], 1)
        self.assertEqual(em.export("sdk-u")["format"], "contextiva.portable.v1")
    def test_connector_ingest_dedupe(self):
        from contextiva import Contextiva
        from sources import NotionConnector
        em = Contextiva(f"http://127.0.0.1:{self.port}")
        conn = NotionConnector(em)
        docs = NotionConnector.normalize([{"id": "p1", "title": "Notes", "url": "https://x",
            "blocks": [{"plain_text": "Rina lives in Dhaka and loves red saree. " * 30}]}])
        r1 = conn.ingest_documents("conn-u", docs)
        r2 = conn.ingest_documents("conn-u", docs)  # re-sync: update, no dupes
        self.assertGreaterEqual(r1["chunks"], 2)
        self.assertEqual(len(em.list("conn-u")), r1["chunks"])
        hits = em.search("conn-u", "Rina saree", filters={"source": "notion"})
        self.assertTrue(hits)

if __name__ == "__main__":
    unittest.main()
