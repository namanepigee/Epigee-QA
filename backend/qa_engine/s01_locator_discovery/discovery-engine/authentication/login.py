import re
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

PASSWORD_SELECTORS = ('input[type="password"]:visible', 'input[autocomplete="current-password"]:visible')
USERNAME_SELECTORS = (
    'input[autocomplete="username"]:visible', 'input[placeholder*="username" i]:visible',
    'input[aria-label*="username" i]:visible', 'input[type="email"]:visible',
    'input[autocomplete="email"]:visible', 'input[placeholder*="email" i]:visible',
    'input[type="text"]:visible', 'input:not([type]):visible'
)
PASSWORD_LOGIN_RE = re.compile(r'^\s*(login with password|log in with password|sign in with password)\s*$', re.I)
SUBMIT_LABELS = {"login", "log in", "sign in", "submit"}
AUTH_ERROR_RE = re.compile(r"(invalid (username|user name|email|password|credentials)|incorrect (username|password|credentials)|authentication failed|unable to log in|account is locked)", re.I)
VERIFICATION_RE = re.compile(r"(multi.factor|verification code|authenticator|captcha|one.time password|two.factor|enter the code)", re.I)

async def _unique_visible(page, selectors):
    for selector in selectors:
        loc = page.locator(selector)
        try:
            if await loc.count() == 1 and await loc.is_visible():
                return loc
        except Exception:
            continue
    return None

async def _find_password(page): return await _unique_visible(page, PASSWORD_SELECTORS)
async def _find_username(page): return await _unique_visible(page, USERNAME_SELECTORS)

async def _body_text(page):
    try: return (await page.locator('body').inner_text(timeout=3000))[:5000]
    except Exception: return ""

async def _find_submit_button(page):
    controls = page.locator("button:visible, input[type='submit']:visible, [role='button']:visible")
    found = []
    for i in range(await controls.count()):
        loc = controls.nth(i)
        try:
            label = await loc.evaluate("el => (el.getAttribute('aria-label') || el.innerText || el.value || el.title || '').replace(/\\s+/g,' ').trim()")
            if " ".join(label.lower().split()) in SUBMIT_LABELS:
                found.append(loc)
        except Exception: pass
    return found[0] if len(found) == 1 else None

async def attempt_password_login(page, settings):
    print("[AUTH] Checking password login...", flush=True)
    password = await _find_password(page)
    if password is None:
        choice = page.get_by_role('button', name=PASSWORD_LOGIN_RE)
        try:
            if await choice.count() == 1 and await choice.is_visible() and await choice.is_enabled():
                print("[AUTH] Expanding password login...", flush=True)
                await choice.click(timeout=settings.action_timeout_ms)
                await page.wait_for_function("""() => { const e=document.querySelector('input[type=password]'); if(!e)return false; const r=e.getBoundingClientRect(); return r.width>0&&r.height>0; }""", timeout=12000)
        except Exception as exc:
            print(f"[AUTH] Could not expand password login: {type(exc).__name__}", flush=True)
        password = await _find_password(page)
    if password is None:
        body = await _body_text(page)
        if not any(x in body.lower() for x in ('log in to your account','login with password','sign in with microsoft','enter your username')):
            return {"status":"already_authenticated", "reason":"No login form or login-page indicators were found."}
        return {"status":"not_a_password_login_page", "reason":"Login page found, but no visible password field was identified."}

    username = await _find_username(page)
    submit = await _find_submit_button(page)
    if username is None or submit is None:
        return {"status":"needs_manual_review", "reason":"Could not uniquely identify username field and Login button."}
    if not settings.username or not settings.password:
        return {"status":"credentials_missing", "reason":"APP_USERNAME and/or APP_PASSWORD are not configured."}

    # Reacquire locators after filling: reactive forms can replace their DOM nodes.
    await username.fill(settings.username)
    password = await _find_password(page)
    if password is None: return {"status":"login_form_changed", "reason":"Password field disappeared after username entry."}
    await password.fill(settings.password)
    submit = await _find_submit_button(page)
    if submit is None: return {"status":"login_button_not_unique", "reason":"Login button could not be uniquely reacquired after filling."}

    try:
        await submit.wait_for(state='visible', timeout=5000)
        await page.wait_for_function("""() => [...document.querySelectorAll('button,input[type=submit],[role=button]')].some(e => {
          const t=(e.getAttribute('aria-label')||e.innerText||e.value||e.title||'').replace(/\\s+/g,' ').trim().toLowerCase();
          return ['login','log in','sign in','submit'].includes(t) && !e.disabled && e.getAttribute('aria-disabled')!=='true';
        })""", timeout=10000)
    except PlaywrightTimeoutError:
        return {"status":"submit_still_disabled", "reason":"Login remained disabled after both credentials were filled."}

    before_url = page.url
    # Instrument the actual DOM event. This distinguishes a Playwright click from
    # an application submit/navigation that failed to follow it.
    await page.evaluate("""() => { window.__discoveryLoginEvents={click:false,submit:false};
      document.addEventListener('click', e => { const t=e.target.closest('button,input[type=submit],[role=button]');
        if(t){const s=(t.getAttribute('aria-label')||t.innerText||t.value||t.title||'').trim().toLowerCase();
          if(['login','log in','sign in','submit'].includes(s)) window.__discoveryLoginEvents.click=true;}}, true);
      document.addEventListener('submit', () => window.__discoveryLoginEvents.submit=true, true);
    }""")
    try:
        print("[AUTH] Clicking the enabled Login button...", flush=True)
        await submit.click(timeout=settings.action_timeout_ms, no_wait_after=True)
    except Exception as exc:
        return {"status":"login_submit_failed", "reason":f"Playwright could not click Login ({type(exc).__name__}).", "url_before_submit":before_url, "url_after_submit":page.url}

    # Allow the click handler to initiate the authentication request, then wait
    # for the SPA/full-page URL transition. Never ask the user to click manually.
    try: await page.wait_for_timeout(800)
    except Exception: pass
    events = await page.evaluate("window.__discoveryLoginEvents || {click:false,submit:false}")
    try:
        await page.wait_for_url(lambda u: str(u) != before_url, timeout=30000, wait_until='domcontentloaded')
    except PlaywrightTimeoutError: pass
    changed = page.url != before_url
    try: await page.wait_for_timeout(1200)
    except Exception: pass
    body = await _body_text(page)
    if VERIFICATION_RE.search(body):
        return {"status":"needs_manual_review", "reason":"MFA/CAPTCHA/verification was detected; automation stopped safely.", "url_before_submit":before_url, "url_after_submit":page.url, "login_events":events}
    if AUTH_ERROR_RE.search(body):
        return {"status":"login_failed", "reason":"The application displayed an authentication error.", "url_before_submit":before_url, "url_after_submit":page.url, "login_events":events}
    if not changed:
        return {"status":"login_not_confirmed", "reason":"Login click was dispatched but no URL transition occurred. Check click/submit events and application response; discovery was not started.", "url_before_submit":before_url, "url_after_submit":page.url, "login_events":events, "login_form_still_visible":bool(await _find_password(page))}
    if await _find_password(page):
        return {"status":"login_not_confirmed", "reason":"URL changed but password form remains visible.", "url_before_submit":before_url, "url_after_submit":page.url, "login_events":events}
    print(f"[AUTH] Confirmed URL transition: {before_url} -> {page.url}", flush=True)
    return {"status":"completed", "reason":"Login click was dispatched, URL changed, and password form disappeared.", "url_before_submit":before_url, "url_after_submit":page.url, "login_events":events}
