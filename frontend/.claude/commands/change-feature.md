---
description: Change an EXISTING frontend feature safely (understand, impact, plan, change, design review, regression)
argument-hint: <feature-name> "<what to change>"
---
Change request: $ARGUMENTS

Do not edit before step 3 is approved. Do not commit.
1. UNDERSTAND: the screen/components, `route.ts`, `api.ts` methods, `types.ts`, tests. Explain how it works today with file references.
2. IMPACT: shared components, API usage (backend change needed?), `DESIGN.md` patterns, tests that will change.
3. PLAN (with @agent-ui-designer if the change is visible): exact files and edits. WAIT for approval.
4. CHANGE with @agent-frontend-dev (minimal, tests updated); REVIEW with @agent-ui-designer.
5. VERIFY: focused tests, `npm test`, `npx tsc --noEmit`.
6. DOCS: `PROGRESS.md`, `DECISIONS.md`, `DESIGN.md` if a pattern changed.
7. Summary: what changed, what was verified, what to check in the browser.
