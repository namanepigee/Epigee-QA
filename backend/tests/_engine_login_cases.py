"""Runs the discovery engine's login code against small login pages in a real (headless) browser and prints JSON.
Run as a separate process: the engine's modules are imported from its own folder (as main.py does)."""
import asyncio
import json
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent / "qa_engine" / "s01_locator_discovery" / "discovery-engine"
sys.path.insert(0, str(ENGINE))

from playwright.async_api import async_playwright  # noqa: E402

from authentication.login import attempt_password_login  # noqa: E402
from config import Settings  # noqa: E402
from intelligence.providers import make_locator_resolver, make_planner  # noqa: E402

SIGNED_IN = "document.body.innerHTML='<h1>Dashboard</h1>'"
CHECK = "(document.getElementById('u').value==='qa'&&document.getElementById('p').value==='pw')"
FAIL = "document.getElementById('err').hidden=false"

PAGES = {
    # label with an arrow, a social button and a search box on the same page (the original code gave up here)
    "arrow_label_and_social_button": f"""<input aria-label="Search site"><form id=f><input id=u aria-label=Username><input id=p type=password aria-label=Password>
        <button type=submit>Sign In →</button></form><button>Sign in with Google</button><p id=err hidden>Invalid password</p>
        <script>f.onsubmit=e=>{{e.preventDefault(); if({CHECK}) {SIGNED_IN}; else {FAIL}}}</script>""",
    # the form's own <input type=submit> with an unusual label
    "input_submit_with_other_label": f"""<form id=f><input id=u placeholder=Email type=text><input id=p type=password>
        <input type=submit value="Go"></form><p id=err hidden>Invalid password</p>
        <script>f.onsubmit=e=>{{e.preventDefault(); if({CHECK}) {SIGNED_IN}; else {FAIL}}}</script>""",
    # no button at all: Enter in the password field submits the form
    "no_button_enter_submits": f"""<form id=f><input id=u autocomplete=username><input id=p type=password></form><p id=err hidden>Invalid password</p>
        <script>p.onkeydown=e=>{{if(e.key==='Enter'){{ if({CHECK}) {SIGNED_IN}; else {FAIL} }}}}</script>""",
    # submit disabled until both fields are filled
    "submit_enabled_after_typing": f"""<form id=f><input id=u aria-label=Username><input id=p type=password><button id=b type=submit disabled>Continue</button></form>
        <p id=err hidden>Invalid password</p><script>const t=()=>b.disabled=!(u.value&&p.value);u.oninput=t;p.oninput=t;
        f.onsubmit=e=>{{e.preventDefault(); if({CHECK}) {SIGNED_IN}; else {FAIL}}}</script>""",
    # wrong password: the page shows an error, which must be reported (not treated as success)
    "wrong_password_is_reported": """<form id=f><input id=u aria-label=Username><input id=p type=password><button type=submit>Login</button></form>
        <p id=err hidden>Invalid username or password</p><script>f.onsubmit=e=>{e.preventDefault(); err.hidden=false}</script>""",
}


async def main():
    out = {}
    settings = Settings().with_overrides(username="qa", password="pw", action_timeout_ms=5000)
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        for name, html in PAGES.items():
            page = await browser.new_page()
            await page.set_content("<!doctype html><meta charset=utf-8><body>" + html + "</body>")
            r = await attempt_password_login(page, settings)
            out[name] = r.get("status") if len(sys.argv) < 2 else r
            await page.close()
        await browser.close()
    none = Settings().with_overrides(llm_provider="none")
    out["no_llm_plan"] = await make_planner(none).plan({"elements": []}, [], candidate_elements=[{"index": 0}])
    out["no_llm_resolve"] = await make_locator_resolver(none).resolve([{"index": 0}])
    print(json.dumps(out))


asyncio.run(main())
