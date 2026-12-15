# Decisions (frontend, newest first)

Format: date, title, context, decision, why, affects. Backend and API decisions: `../backend/DECISIONS.md`.

## 2026-11-26: Source on every test case, a conflicts pop-up and a coverage matrix tab
- Context: the backend now tags each case with the inputs it comes from and writes linked cases when two inputs disagree (`../backend/DECISIONS.md` 2026-11-26).
- Decision: the test case table shows `SourceChips` under the TC ID (and in the detail dialog) and a `Conflict C-01` chip. When a feature has open conflicts a banner above the table opens `ConflictsModal`: both versions side by side (what each input says + its cases), two "Keep the ... version" buttons and "Undo decision"; a decision reloads the list through a local `decisionKey`. A new tab `Coverage matrix` (`#/p/:id/tests?feature=&tab=coverage`, `CoverageMatrixView`) shows one column per UPLOADED input only, the count of cases from each, a status pill (colour plus text) and a status filter. Source chips use existing tokens (brand / info / reviewed / draft); no new colours.
- Why: the choice between conflicting inputs is the person's, so it is a clear two-button decision with both versions visible; the matrix answers "what did my inputs produce, and what is missing on either side".
- Affects: `types.ts`, `api.ts` (`getConflicts`, `resolveConflict`, `getCoverageMatrix`), `route.ts`, `FeatureTabs.tsx`, `TestsScreen.tsx`, `TestCaseDetailModal.tsx`, new `SourceChips.tsx`, `ConflictsModal.tsx`, `CoverageMatrixView.tsx`, `index.css`, `test/SourcesConflicts.test.tsx`.

## 2026-11-24: URL and login are set per feature
- Decision: every connection/discovery call in `api.ts` takes a `featureId`. `LoginCard` works for one feature; on the New feature page (no feature id yet) it only collects a draft, and `IngestScreen` saves it onto the feature right after the upload creates it, before the pipeline starts. `connect` route is `#/p/:id/connect?feature=`; `ApplicationScreen` shows one feature's application.
- Affects: `api.ts`, `route.ts`, `App.tsx`, `LoginCard.tsx`, `IngestScreen.tsx`, `ApplicationScreen.tsx`, `ScriptsScreen.tsx`, `ResultsScreen.tsx`, `TraceabilityView.tsx`, `LocatorOutputModal.tsx`, tests.

## 2026-11-17: Pipeline screen is the entry point of a feature
- Context: the product is now a pipeline of runtime agents run by the backend orchestrator.
- Decision: new `PipelineScreen.tsx`; Pipeline is the first feature tab and sidebar item, and opening a feature card lands on it. It only shows what the backend says (steps, order, messages come from the run record), so a new runtime agent appears without UI changes. All other screens are unchanged and still do each step by hand.
- Affects: `PipelineScreen.tsx`, `route.ts`, `App.tsx`, `Sidebar.tsx`, `FeatureTabs.tsx`, `FeaturesScreen.tsx`, `api.ts`, `types.ts`, `index.css` (`pipe-*`), `DESIGN.md`.

## 2026-11-17: ui-designer replaces design-reviewer
- Decision: one design agent with two modes: DESIGN (spec before building) and REVIEW (read-only audit). It owns `DESIGN.md` and never edits code. `frontend-dev` builds.
- Why: design decisions are made before code, not only checked after.

## 2026-11-17: Docs at the top of the folder
- Decision: `README.md`, `CLAUDE.md`, `AGENTS.md`, `DESIGN.md`, `DECISIONS.md`, `PROGRESS.md` at the top (no `docs/`), the same set as the backend.

## 2026-11-16: Dark mode via token overrides and `data-theme`
- Decision: `:root[data-theme='dark']` overrides tokens in `index.css`; `src/theme.ts` resolves the stored choice (`localStorage['epigee-theme']`) else the OS setting; `ThemeToggle` in Topbar and the landing header. Literals that differ per theme became tokens.
- Affects: `index.css`, `landing.css`, `theme.ts`, `ThemeToggle.tsx`, `Topbar.tsx`, `LandingPage.tsx`, `main.tsx`, `DESIGN.md`.

## 2026-11-16: DESIGN.md is the UI source of truth
- Decision: `DESIGN.md` documents the real tokens and classes of `src/index.css`; known drift is listed in section 6, not hidden.

## 2026-11-16: Each folder is self-contained
- Decision: `frontend/` has its own CLAUDE.md, `.claude/` and docs; the API contract is owned by `../backend/docs/api-contract.md`. Works as one repository or two.
