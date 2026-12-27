import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app import Store

class TestStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False); self.tmp.close()
        self.s = Store(self.tmp.name)
    def tearDown(self): os.unlink(self.tmp.name)

    def test_add_search_isolation(self):
        self.s.add("shop-a", "Customer Rina loves red saree, budget 3000 taka")
        self.s.add("shop-a", "Delivery in Chittagong takes two days")
        self.s.add("shop-b", "Rina in other shop loves blue shoes")
        hits = self.s.search("shop-a", "Rina saree budget")
        self.assertTrue(hits and "red saree" in hits[0]["content"])
        self.assertTrue(all(h["namespace"] == "shop-a" for h in hits))

    def test_bangla_search(self):
        self.s.add("user-1", "আমার মা লাল শাড়ি পছন্দ করেন")
        self.s.add("user-1", "আজ বৃষ্টি হচ্ছে চট্টগ্রামে")
        hits = self.s.search("user-1", "মা শাড়ি")
        self.assertTrue(hits and "শাড়ি" in hits[0]["content"])

    def test_upsert_and_delete_and_profile(self):
        a = self.s.add("u", "old fact", custom_id="fact-1")
        b = self.s.add("u", "new fact about tea", custom_id="fact-1")
        self.assertEqual(a["id"], b["id"])
        self.assertEqual(len(self.s.list("u")), 1)
        self.assertEqual(self.s.profile("u")["memory_count"], 1)
        self.assertTrue(self.s.delete("u", b["id"]))
        self.assertEqual(self.s.search("u", "tea"), [])

if __name__ == "__main__":
    unittest.main()

class TestExtraFeatures(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.NamedTemporaryFile(suffix=".db",delete=False); self.tmp.close()
        self.s=Store(self.tmp.name); self.t0=1_700_000_000
    def tearDown(self): os.unlink(self.tmp.name)

    def test_decay_importance_and_prune(self):
        old=self.s.add("u","random weather note",importance=0.1,created_at=self.t0)
        key=self.s.add("u","important: my name is Shamima, remember always",created_at=self.t0)
        self.assertGreater(key["importance"],0.8)
        later=self.t0+180*86400
        rep={m["id"]:m["effective_importance"] for m in self.s.decay_report("u",now=later)}
        self.assertLess(rep[old["id"]],0.05); self.assertGreater(rep[key["id"]],0.4)
        self.assertEqual(self.s.prune("u",0.05,dry_run=True,now=later)["count"],1)
        self.assertEqual(len(self.s.list("u")),2)  # dry run deletes nothing
        self.s.prune("u",0.05,dry_run=False,now=later)
        self.assertEqual([m["id"] for m in self.s.list("u")],[key["id"]])

    def test_contradiction_detection(self):
        self.s.add("u","Rina lives in Chittagong")
        hit=self.s.add("u","Rina lives in Dhaka")
        self.assertTrue(hit["contradictions"])
        self.s.add("u","Customer loves red saree")
        hit2=self.s.add("u","Customer hates red saree")
        self.assertTrue(hit2["contradictions"])
        self.assertGreaterEqual(len(self.s.contradictions("u")),2)
        ok=self.s.add("u","Delivery takes two days")
        self.assertEqual(ok["contradictions"],[])

    def test_time_travel(self):
        self.s.add("u","budget is 3000 taka",custom_id="b",created_at=self.t0)
        self.s.add("u","budget is 5000 taka",custom_id="b",created_at=self.t0+1000)
        past=self.s.search("u","budget taka",as_of=self.t0+500)
        now=self.s.search("u","budget taka",as_of=self.t0+2000)
        self.assertIn("3000",past[0]["content"]); self.assertIn("5000",now[0]["content"])
        self.assertEqual(len(self.s.list("u",as_of=self.t0-10)),0)

    def test_export_import_portable(self):
        self.s.add("a","budget is 3000 taka",custom_id="b",created_at=self.t0,importance=0.9)
        self.s.add("a","budget is 5000 taka",custom_id="b",created_at=self.t0+1000,importance=0.9)
        data=self.s.export("a"); self.assertEqual(data["format"],"contextiva.portable.v1")
        tmp2=tempfile.NamedTemporaryFile(suffix=".db",delete=False); tmp2.close()
        try:
            s2=Store(tmp2.name)
            self.assertEqual(s2.import_data(data,namespace="b")["imported"],1)
            self.assertIn("5000",s2.search("b","budget")[0]["content"])
            self.assertIn("3000",s2.search("b","budget",as_of=self.t0+500)[0]["content"])  # history portable
            with self.assertRaises(ValueError): s2.import_data({"format":"nope"})
        finally: os.unlink(tmp2.name)

class TestCompetitorFeatures(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.NamedTemporaryFile(suffix=".db",delete=False); self.tmp.close(); self.s=Store(self.tmp.name)
    def tearDown(self): os.unlink(self.tmp.name)
    def test_graph_blocks_context_episode(self):
        r=self.s.add_messages("u",[{"content":"Rina lives in Dhaka. Rina loves red saree. Short."}])
        self.assertEqual(r["added"],2)
        self.assertTrue(any(e["relation"]=="lives in" for e in self.s.graph("u")["edges"]))
        self.s.set_block("u","human","Rina, budget shopper")
        ctx=self.s.context("u","Rina saree"); self.assertIn("budget shopper",ctx["context"]); self.assertIn("saree",ctx["context"])
    def test_batch_filter_history_feedback_audit_usage_redact(self):
        self.s.batch_add("u",[{"content":"Tea preference is strong","metadata":{"type":"pref"}},{"content":"key sk-1234567890abcdef here","metadata":{"type":"secret"}}])
        self.assertEqual(len(self.s.search("u","tea",filters={"type":"pref"})),1)
        self.assertNotIn("sk-1234",self.s.list("u")[0]["content"]+self.s.list("u")[1]["content"])
        m=self.s.add("u","budget is 3000",custom_id="b"); self.s.add("u","budget is 5000",custom_id="b")
        self.assertEqual(len(self.s.history("u",m["id"])),2)
        self.assertTrue(self.s.add_feedback("u",m["id"],1)["ok"]); self.assertTrue(self.s.audit_log("u"))
        self.assertEqual(self.s.usage("u")["cost_usd"],0); self.assertIn("memories",self.s.consolidate("u")["summary"])
