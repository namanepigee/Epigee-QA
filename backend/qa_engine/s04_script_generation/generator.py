"""
Deterministic test case -> Python Playwright (pytest) test converter. No AI: every line comes from the test case and the
Locator Registry, so the same input always gives the same script. Anything that cannot be resolved is listed as a gap
(and the test stops there with pytest.skip, reported as "blocked") instead of being guessed.

Generated code uses Playwright's sync API inside pytest:
    with step('3. click: Save the policy'):
        L.policyEntrySavePolicyButton(page).click()
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Optional

from qa_engine.s02_locator_registry import Locator, LocatorRegistry, RegistryElement, RegistryScreen, resolve_target

STOP = {
    "the", "a", "an", "to", "on", "for", "of", "and", "in", "is", "are", "be", "from", "with", "as", "by", "at", "that", "it",
    "screen", "page", "verify", "click", "select", "enter", "navigate", "open", "assert", "user", "should", "button", "all",
    "then", "into", "any", "each", "displayed", "display", "displays", "exist", "exists", "present", "visible", "shown", "see", "check",
}


def _stem(t: str) -> str:
    if t.endswith("ies") and len(t) > 4:
        return t[:-3] + "y"
    if t.endswith("s") and len(t) > 3:
        return t[:-1]
    return t


# short forms people use on screens ("Acc. No.", "Amt", "Qty") and the full word a test case uses for them
ABBREVIATIONS = {"no": "number", "nr": "number", "num": "number", "nbr": "number", "acc": "account", "acct": "account",
                 "amt": "amount", "qty": "quantity", "dt": "date", "desc": "description", "addr": "address"}


def tokens(text: str) -> set[str]:
    t = re.sub(r"[^a-z0-9]+", " ", (text or "").lower().replace("#", " number "))
    return {ABBREVIATIONS.get(w, _stem(w)) for w in t.split(" ") if w and w not in STOP}


def _token_eq(a: str, b: str) -> bool:
    return a == b or (len(a) >= 3 and len(b) >= 3 and (a.startswith(b) or b.startswith(a)))


def _coverage(text: set[str], names: set[str]) -> float:
    """Share of `names` tokens found in `text` tokens (prefix-tolerant)."""
    if not names:
        return 0.0
    hit = sum(1 for n in names if any(_token_eq(n, t) for t in text))
    return hit / len(names)


def q(s: str) -> str:
    """A single-quoted Python string literal on one line."""
    return "'" + str(s).replace("\\", "\\\\").replace("'", "\\'").replace("\r\n", " ").replace("\n", " ").replace("\r", " ") + "'"


ID_RE = re.compile(r"\b[A-Za-z]{2,6}[-_]\d{2,}\b")

ACTION_TYPES = {
    "click": ["button", "link", "tab"], "fill": ["input"], "select": ["select"],
    "check": ["checkbox"], "uncheck": ["checkbox"], "hover": ["button", "link", "tab"],
}


@dataclass
class GenStep:
    stepNumber: int
    action: str
    description: Optional[str] = None
    expectedResult: Optional[str] = None
    inputData: Any = None
    locator: Optional[dict[str, Any]] = None


@dataclass
class GenTestCase:
    stableCode: str
    title: str
    steps: list[GenStep]
    type: Optional[str] = None
    priority: Optional[str] = None
    description: Optional[str] = None
    preConditions: list[str] = field(default_factory=list)
    testData: list[dict[str, str]] = field(default_factory=list)


@dataclass
class AssertSlot:
    """A verification step the AI may write a better check line for. The default line is always kept as the fallback."""
    id: str  # "TC-001#4"
    stableCode: str
    stepNumber: int
    screenName: Optional[str]
    description: str
    expectedResult: str
    defaultLines: list[str]
    testData: list[dict[str, str]]


def _camel(text: str) -> str:
    parts = [p for p in re.sub(r"[^A-Za-z0-9]+", " ", text).strip().split(" ") if p]
    out = "".join(p.lower() if i == 0 else p[:1].upper() + p[1:] for i, p in enumerate(parts))
    return out if re.match(r"^[A-Za-z_]", out) else f"el{out}"


_CONTAINER_ROLES = {"listbox", "menu", "menubar", "tree", "tablist", "radiogroup", "group", "toolbar", "grid", "table", "list"}


def locator_call(scope: str, l: Locator, value: str) -> str:
    v = value
    if l.strategy == "role":
        # row actions repeat on every row of a grid, so a menu item means the first row's
        # a list, menu or grid is not named by its content: discovery read the joined option texts as its name, which no browser
        # reports as the accessible name of the container, so such a long name would never match
        if l.role in _CONTAINER_ROLES and len(v or "") >= 40:
            v = ""
        name = f", name={q(v)}" if v else ""
        first = ".first" if l.role == "menuitem" else ""
        return f"{scope}.get_by_role({q(l.role or 'button')}{name}){first}"
    if l.strategy == "label":
        return f"{scope}.get_by_label({q(v)})"
    if l.strategy == "text":
        return f"{scope}.get_by_text({q(v)})"
    if l.strategy == "placeholder":
        return f"{scope}.get_by_placeholder({q(v)})"
    if l.strategy == "testid":
        return f"{scope}.get_by_test_id({q(v)})"
    return f"{scope}.locator({q(v)})"


def _fill_params(v: str, params: dict[str, str]) -> str:
    return re.sub(r"\{\{(\w+)\}\}", lambda m: params.get(m.group(1), ""), v)


def element_expr(el: RegistryElement, params: dict[str, str]) -> str:
    scope = "page"
    if el.within is not None:
        scope = locator_call("page", el.within, _fill_params(el.within.value, params))
    return locator_call(scope, el.locator, _fill_params(el.locator.value, params))


class HandleBook:
    """The shared locator block at the top of the generated test file. Every handle is written once as a function of
    the page, so a changed locator is fixed in one place. Only elements without {{placeholders}} get a handle."""

    def __init__(self, registry: LocatorRegistry):
        self._name_of: dict[int, str] = {}
        self._el_of: dict[str, tuple[RegistryElement, str]] = {}
        self._touched: set[str] = set()
        for s in registry.screens:
            for el in s.elements:
                if el.params or el.status == "failed":
                    continue
                base = _camel(f"{s.name} {el.name}")
                name, i = base, 2
                while name in self._el_of:
                    name = f"{base}{i}"
                    i += 1
                self._name_of[id(el)] = name
                self._el_of[name] = (el, s.name)

    def use(self, el: RegistryElement) -> Optional[str]:
        n = self._name_of.get(id(el))
        if n:
            self._touched.add(n)
        return n

    def touch_by_name(self, name: str) -> bool:
        if name not in self._el_of:
            return False
        self._touched.add(name)
        return True

    def has(self, name: str) -> bool:
        return name in self._el_of

    def candidates(self, screen_name: Optional[str], text: str, limit: int = 12) -> list[dict[str, str]]:
        """Handles on a screen, best matches for a text first (what the AI may reference)."""
        t = tokens(text)
        scored = []
        for name, (el, screen) in self._el_of.items():
            if screen_name and screen != screen_name:
                continue
            score = max([_coverage(t, tokens(el.name)), *[_coverage(t, tokens(a)) for a in el.aliases], 0.0])
            score += 0.05 if el.type in ("grid", "text") else 0
            scored.append((-score, name, {"name": name, "label": f"{screen} > {el.name}", "type": el.type}))
        scored.sort(key=lambda x: (x[0], x[1]))
        return [c for _, _, c in scored[:limit]]

    @property
    def used_count(self) -> int:
        return len(self._touched)

    def render(self) -> str:
        """The `class L` block, or '' when nothing is used."""
        names = sorted(self._touched)
        if not names:
            return ""
        rows = []
        for n in names:
            el, _ = self._el_of[n]
            note = f"  # inferred{': ' + el.note if el.note else ''}" if el.status == "inferred" else ""
            rows.append(f"    @staticmethod\n    def {n}(page: Page) -> Locator:{note}\n        return {element_expr(el, {})}\n")
        return ("class L:\n    \"\"\"Locators from the locator file. Fix a locator here once and every test that uses it is fixed.\"\"\"\n\n"
                + "\n".join(rows) + "\n")


@dataclass
class _Ctx:
    registry: LocatorRegistry
    tc: GenTestCase
    used_data: set[str] = field(default_factory=set)
    filled: list[str] = field(default_factory=list)
    handles: Optional[HandleBook] = None
    last_el: Optional[RegistryElement] = None  # the element the step being rendered resolved to
    missing_input: bool = False  # the case is about leaving something out ("without a file", "no type selected")
    entered: bool = False  # a step already typed, chose or attached something (what usually enables a greyed-out button)


_DISABLED_WORDS = re.compile(r"\b(disabled?|greyed[\s-]?out|grayed[\s-]?out|inactive|not\s+(clickable|enabled)|cannot\s+(be\s+)?click\w*|can'?t\s+click|unclickable)\b", re.I)


def _says_disabled(ctx: "_Ctx", step: "GenStep") -> bool:
    """True only when the step, its expected result or the case title/description explicitly talks about a disabled control."""
    tc = ctx.tc
    text = " ".join([step.description or "", step.expectedResult or "", tc.title or "", tc.description or ""])
    if re.search(r"\b(no longer|not|isn'?t)\s+(disabled|greyed[\s-]?out|grayed[\s-]?out|inactive)\b", text, re.I):
        return False
    return bool(_DISABLED_WORDS.search(text))


def _ref(ctx: _Ctx, el: RegistryElement, params: dict[str, str]) -> str:
    """Inline locator, or the shared handle when the script is built with a locator block."""
    if ctx.handles is not None and not el.params:
        n = ctx.handles.use(el)
        if n:
            return f"L.{n}(page)"
    return element_expr(el, params)


def _mapped_element(registry: LocatorRegistry, step: GenStep) -> Optional[RegistryElement]:
    """The test case already named the element ("Screen > Element"); trust that mapping when the registry still has it."""
    d = (step.locator or {}).get("description")
    if not d or ">" not in d or d.startswith("UNMAPPED"):
        return None
    r = resolve_target(registry, d)
    return r.element if r else None


def _best_screen(registry: LocatorRegistry, text: str) -> Optional[tuple[RegistryScreen, float]]:
    t = tokens(text)
    best: Optional[tuple[RegistryScreen, float]] = None
    for s in registry.screens:
        for name in [s.name, *s.aliases]:
            nt = tokens(name)
            score = _coverage(t, nt)
            if score >= 0.6 and (best is None or score > best[1] or (score == best[1] and len(nt) > len(tokens(best[0].name)))):
                best = (s, score)
    return best


def _best_element(screens: list[RegistryScreen], text: str, action: str) -> Optional[RegistryElement]:
    t = tokens(text)
    wanted = ACTION_TYPES.get(action)
    best: Optional[tuple[RegistryElement, float]] = None
    tied = False
    for si, screen in enumerate(screens):
        for el in screen.elements:
            if el.status == "failed":
                continue
            base, size = 0.0, 0
            for name in [el.name, *el.aliases]:
                nt = tokens(name)
                c = _coverage(t, nt)
                if c > base or (c == base and len(nt) > size):
                    base, size = c, len(nt)
            if base < 0.6:
                continue
            # fill/select/check can only act on the right kind of control; never reinterpret a checkbox as an input
            if wanted and action in ("fill", "select", "check", "uncheck") and el.type not in wanted:
                if not (action in ("check", "uncheck") and el.type == "grid" and re.search(r"\b(row|rows|transaction|transactions|record|records|grid)\b", text, re.I)):
                    continue
            score = base + size * 0.01 - si * 0.05  # first screen in the list = the current screen
            if wanted:
                score += 0.25 if el.type in wanted else -0.25
            if best is None or score > best[1] + 1e-9:
                best, tied = (el, score), False
            elif abs(score - best[1]) <= 1e-9:
                tied = True  # two elements fit equally well: never pick one by position
    return best[0] if best and not tied else None


def _split_key(key: str) -> str:
    return re.sub(r"([a-z])([A-Z])", r"\1 \2", key.replace("_", " "))


def _data_for(ctx: _Ctx, el: Optional[RegistryElement], text: str, step: GenStep) -> Optional[str]:
    inp = step.inputData
    if isinstance(inp, str) and inp.strip():
        return inp.strip()
    if isinstance(inp, dict) and isinstance(inp.get("value"), str):
        return inp["value"]
    quoted = re.search(r"['\"\u201c\u2018]([^'\"\u201d\u2019]{1,80})['\"\u201d\u2019]", text)
    if quoted:
        return quoted.group(1).strip()
    data = ctx.tc.testData or []
    # a test data value that literally appears in the step text
    for d in data:
        if d.get("value") and len(d["value"]) >= 2 and d["value"].lower() in text.lower():
            ctx.used_data.add(d["key"])
            return d["value"]
    sel = re.search(r"select\s+(.+?)\s+(?:from|in)\b", text, re.I)
    if sel and re.search(r"[_\d]|^[A-Z]", sel.group(1).strip()):
        return re.sub(r"^['\"]|['\"]$", "", sel.group(1).strip())
    if el is not None:
        et = set(tokens(el.name))
        for a in el.aliases:
            et |= tokens(a)
        best: Optional[tuple[dict, float]] = None
        for d in data:
            kt = tokens(_split_key(d["key"]))
            if not kt:
                continue
            score = _coverage(et, kt)
            if score >= 0.5 and (best is None or score > best[1]) and d["key"] not in ctx.used_data:
                best = (d, score)
        if best:
            ctx.used_data.add(best[0]["key"])
            return best[0]["value"]
    m = ID_RE.search(text)
    return m.group(0) if m else None


def _param_values(ctx: _Ctx, el: RegistryElement, text: str) -> Optional[list[str]]:
    if not el.params:
        return []
    p = el.params[0]
    ids = ID_RE.findall(text)
    if ids:
        return list(dict.fromkeys(ids))
    for d in ctx.tc.testData or []:
        kt = tokens(_split_key(d["key"]))
        if any(_token_eq(k, _stem(p.lower())) for k in kt):
            return [x for x in re.split(r"[,;]\s*", d["value"]) if x]
    return None


_FILE_EXT = r"(?:xlsx?|csv|pdf|png|jpe?g|gif|txt|docx?|zip|json|xml|tsv)"
_FILE_NAME = re.compile(r"([\w][\w \-.()]*?\." + _FILE_EXT + r")\b", re.I)
_CHOOSE_FILE = re.compile(r"\b(select|choose|pick|attach|browse|upload|add)\b[^.]*?\bfiles?\b|\bfile (?:chooser|picker|dialog)\b", re.I)


def _file_to_choose(ctx: _Ctx, step: GenStep, text: str) -> Optional[str]:
    """A step that picks a file in the file dialog ("Select file X.xlsx in the dialog"). The registry has no element for that
    dialog, so the file is attached to the page's file input. Returns the file name, or None when the step is something else."""
    if step.action.lower() not in ("click", "select", "fill", "upload", "check"):
        return None
    named = _FILE_NAME.search(text)
    if not (named or _CHOOSE_FILE.search(text)):
        return None
    # "Click the Upload button" and "Open the Uploaded Files tab" are ordinary controls, not choosing a file
    if not re.search(r"\b(select|choose|pick|attach|browse)\b", text, re.I):
        return None
    if named:
        name = re.sub(r"^(?:the |a |file |select |choose )+", "", named.group(1).strip(), flags=re.I)
        for d in ctx.tc.testData or []:
            if d.get("value") and d["value"].lower().endswith(name.lower()):
                ctx.used_data.add(d["key"])
        return name
    for d in ctx.tc.testData or []:
        if re.search(r"file", d.get("key", ""), re.I) and _FILE_NAME.search(d.get("value", "")):
            ctx.used_data.add(d["key"])
            return d["value"].strip()
    return None


def _verb_lines(action: str, loc: str, value: Optional[str]) -> list[str]:
    v = q(value or "")
    if action == "fill":
        return [f"{loc}.fill({v})"]
    if action == "select":
        # a native <select> is chosen directly; a custom dropdown is opened and its option clicked
        return [
            "try:",
            f"    {loc}.select_option(label={v}, timeout=3000)",
            "except Exception:",
            # always open the dropdown first and look for the option ONLY inside its popup: a text match on the whole page
            # picks the same word in the grid (a "Barclays" cell) and clicks that instead of the filter
            f"    {loc}.click()",
            # a search-style dropdown (text input + list) filters, or loads, its options while you type: type the value first
            "    try:",
            f"        {loc}.press_sequentially({v}, delay=40)",
            "    except Exception:",
            "        pass  # not a text box: the list is already open",
            f"    _option = page.get_by_role('option', name={v}).or_(page.locator('[role=\"listbox\"] li, [role=\"presentation\"] li').filter(has_text={v})).first",
            "    _option.wait_for(state='visible', timeout=5000)",
            "    _option.click()",
        ]
    if action == "check":
        # idempotent, and a forced click works for custom checkboxes drawn over the input
        return [f"if not {loc}.is_checked():", f"    {loc}.click(force=True)"]
    if action == "uncheck":
        return [f"if {loc}.is_checked():", f"    {loc}.click(force=True)"]
    if action == "hover":
        return [f"{loc}.hover()"]
    return [f"click_enabled({loc})"]


def _expected_comment(step: GenStep) -> list[str]:
    if not step.expectedResult:
        return []
    return ["# expected: " + re.sub(r"\r?\n", " ", step.expectedResult)]


_OPENS_FILE_DIALOG = re.compile(
    r"\b(open|opens|launch|show|click|press)\b[^.]{0,60}\b(file (dialog|chooser|picker|browser|selection)|browse|file explorer|upload dialog)\b", re.I)
_MISSING_INPUT = re.compile(
    r"\b(without|no|missing|nothing|empty|not (selected|chosen|provided|entered|checked)|unselected|unchecked)\b[^.]{0,40}\b(file|type|selection|value|input|data|option|row|rows|transaction|transactions|record|records|select\w*|chosen|entered|filled|provided|uploaded|check\w*)\b"
    r"|\b(file|type|selection|value|input|data|option|row|rows|transaction|transactions|record|records)\b[^.]{0,25}\b(empty|missing|not (selected|chosen|provided|entered|checked)|unselected|unchecked)\b", re.I)
_REVEAL = re.compile(r"Appears after clicking [\u201c\"](.+?)[\u201d\"]", re.I)


def _reveal_lines(ctx: _Ctx, scope: list[RegistryScreen], el: RegistryElement) -> list[str]:
    """A control that exists only after another one is clicked (the registry note says so: "Appears after clicking X") is
    reached the same way a person would: when it is not showing yet, click X first. Discovery recorded the path; the test
    steps usually leave it out ("Click Sort button" without the click on the column header that reveals it)."""
    m = _REVEAL.search(el.note or "")
    if not m or el.params:
        return []
    wanted = m.group(1).strip().lower()
    trigger = next((t for sc in scope for t in sc.elements
                    if t is not el and not t.note and not t.params and t.locator.role != "menuitem"
                    and (t.locator.value or "").strip().lower() == wanted), None)
    if trigger is None:
        return []
    # wait a moment first: a panel that is still opening must not be closed again by a second click on a toggle, and a toggle
    # that renamed itself ("Open" -> "Close") is no longer found by its first name, so it is only clicked while it is showing
    tgt, trg = _ref(ctx, el, {}), _ref(ctx, trigger, {})
    return ["try:", f"    {tgt}.first.wait_for(state='visible', timeout=1500)", "except Exception:",
            f"    if {trg}.first.is_visible():", f"        {trg}.first.click()"]


def _render_step(ctx: _Ctx, step: GenStep, state: dict[str, Optional[RegistryScreen]]) -> tuple[list[str], Optional[str]]:
    ctx.last_el = None
    lines, problem = _render_step_core(ctx, step, state)
    el = ctx.last_el
    if problem is None and lines and el is not None and not any("to_be_hidden" in l or "not_to_contain" in l for l in lines):
        scope = [state["screen"]] if state.get("screen") else ctx.registry.screens
        lines = _reveal_lines(ctx, scope, el) + lines
    return lines, problem


def _render_step_core(ctx: _Ctx, step: GenStep, state: dict[str, Optional[RegistryScreen]]) -> tuple[list[str], Optional[str]]:
    action = step.action.lower()
    text = " ".join(x for x in [step.description, (step.locator or {}).get("description")] if x) or step.expectedResult or ""

    if action == "navigate":
        by_path = next((s for s in ctx.registry.screens if s.path == step.inputData), None) if isinstance(step.inputData, str) else None
        m = (by_path, 1.0) if by_path else _best_screen(ctx.registry, text)
        if not m:
            # "Navigate to the Upload screen" for the feature being tested: the feature's own page is the configured
            # application URL (where sign-in already lands), so go there instead of blocking every case on step 1.
            if len(ctx.registry.screens) == 1:
                state["screen"] = ctx.registry.screens[0]
            return ["page.goto(BASE_URL)"], None
        state["screen"] = m[0]
        return [f"page.goto(BASE_URL + {q(m[0].path)})"], None

    # an explicit screen mention moves the current screen (e.g. "On the Cash Allocation screen ...")
    mention = _best_screen(ctx.registry, text)
    if mention and action != "assert":
        state["screen"] = mention[0]
    scope = [state["screen"]] if state["screen"] else ctx.registry.screens

    if action == "press_key":
        m = re.search(r"(Enter|Tab|Escape|Esc|ArrowDown|ArrowUp|Space)", text, re.I)
        key = m.group(1) if m else "Enter"
        return [f"page.keyboard.press({q('Escape' if key == 'Esc' else key)})"], None
    if action == "scroll":
        return ["page.mouse.wheel(0, 600)"], None

    if action == "click" and _OPENS_FILE_DIALOG.search(text) and not _file_to_choose(ctx, step, text) \
            and any(e.type == "input" and "file" in e.name.lower() for sc in scope for e in sc.elements):
        # the screen has a file field the next step attaches the file to directly; a click that "opens the file dialog" would
        # only open whatever that control really opens (a list, a menu) and cover the page
        return ["# the file is attached directly to the file field in the next step"], None

    if action not in ("assert", "wait_for"):
        name = _file_to_choose(ctx, step, text)
        if name:
            ctx.entered = True
            return [f"upload_file(page, {q(name)})"], None

    el = _mapped_element(ctx.registry, step) or _best_element(scope, text, action)
    ctx.last_el = el

    if action in ("assert", "wait_for"):
        expect_text = (step.expectedResult or "") + " " + text
        target = _best_screen(ctx.registry, text)
        if target and re.search(r"\b(open|opens|opened|navigat\w*|redirect\w*|land\w*)\b", text, re.I):
            state["screen"] = target[0]
            return [f"expect(page).to_have_url(re.compile({q(re.escape(target[0].path))}))", *_expected_comment(step)], None
        vals = [v for d in (ctx.tc.testData or []) for v in re.split(r"[,;]\s*", d["value"]) if len(v) >= 2 and v.lower() in expect_text.lower()]
        # A value that is only the NAME of a control or screen ("SLA Table", "Enter Details Here", "Sort by ASC") is a label, not
        # data: the step checks that this thing is visible. Treating it as data produced "the grid contains the text X".
        labels = {n.lower() for sc in ctx.registry.screens for n in [sc.name, *sc.aliases] if n}
        labels |= {n.lower() for sc in scope for e in sc.elements for n in [e.name, *e.aliases] if n}
        vals = [v for v in vals if v.lower() not in labels]
        grid = next((e for s in scope for e in s.elements if e.type == "grid" and not e.params), None)
        lines: list[str] = []
        # "the record is not added", "no error is shown": the check must be the opposite, not the same text again
        neg = bool(re.search(r"\b(not|no longer|isn'?t|doesn'?t|without|never|absent|hidden|invisible|disappear\w*|dismissed|removed|gone)\b", expect_text, re.I))
        # "the Upload button is disabled" / "is enabled": the state of the control, not just that it is on the screen
        state_word = re.search(r"\b(disabled|greyed out|grayed out|inactive|enabled|clickable)\b", expect_text, re.I)
        if state_word and el is not None and not el.params and el.type in ("button", "link", "input", "select", "checkbox", "radio", "other"):
            off = state_word.group(1).lower() in ("disabled", "greyed out", "grayed out", "inactive")
            negated = bool(re.search(r"\b(not|no longer|isn'?t|never|cannot|can'?t)\s+(be\s+)?(" + re.escape(state_word.group(1)) + r"|clickable)", expect_text, re.I))
            return [f"expect({_ref(ctx, el, {})}).{'to_be_enabled' if (off == negated) else 'to_be_disabled'}()", *_expected_comment(step)], None

        def to_see(l: str) -> str:
            return f"expect({l}).to_be_hidden()" if neg else f"expect({l}).to_be_visible()"

        if el is not None and el.type == "select" and not el.params:
            # a dropdown is checked by what it offers and what it shows, never just that it is on the screen
            dd = _ref(ctx, el, {})
            if not vals:
                vals = [v.strip() for v in re.findall(r"['\"\u201c\u2018]([^'\"\u201d\u2019]{2,60})['\"\u201d\u2019]", expect_text)]
            lst = re.search(r"\b(options?|lists?|offers?|contains?|choices|values)\b", expect_text, re.I)
            if vals and lst and not neg:
                return [f"expect_options(page, {dd}, {[v for v in dict.fromkeys(vals)]!r})", *_expected_comment(step)], None
            if vals and not neg:
                return [f"expect_selected({dd}, {q(vals[0])})", *_expected_comment(step)], None
            if vals and neg:
                return [f"expect_not_selected({dd}, {q(vals[0])})", *_expected_comment(step)], None
            if neg and re.search(r"\b(no longer|cleared?|empty|blank|reset|placeholder|nothing|deselect\w*|unselect\w*)\b", expect_text, re.I):
                return [f"expect_empty({dd})", *_expected_comment(step)], None

        # "01/09/2024 - 30/09/2024 is entered in the date range field": read the field's own value, never the grid
        if el is not None and not el.params and el.type in ("input", "other") and vals and not neg \
                and re.search(r"\b(entered|typed|filled|populated|shown|displayed|set)\b[^.]{0,30}\b(field|input|box|picker)\b", expect_text, re.I):
            return [f"expect({_ref(ctx, el, {})}).to_have_value(re.compile(re.escape({q(vals[0])})))", *_expected_comment(step)], None

        def to_have(l: str, v: str) -> str:
            return f"expect({l}).{'not_to_contain_text' if neg else 'to_contain_text'}({q(v)}, ignore_case=True)"

        if grid is not None and _EMPTY_RESULT.search(expect_text) and (el is None or el.type in ("grid", "text")):
            # an empty grid is shown differently by every application, so no message wording is assumed:
            # wait for loading to finish, then check that no data rows are left
            return ["expect_no_rows(page)", *_expected_comment(step)], None
        # "shows an alphanumeric code such as BNKTXN12345678": check the alphanumeric pattern, not a dummy example
        if grid is not None and re.search(r"\balphanumeric\b", expect_text, re.I) and (el is None or el.type in ("grid", "text", "column")):
            return ["settle(page)", f"expect({_ref(ctx, grid, {})}).to_contain_text(re.compile(r'(?=.*[A-Za-z])(?=.*\\d)[A-Za-z0-9]{{4,}}'))", *_expected_comment(step)], None
        # a typed filter value is only expected in the grid when a grid cell can hold it (not a date or a date range)
        if not vals and grid is not None and ctx.filled and not _NOT_CELL_TEXT.search(ctx.filled[-1]) \
                and re.search(r"\b(filter\w*|result\w*|rows?|records?|list\w*)\b", text, re.I):
            return [f"expect({_ref(ctx, grid, {})}).to_contain_text({q(ctx.filled[-1])}, ignore_case=True)", *_expected_comment(step)], None
        if el is not None and not (vals and grid is not None and el.type not in ("grid", "text")):
            ps = _param_values(ctx, el, expect_text)
            if ps is None:
                return [], f'Locator "{el.name}" needs a value for {{{{{el.params[0]}}}}} that the test data does not provide.'
            loc = _ref(ctx, el, {el.params[0]: ps[0]} if ps else {})
            if vals and el.type in ("grid", "text"):
                lines += [to_have(loc, v) for v in vals]
            else:
                lines.append(to_see(loc))
        elif vals and grid is not None:
            lines += [to_have(_ref(ctx, grid, {}), v) for v in vals]
        elif el is not None:
            lines.append(to_see(_ref(ctx, el, {})))
        elif action == "wait_for":
            lines.append("page.wait_for_load_state('networkidle')")
        else:
            return [], "No element or grid in the registry matches what this step verifies."
        # an open dropdown list hides the page from role lookups, and a screen still loading is not ready to check:
        # settle first, unless the step is about the dropdown/list/popup/pagination-options itself
        if lines and not re.search(r"\b(dropdown|drop-down|list|listbox|options?|menu|popup|pop-up|picker|calendar|suggest\w*|rows\s+per\s+page)\b", f"{expect_text} {ctx.tc.title or ''}", re.I):
            lines.insert(0, "settle(page)")
        return lines + _expected_comment(step), None

    if el is None:
        f = step.locator or {}
        if f.get("strategy") in ("role", "label", "text", "placeholder", "testid", "css") and f.get("value"):
            l = locator_call("page", Locator(strategy=f["strategy"], value=f["value"]), f["value"])
            return _verb_lines(action, l, _data_for(ctx, None, text, step)), None
        what = re.sub(r"\s+", " ", step.description or text)[:80]
        return [], f'No element in the registry matches "{what}".'

    ps = _param_values(ctx, el, text)
    if ps is None:
        return [], f'Locator "{el.name}" needs a value for {{{{{el.params[0]}}}}} that the test data does not provide.'
    # A button that starts greyed out, clicked when the case/step says it is disabled or leaves required input out,
    # can only be checked as disabled: clicking it would test nothing (and the click can never succeed).
    if action == "click" and el.disabled and (_says_disabled(ctx, step) or ctx.missing_input or bool(_MISSING_INPUT.search(text))):
        return [f"expect({_ref(ctx, el, {})}).to_be_disabled()"], None
    if action in ("fill", "select", "check", "uncheck") or (action == "click" and el.type not in ("button", "link")):
        ctx.entered = True
    lines = []
    for pv in (ps or [""]):
        loc = _ref(ctx, el, {el.params[0]: pv} if el.params else {})
        if action in ("check", "uncheck") and el.type == "grid":
            # A grid row checkbox ("check the box next to the first transaction in the grid") resolves to the grid itself;
            # target the row checkboxes inside it instead of calling .is_checked() on role="grid".
            if re.search(r"\b(all|select all|header)\b", text, re.I):
                cb = f"{loc}.locator('input[type=\"checkbox\"], [role=\"checkbox\"]').first"
                lines += _verb_lines(action, cb, None)
            else:
                row_cb = f"{loc}.locator('[role=\"row\"]:has([role=\"gridcell\"]) input[type=\"checkbox\"], [role=\"row\"]:has([role=\"gridcell\"]) [role=\"checkbox\"], tbody tr input[type=\"checkbox\"]')"
                count = 2 if re.search(r"\b(first\s+two|two|2|multiple|both)\b", text, re.I) else 1
                for idx in range(count):
                    cb = f"{row_cb}.first" if idx == 0 and count == 1 else f"{row_cb}.nth({idx})"
                    lines += _verb_lines(action, cb, None)
            continue
        if action in ("fill", "select"):
            value = _data_for(ctx, el, text, step)
            is_first_placeholder = bool(value and re.match(r"^(the\s+)?(first|any|an?\s+(available|existing|valid)|one\s+of\s+the)\b", value.strip(), re.I))
            if action == "select" and (not value and re.search(r"\b(first|any|an? (available|existing|valid)|one of the)\b", text, re.I) or is_first_placeholder):
                # the test case does not name a value ("select the first bank"): choose whatever the list offers first
                return [f"{loc}.click()",
                        "_first = page.locator('[role=\"listbox\"] [role=\"option\"], [role=\"listbox\"] li, [role=\"presentation\"] li').first",
                        "_first.wait_for(state='visible', timeout=5000)",
                        "_first.click()"], None
            if not value:
                return [], f'No test data for "{el.name}". Add a value to the test case.'
            if action == "fill":
                ctx.filled.append(value)
            lines += _verb_lines(action, loc, value)
        else:
            # a row action: wait for the grid rows, and open the row's "more" menu when the item is not showing yet
            if action == "click" and el.locator.role == "menuitem":
                lines.append("page.locator('[role=\"row\"]').nth(1).wait_for()")
                lines.append(f"if not {loc}.is_visible():")
                lines.append("    page.locator('[role=\"row\"]').nth(1).locator('button[aria-expanded]').last.click()")
            lines += _verb_lines(action, loc, None)
    return lines, None


def _indent(s: str, n: int) -> str:
    return "\n".join((" " * n + l) if l else l for l in s.split("\n"))


def case_function_name(stable_code: str) -> str:
    """The pytest function name of a case: TC-AUTH-001 -> test_tc_auth_001."""
    return "test_" + re.sub(r"[^a-z0-9]+", "_", stable_code.lower()).strip("_")


HEADER = """import os
import re

import pytest
from playwright.sync_api import Locator, Page, expect

from support import click_enabled, expect_empty, expect_no_rows, expect_not_selected, expect_options, expect_selected, settle, step, upload_file

BASE_URL = os.environ.get('BASE_URL', {base})
"""


def header(base_url: str) -> str:
    return HEADER.format(base=q(base_url or "https://qa.example.com"))


# "a date range with no data", "no matching rows": what a search returns, not something left out of the form
_NO_RESULTS = re.compile(r"\b(with|returns?|shows?|has|having|gives?)?\s*\bno\s+(matching\s+)?(data|rows?|records?|results?|transactions?|entries)\b|\bno\s+matching\b[^.]{0,20}", re.I)
# a typed value that cannot appear as one piece of text in a grid cell: a date, a date range, a number range
_NOT_CELL_TEXT = re.compile(r"\d{1,4}[/.\-]\d{1,2}[/.\-]\d{1,4}|\d\s+(-|to)\s+\d", re.I)
_EMPTY_RESULT = re.compile(r"\b(no|zero|empty|without)\b[^.]{0,30}\b(rows?|records?|results?|data|transactions?|entries|matching)\b", re.I)


def generate_script(registry: LocatorRegistry, tc: GenTestCase, *, handles: Optional[HandleBook] = None,
                    slots: Optional[list[AssertSlot]] = None, overrides: Optional[dict[str, list[str]]] = None) -> dict[str, Any]:
    ctx = _Ctx(registry=registry, tc=tc, handles=handles)
    # only the title and description say what the case is about; a precondition such as "No file selected yet" is the starting state
    about = _NO_RESULTS.sub(" ", " ".join([tc.title or "", tc.description or ""]))
    ctx.missing_input = bool(_MISSING_INPUT.search(about))
    unresolved: list[dict[str, Any]] = []
    blocks: list[str] = []
    # default screen: the one the title/description/steps talk about
    first = _best_screen(registry, f"{tc.title} {tc.description or ''}")
    if not first:
        first = next((b for b in (_best_screen(registry, s.description or "") for s in tc.steps) if b), None)
    state: dict[str, Optional[RegistryScreen]] = {"screen": first[0] if first else None}

    steps = sorted(tc.steps, key=lambda s: s.stepNumber)
    for st in steps:
        label = re.sub(r"\r?\n", " ", st.description or st.action)
        lines, problem = _render_step(ctx, st, state)
        # a verification step that resolved: record a slot for the AI, and use an accepted AI line when there is one
        if not problem and st.action in ("assert", "wait_for"):
            sid = f"{tc.stableCode}#{st.stepNumber}"
            if slots is not None:
                slots.append(AssertSlot(sid, tc.stableCode, st.stepNumber, state["screen"].name if state["screen"] else None, label,
                                        st.expectedResult or "", [l for l in lines if not l.startswith("#")], tc.testData or []))
            over = (overrides or {}).get(sid)
            if over:
                lines = [*over, *[l for l in lines if l.startswith("# expected")]]
        head = f"with step({q(f'{st.stepNumber}. {st.action}: {label}')}):"
        if problem:
            unresolved.append({"stepNumber": st.stepNumber, "action": st.action, "text": label, "reason": problem})
            # the steps before the first gap really run; the case stops here and is reported as blocked
            if len(unresolved) == 1:
                blocks.append("__BLOCKED_HERE__")
            blocks.append(f"{head}\n    # TODO: {problem}\n    pass")
        else:
            body = lines if any(not l.startswith("#") for l in lines) else [*lines, "pass"]
            blocks.append(f"{head}\n{_indent(chr(10).join(body), 4)}")

    status = "ready" if not unresolved else "needs-locators"
    meta = " · ".join(x for x in [tc.stableCode, tc.type, tc.priority] if x)
    doc = [f"{meta}", tc.title.replace('"""', "'''")]
    if tc.preConditions:
        doc += ["Pre-conditions:", *[f" - {p.replace(chr(34) * 3, chr(39) * 3)}" for p in tc.preConditions]]
    blocked = ""
    if unresolved:
        u = unresolved[0]
        more = f" (+{len(unresolved) - 1} more)" if len(unresolved) > 1 else ""
        blocked = f"pytest.skip({q('Blocked at step ' + str(u['stepNumber']) + ' (' + u['action'] + '): ' + re.sub(r'[.]$', '', u['reason']) + more)})"
    body_blocks = [blocked if b == "__BLOCKED_HERE__" else b for b in blocks] or ["pass"]
    docstring = '"""' + "\n".join(doc).replace("\\", "\\\\") + '\n"""'
    body = (f"@pytest.mark.case({q(tc.stableCode)}, {q(tc.title)})\n"
            f"def {case_function_name(tc.stableCode)}(page: Page) -> None:\n"
            f"{_indent(docstring, 4)}\n"
            f"{_indent(chr(10).join(body_blocks), 4)}\n")
    return {
        "stableCode": tc.stableCode, "title": tc.title, "fileName": f"{case_function_name(tc.stableCode)}.py", "status": status,
        "stepCount": len(steps), "resolvedCount": len(steps) - len(unresolved), "unresolved": unresolved,
        "body": body, "code": f"{header(registry.application.baseUrl)}\n\n{body}",
    }


def combine_scripts(registry: LocatorRegistry, scripts: list[dict[str, Any]]) -> str:
    """All scripts in one file."""
    return header(registry.application.baseUrl) + "\n\n" + "\n\n".join(s["body"] for s in scripts)
