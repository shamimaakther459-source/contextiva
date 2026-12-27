"""PWA (mobile app) tests, Dec 22 2026 — Shamima: "app-o banai felo".

Pins: installable manifest (name/start_url/display/icons incl. maskable),
real icon files at declared sizes, service worker that caches the shell but
NEVER the API, install prompt + iOS instructions, on-phone persistence
(localStorage, survives reload), no password field, every page wired to the
manifest, server allowlist + content types for PWA files.
"""
import json, os, struct, unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")
SITE = os.path.join(ROOT, "site")
PAGES = ["index.html", "pricing.html", "docs.html", "dashboard.html",
         "login.html", "signup.html", "app.html"]

def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()

def png_size(path):
    with open(path, "rb") as f:
        head = f.read(24)
    assert head[:8] == b"\x89PNG\r\n\x1a\n", path
    return struct.unpack(">II", head[16:24])

class TestPwa(unittest.TestCase):
    def test_manifest_installable(self):
        m = json.loads(read(SITE, "manifest.webmanifest"))
        self.assertEqual(m["short_name"], "Contextiva")
        self.assertEqual(m["start_url"], "app.html")
        self.assertEqual(m["display"], "standalone")
        self.assertEqual(m["theme_color"], "#090B10")  # Obsidian Electric Blue bg
        sizes = {(i["sizes"], i.get("purpose", "any")) for i in m["icons"]}
        self.assertIn(("192x192", "any"), sizes)
        self.assertIn(("512x512", "any"), sizes)
        self.assertIn(("512x512", "maskable"), sizes)

    def test_icons_exist_at_declared_sizes(self):
        m = json.loads(read(SITE, "manifest.webmanifest"))
        for icon in m["icons"]:
            w, h = map(int, icon["sizes"].split("x"))
            self.assertEqual(png_size(os.path.join(SITE, icon["src"])), (w, h),
                             icon["src"])

    def test_service_worker_caches_shell_never_api(self):
        sw = read(SITE, "sw.js")
        for f in ["app.html", "manifest.webmanifest", "icon-192.png"]:
            self.assertIn(f, sw)
        self.assertIn("startsWith('/v1/')", sw)      # API bypass
        self.assertIn("'/health'", sw)
        self.assertIn("skipWaiting", sw)
        self.assertIn("clients.claim", sw)

    def test_app_install_prompt_and_ios_instructions(self):
        s = read(SITE, "app.html")
        self.assertIn("beforeinstallprompt", s)
        self.assertIn("Add to Home Screen", s)        # iOS has no prompt
        self.assertIn('rel="manifest"', s)
        self.assertIn("apple-touch-icon", s)
        self.assertIn("serviceWorker.register('sw.js')", s)

    def test_app_persists_on_phone_and_no_password(self):
        s = read(SITE, "app.html")
        # Persistence/search live in the shared store both pages load.
        self.assertIn('<script src="contextiva-memory.js"></script>', s)
        shared = read(SITE, "contextiva-memory.js")
        self.assertIn("contextiva_memories_", shared)   # survives reload/close
        self.assertIn("localStorage.setItem(KEY", shared)
        self.assertIn("contextiva.portable.v1", s)      # export, no lock-in
        self.assertIn(r"[^\p{L}\p{M}\p{N}]+", shared)  # Bangla search split
        self.assertIn("don’t have that in memory yet", s)  # honest unknown
        self.assertNotIn('type="password"', s)
        self.assertIn("Wakthi Anam Sakin", s)

    def test_every_page_wired_to_manifest(self):
        for p in PAGES:
            s = read(SITE, p)
            self.assertIn('rel="manifest"', s, p)
            self.assertIn('name="theme-color"', s, p)

    def test_server_serves_pwa_files_with_types(self):
        app = read(ROOT, "app.py")
        for f in ["app.html", "manifest.webmanifest", "sw.js",
                  "icon-192.png", "icon-512.png", "icon-maskable-512.png"]:
            self.assertIn(f'"{f}"', app, f)
        self.assertIn("application/manifest+json", app)
        self.assertIn('"png": "image/png"', app)

if __name__ == "__main__":
    unittest.main()
