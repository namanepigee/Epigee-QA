"""A slow single-page app (login, then a dashboard that renders ~3 s late with a sidebar menu) must be discovered
from just the base URL: the sidebar screens are found, not only the login page. Skipped without Chromium."""
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

APP = """<!doctype html><meta charset=utf-8><body><div id=root></div><script>
const logged=()=>document.cookie.includes('sid=1');
function login(){root.innerHTML='<form id=f><input id=u aria-label=Username><input id=p type=password aria-label=Password><button type=submit>Login</button></form>';
 f.onsubmit=e=>{e.preventDefault();document.cookie='sid=1;path=/';history.pushState({},'','/dashboard');route()}}
function shell(inner){root.innerHTML='<header><button>Profile</button></header><nav><a href="/dashboard">Dashboard</a><a href="/sla">SLA Table</a><a href="/users">Users</a></nav><main>'+inner+'</main>'}
function route(){ if(!logged()){login();return}
 root.innerHTML='<header><button>Profile</button></header><p>Loading...</p>';
 setTimeout(()=>{ const p=location.pathname;
  if(p==='/sla') shell('<h1>SLA Table</h1><button>Add</button><table><tr><th>ID</th></tr><tr><td>1</td></tr></table>');
  else if(p==='/users') shell('<h1>Users</h1><button>Invite</button>');
  else shell('<h1>Dashboard</h1>');},3000)}
addEventListener('popstate',route);document.addEventListener('click',e=>{const a=e.target.closest('a[href]');if(a){e.preventDefault();history.pushState({},'',a.getAttribute('href'));route()}});
route();</script>"""


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.send_header("Content-Type", "text/html"); self.end_headers(); self.wfile.write(APP.encode())

    def log_message(self, *a):
        pass


def test_slow_spa_is_crawled_from_the_base_url():
    from qa_engine.s01_locator_discovery.service import discover
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}/"
    try:
        with tempfile.TemporaryDirectory() as d:
            try:
                result = discover(Path(d), start_url=base, username="qa", password="pw", max_pages=10)
            except Exception as e:  # noqa: BLE001
                if "Executable doesn't exist" in str(e) or "playwright install" in str(e):
                    pytest.skip("Chromium is not installed")
                raise
            urls = list(result.pages)
            sla = [v for k, v in result.pages.items() if k.rstrip("/").endswith("/sla")]
            assert sla, urls
            assert len(sla[0]["elements"]) >= 2
    finally:
        srv.shutdown()


def test_timeout_keeps_the_pages_captured_so_far(monkeypatch):
    """A run that hits the time limit still returns the pages it saved (it used to throw them all away)."""
    from qa_engine.s01_locator_discovery import service as svc

    def fake_run_main(cwd, engine_env, timeout_s):
        if engine_env.get("MAX_PAGES") == "0":
            return {"status": "completed"}
        raise svc.DiscoveryTimeout("The discovery run took longer than 1 minutes and was stopped.")

    docs = {"http://x/": {"page": {"page_type": "authentication"}}, "http://x/sla": {"page": {"page_type": "listing_table"}}}
    monkeypatch.setattr(svc, "_run_main", fake_run_main)
    monkeypatch.setattr(svc, "read_pages", lambda *a, **k: {"urls": list(docs), "pages": docs})
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "discovery").mkdir()
        result = svc.discover(Path(d), start_url="http://x/sla", username="u", password="p", max_pages=8)
    assert result.status == "partial" and "http://x/sla" in result.pages
    assert any("kept" in n for n in result.notes)
