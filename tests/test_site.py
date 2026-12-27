"""Regression tests for the Contextiva website (normal-user faults, Dec 22 2026).

Each test pins a fault a normal user actually hit, so it cannot recur:
fake MOST PICKED claim, demo answering unknown questions with a wrong
memory, Muse AI missing, mobile nav unreachable, pricing table clipped,
unassociated form labels / positional input access, silent empty
add/search, missing export, stray </style> in CSS, hardcoded API origin,
shared user-1 namespace, Bangla demo search split on \\W.
"""
import os, re, unittest

SITE = os.path.join(os.path.dirname(__file__), "..", "site")
PAGES = ["index.html", "pricing.html", "docs.html", "dashboard.html",
         "login.html", "signup.html"]

def read(name):
    with open(os.path.join(SITE, name), encoding="utf-8") as f:
        return f.read()

class TestSiteRegressions(unittest.TestCase):
    def test_no_fake_most_picked_claim(self):
        for p in PAGES:
            self.assertNotIn("MOST PICKED", read(p), p)

    def test_claude_ai_present_with_logo_and_demo_model(self):
        s = read("index.html")
        self.assertIn("Muse AI", s)
        self.assertIn('data-model="Muse AI"', s)
        for name in ["ChatGPT", "Gemini", "Claude", "Grok", "DeepSeek",
                     "Copilot", "Perplexity", "Cursor"]:
            self.assertIn(name, s)

    def test_demo_unknown_question_no_wrong_fallback(self):
        s = read("index.html")
        self.assertNotIn("memories[memories.length-1]", s)
        self.assertIn("don’t have that in memory yet", s)

    def test_mobile_nav_reachable_every_page(self):
        for p in PAGES:
            self.assertIn("menu-btn", read(p), p)
        self.assertIn("nav .links.open", read("style.css"))
        self.assertIn("nav .links.open", read("index.html"))

    def test_pricing_table_scrollable_not_clipped(self):
        self.assertIn("tablewrap", read("pricing.html"))
        self.assertIn(".tablewrap{overflow-x:auto", read("style.css"))

    def test_auth_labels_associated_and_named_access(self):
        for p in ["login.html", "signup.html"]:
            s = read(p)
            self.assertIn('for="name"', s, p)
            self.assertIn('for="email"', s, p)
            self.assertIn("elements.name", s, p)
            self.assertNotIn("inputs[0]", s, p)  # positional = shift fault
            self.assertNotIn('type="password"', s, p)

    def test_dashboard_empty_feedback_and_export(self):
        s = read("dashboard.html")
        self.assertIn("Type a memory first", s)
        self.assertIn("Type a question first", s)
        self.assertIn('id="export-btn"', s)
        self.assertIn("contextiva.portable.v1", s)

    def test_dashboard_api_origin_and_namespace_isolation(self):
        s = read("dashboard.html")
        self.assertIn("location.origin", s)
        self.assertIn("d.service==='Contextiva'", s)  # no SPA-fallback false positive
        # Namespace isolation lives in the shared store the page loads.
        self.assertIn('<script src="contextiva-memory.js"></script>', s)
        self.assertIn("nsFor(demoUser)", read("contextiva-memory.js"))
        self.assertNotIn("namespaces/user-1'", s)

    def test_dashboard_bangla_demo_search_unicode_split(self):
        s = read("dashboard.html")
        self.assertIn('<script src="contextiva-memory.js"></script>', s)
        shared = read("contextiva-memory.js")
        self.assertIn(r"[^\p{L}\p{M}\p{N}]+", shared)
        self.assertNotIn(r"split(/\W+/)", s + shared)

    def test_css_has_no_stray_style_tag(self):
        self.assertNotIn("</style>", read("style.css"))

    def test_all_internal_links_resolve(self):
        for p in PAGES:
            for href in re.findall(r'href="([^"#]+?\.html)(?:#[^"]*)?"', read(p)):
                self.assertTrue(os.path.exists(os.path.join(SITE, href)),
                                f"{p} -> {href}")

    def test_credit_present_every_page(self):
        for p in PAGES:
            self.assertIn("Wakthi Anam Sakin", read(p), p)

if __name__ == "__main__":
    unittest.main()
