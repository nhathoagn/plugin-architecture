---
name: convergence-gate
description: Final closing gate to break review-fix loops and prevent regressions. Auto-triggers after `git merge`/`git pull`/`git rebase` (even with 0 conflict markers), after CSS/layout or symbol rename/delete edits, and before closing any bug fix, rewrite, or review loop. Enforces Post-Merge Semantic Check, CSS Cascade & Variant Sweep, Real-Data Gate, and the 6-Criteria Convergence Matrix.
---

# convergence-gate — Final Closing Gate

Use this skill as the closing gate on top of `skills/fe-kit/playbooks/fix-bug.md` and `skills/fe-kit/playbooks/review-diff.md` (do not duplicate their workflows). A bug fix, rewrite, merge, or review-fix loop is not done until every applicable check below passes.

## 1. Post-Merge Semantic Check

Triggers automatically after `git merge`, `git pull`, or `git rebase` — **even when `0` conflict markers appear**:

1. Inspect incoming changes (`git diff ORIG_HEAD..HEAD` or `git diff <base>..HEAD`) and list every exported symbol, helper, prop, or CSS class deleted or renamed.
2. Run `rg` across the entire repo for every deleted/renamed symbol to catch surviving callers, imports, or re-exports that text-level auto-merge missed.
3. Run the project's typecheck (`tsc --noEmit` / `gate:` commands), lint, and tests covering every merged/affected module before proceeding or reporting clean.

## 2. CSS Cascade & Variant Sweep

- **Layout / border / spacing edits:** Inspect runtime `getComputedStyle()` and `getBoundingClientRect()`, and audit global/theme CSS stylesheets (e.g., `common.css`, `theme.css`) across sibling and parent/child selectors (`table`, `thead`, `th`, `tr`, `td`, wrappers) so fixing one element (`tr`) does not expose a cascading rule on another (`th`).
- **Symbol / copy rename or deletion:** Sweep across multi-line/wrapped call sites and imports, half-width vs full-width variants (`()` vs `（）`, ASCII vs full-width spaces/digits/characters), and delete or wire any dead export left with `0` callers.

## 3. Real-Data Gate

- Never claim `"khớp hệ cũ"` (legacy parity) or `"0 bug"` from reading code/config alone or from mock data alone.
- Whenever verification uses mock responses, `context.route()`, or stub fixtures, attach an explicit **Mock Scope Label** stating: what was mocked, what hit real API/DB, and what remains `unverified` on real data.

## 4. 6-Criteria Convergence Matrix (Before Closing Turn)

Do not close the turn until all 6 criteria hold with observed evidence:

| # | Criterion | Pass Requirement |
|---|---|---|
| 1 | **Reproduce** | `Trigger:`, `Expected:`, `Actual:` verified with concrete runtime or test output. |
| 2 | **True Owner** | Fix lands at the upstream producer/owner; zero `??` or silent fallbacks masking bad values at downstream consumers. |
| 3 | **100% Callers** | Every caller, reader, and writer outside the diff searched (`rg`) and verified (`file:line`). |
| 4 | **Red → Green Lock** | Unit test (or repeatable Playwright E2E covering `0` / `1` / few / many rows when the repo has no FE UT runner) proven Red on `Actual` and Green on `Expected`. |
| 5 | **Boundary Probe** | `{undefined, null, "", " ", NaN, -1, 0}` probed across every touched guard, validator, parser, or parameter boundary. |
| 6 | **Clean-Context Review = 0 findings** | Fresh-context independent review at current `HEAD` reaches `0` `nên sửa` findings. |
