# Epigee QA: Design System

The single source of truth for how the UI looks and behaves. Anyone (human or AI) adding or changing UI must follow
this file. The tokens below are the real values in `src/index.css` (`:root`); if they ever disagree, fix the CSS or this
file in the same change.

**Direction:** a calm engineering workbench. Graphite/light sidebar, light dense canvas, ink-black primary actions, green
reserved for "approved". Information-dense, no decoration for its own sake.

## 1. Rules (non-negotiable)
1. Use tokens (`var(--...)`), never raw hex values, in app screens. Add a new token before adding a new colour.
2. Reuse an existing class from `src/index.css` before writing a new one. New classes go in `index.css` next to related ones.
3. Icons: `lucide-react` only, 14-18px, inherit text colour.
4. One primary action per view (`btn-primary`, ink black). Destructive actions are `btn-danger` and need a confirm step.
5. Green means approved/success only. Red means deprecated/error only. Do not use them decoratively.
6. Every interactive element is keyboard reachable and keeps the global `:focus-visible` ring (2px `--border-focus`). Honour `prefers-reduced-motion`.
7. Interactive elements need an accessible name (visible text or `aria-label`). Pipeline tests locate by role/text/`data-testid`, so do not rename labels casually.
8. Every list/table/screen has loading, empty (`.empty-state`) and error (`.alert-error` / `.error-panel`) states.

## 2. Tokens
**Colour**
| Token | Value | Use |
|---|---|---|
| `--ink` | #111318 | primary buttons, required tag |
| `--bg-app` / `--bg-surface` / `--bg-subtle` / `--bg-muted` | #f3f4f6 / #fff / #f6f7f9 / #e7e9ee | page / cards / insets / hover and active |
| `--border-subtle` / `--border-strong` / `--border-focus` | #e4e6eb / #cdd1d9 / #4452e0 | hairlines / inputs / focus |
| `--text-main` / `-secondary` / `-muted` / `-dim` | #14171f / #3a4150 / #667085 / #98a0b0 | body / labels / help / disabled |
| `--brand-50..700` | #eef0ff, #e0e4ff, #c5cbff, #5663e8, #4452e0, #3440c0 | links, selection, logo, active icons |
| `--status-draft/reviewed/approved/deprecated-{bg,text,border}` | grey / amber / green / red sets | test case status badges |
| sidebar: `--side-bg` `--side-line` `--side-text` `--side-dim` | #f7f7f5 ... | sidebar only |

**Type:** `--font-sans` IBM Plex Sans (body 14px / 1.5), `--font-mono` IBM Plex Mono (IDs, code, scripts).
Page title `h1` 1.45rem/600, letter-spacing -0.015em; card heading ~0.98-1.05rem/600; labels 0.8rem/600; hints 0.78rem muted.
Numbers in stats use `font-variant-numeric: tabular-nums`.

**Radius:** `--radius-sm` 5, `-md` 8, `-lg` 10, `-xl` 14, `-full` pill. Cards `lg`, inputs/buttons `md`, chips/badges `full`.
**Shadow:** `--shadow-xs` cards, `-sm`, `-md` hover lift, `-lg`, `--shadow-modal` dialogs.
**Layout:** `--sidebar-width` 260px (collapsed 56px); topbar 50px; `.page` max 1280px, padding 1.6rem 1.75rem (`.narrow` 980px, `.wide` none, `.fill` for full-height tables). Spacing steps in use: 0.3 / 0.5 / 0.75 / 0.9 / 1.25 / 1.5 rem.
Breakpoint in use: 860px (two-column splits collapse to one).

**Dark theme.** `:root[data-theme='dark']` in `src/index.css` overrides the same tokens (surfaces `#0e1015/#161920/#1b1f28`, text `#e8eaf0`..., lighter brand and status text on tinted dark backgrounds). Components must never branch on theme: use tokens only. Helper tokens that exist because a literal differs per theme: `--on-ink` (text on `--ink`/success buttons), `--ink-hover`, `--success-hover`, `--brand-solid` (solid brand fill, white text), `--border-hover`, `--topbar-bg`, `--overlay-surface`, `--row-hover`, `--track-bg`, `--chip-bg/-text`, `--prio-p1-*`, `--info-bg/-text`, `--ld-*` (landing accents). Need a status colour? Use `--status-*`, not a literal. Contrast target: body/secondary text and status text at least 4.5:1 on their backgrounds in both themes.

## 3. Components (existing classes)
| Component | Classes | Notes |
|---|---|---|
| Buttons | `btn-primary` `btn-secondary` `btn-success` `btn-ghost` `btn-danger`, sizes `btn-sm` `btn-lg`, `link-btn` | disabled state built in |
| Form | `field` `input-label` `text-input` `select-input` `textarea-input` `hint` `form-row` | textarea is mono |
| Badges | `badge-status.{DRAFT,REVIEWED,APPROVED,DEPRECATED,ARCHIVED}`, `badge-priority.{P0..P3}`, `chip`, `type-chip`, `ver-chip`, `code-pill` | status badges show a dot |
| Surfaces | `card` `card-block` `empty-state` `alert-error` `error-panel` `summary-strip` `stat` | |
| Table | `table-container` `data-table` `pager` `bulk-bar` `toolbar` | sticky header; row actions `row-actions` |
| Modal | `modal-backdrop` `modal-container` `modal-header` `modal-body` `modal-footer` | Esc and backdrop close; footer holds actions |
| Navigation | `app-layout` `app-sidebar` `sidebar-link(.active)` `topbar` `topbar-crumbs` `tabs` `tab-btn` `seg` | |
| Feedback | `toast` `toast-container` `progress-line` `animate-spin` | |
| Theme toggle | `<ThemeToggle />` (`src/components/ThemeToggle.tsx`, class `topbar-icon`) | Moon/Sun icon of the theme you switch TO; in `Topbar` and the landing header. Logic in `src/theme.ts`: default = OS `prefers-color-scheme`, override saved in `localStorage['epigee-theme']` (try/catch), applied as `data-theme` on `<html>` before first render (`initTheme()` in `main.tsx`) |
| Sources and conflicts | `src-chips` `src-chip.{doc,ui,db,uc}` (SourceChips), `version-banner.warn`, `conflict-chip`, `cf-modal` `cf-card` `cf-grid` `cf-side(.kept/.dropped)` `cf-case` `cf-actions` (ConflictsModal) | A case's inputs are chips: BRD / User manual brand, Screenshot info, DB schema amber, Use case grey. The conflicts pop-up shows the two versions side by side (stacked under 860px) with one `btn-secondary` per version and a `link-btn` to undo. Kept side has the approved border, dropped side is dimmed with a "Dropped" tag. |
| Coverage matrix | `mx-table` `mx-col` `mx-count` `mx-pill.{ok,warn,info,bad}` `mx-combo` `mx-sources` `mx-status-row` (CoverageMatrixView) | One column per uploaded input. A status is always a text pill (colour is never the only signal): ok = Covered, warn = Conflict / Not in BRD, info = Not visible in screenshots, bad = No test case. |
| Domain | `feature-card` `project-card` `dropzone` `script-item` `res-*` (results) `trace-*` (traceability) | |
| Pipeline | `pipe-options` `pipe-doc` `pipe-steps` `pipe-step` `pipe-step-name` `pipe-step-status` `pipe-icon.{ok,bad,wait,idle}` `pipe-ai` `pipe-actions` `pipe-result` `pipe-problems` `pipe-foot` | `PipelineScreen.tsx`. One row per runtime agent: lucide icon by status (CheckCircle2 succeeded, XCircle failed, Clock waiting, Loader2 running, CircleSlash skipped, CircleDashed pending), name, `pipe-ai` tag when the agent can use AI, one `hint` line with its message. The run status uses `res-pill`. The list is `aria-live="polite"`. Buttons for a waiting run depend on `waitingFor` (approval: Review / Approve all; locator-file or connection: Open Connect / I added it, continue). |

## 4. Page anatomy
`app-layout` > `app-sidebar` + `app-main` > `topbar` + `main > .page`. A screen starts with `.page-header` (h1, one-line
description, `.page-actions` on the right), then content blocks as `.card`s or a `.table-container`. Routes and screens
are listed in `src/route.ts` (landing, projects, features, pipeline, tests, ingest, connect, scripts, results).
A feature is a workspace with tabs (`FeatureTabs`): Pipeline (default when a feature card is opened), Dashboard, Test cases, Test scenarios, Version history, Coverage matrix, Traceability & gaps.

## 5. Status semantics
DRAFT grey, REVIEWED amber, APPROVED green, DEPRECATED/ARCHIVED red. Priority P0 red, P1 orange, P2 brand, P3 neutral.
Run results: passed green, failed red, blocked amber/neutral.
Pipeline: run succeeded = `res-pill passed`, failed = `failed`, waiting = `blocked` (amber: it needs you), running/queued = `running`; steps use the same colours through `pipe-icon`.

## 6. Known drift (to fix, do not copy)
- `src/components/landing.css`: neutral, status and brand colours now use tokens (dark mode works). Remaining literals are intentional: brand gradients/shadows, white on blue, the always-dark JSON code block and CTA banner, mac-window dots.
- `src/index.css` imports Google Fonts at runtime; offline/CI builds fall back to system fonts.
- A few decorative literals remain in `index.css` (toast border accents, results bar segments, status dots, `.code-view` which is dark in both themes); they are mid-tone and readable in both themes.

## 7. Process
- `ui-designer` owns this file. Before a new screen or visible change: `/design "<screen>"` gives a spec built from these rules. After the change: `/design-review` audits the diff (read-only).
- `frontend-dev` builds from the spec and reads this file before any UI change.
- A new pattern is added here (section 3) in the same change, with its class names and when to use it.
