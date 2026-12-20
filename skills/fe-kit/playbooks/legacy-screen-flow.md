# Legacy Screen Flow — End-to-End 5-Stage Rewrite

Use this when implementing or rewriting a legacy screen or screen cluster end-to-end (`spec + UI design + CR → design → sliced build → runtime parity → review`). Project rules and `.fe-kit/config.yaml` win over this playbook on file layout, generators, and gate commands.

## Preconditions (Before Stage 1)

- **Necessary:** Target screen ID (plus any paired screens in the same cluster, e.g. list + detail) and legacy source or extracted spec. Stop if both spec and legacy source are missing.
- **Sufficient:** UI design image (Figma/screenshot) and original CR docs/spreadsheets (`Scope`, `UIUX Feedback`, or BA notes).
- **Ask once before starting:** If any sufficient item is missing, ask the user once in a single message before writing code or finalizing `cr:`; if the user explicitly skips it, record the skipped source in Stage 1.

## Stage 1 — SPEC + UI Design & CR Intake

1. **Extract legacy truth first:** Generate or verify the screen spec strictly from legacy sources (`dev/java`, `dev/template`, SQL). Never mutate legacy event, field, or SQL facts in-place to match a mockup.
2. **Inspect UI design images:** If the design export bundles multiple frames, crop each frame into its own image before reading labels, buttons, layout order, and error states.
3. **Filter CR sources:** Scan any CR spreadsheets or docs for the screen ID and its paired screens in the same cluster so no item is missed or misread.
4. **Approve departures once:** Present one `Legacy ↔ UI Design ↔ CR` comparison table to the owner for approval, then record every approved departure in the spec's `cr:` block with an explicit `source` (never invent undocumented CRs).

## Stage 2 — Design & Validation/Error Matrix (⏸ Approve before editing)

Before the first source edit, record these 4 blocks in the approved design note (plus the questions in `presets/legacy-rewrite/design.md` when active):

1. **Cluster data sources:** Confirm DB/source parity (e.g., Core vs P+) across all paired screens in the cluster (such as list + detail) so they never read the same business concept from different sources.
2. **API contract:** Endpoints, request/response shapes, HTTP statuses (e.g., 409 lock vs 422 validation), and error-title policy (`NONE` vs default heading).
3. **Validation & Error State Matrix** *(mandatory for forms and confirm flows)*:
   Record every input and confirm flow as `Field × Trigger (onBlur / onSubmit / post-confirm) × Owner (FE / BE) × Error surface & title × UI side-effect (field highlight, hide/keep results, dependent-field recalc)`. Resolve any conflict between project house rules and legacy behavior here before coding.
4. **Reuse & Shared-UI check:** Read `references/ownership.md` and `references/reuse.md`. Name existing shared services, master queries, hooks, and UI props to reuse. Before modifying any shared UI component (`components/` or `components/ui/`), check existing props/hooks and grep all callers to record the blast radius.

## Stage 3 — Sliced Build & Test (≤ 15 files per slice)

1. **Slice vertically:** Build and verify in focused slices (for example: BE + SQL + unit tests first, then FE + pure helper tests, or one screen at a time) rather than accumulating 50+ files in one unreviewed diff.
2. **Backend test rigor:** Assert real write payloads and state changes — never pass loose `Mockery::type('array')` matchers on write queries — and cover every error/throw branch and presentation/read path.
3. **Frontend pure-helper tests:** Keep pure calculation, formatting, and state-transition logic in `helpers/` and commit unit tests covering boundary inputs (`""`, `"0"`, negative, decimals, malformed strings, `null`/`undefined`). Do not write throwaway test scripts and delete them after running.
4. **Rule of Two:** If the same mechanism still fails after two fix attempts, stop patching and revise the Stage 2 design note / Validation & Error State Matrix before editing further.

## Stage 4 — Runtime Parity Gate (Before Review)

Run runtime verification before handing off to diff review so static review is not blind to browser/DB behavior:

1. **Browser parity & UI check:** Run the Stage 2 matrix scenarios against the running app and legacy/design reference at target viewport (`onBlur`/`onChange` side-effects, confirm/alert order, field highlight, hide/show results or detail panels, scrollbars, and layout).
2. **Real DB / SQL parity & smoke checks:** When queries or data sources change, run SQL parity against real/reference DBs and smoke checks that assert non-empty real data (never pass on `console.warn`).
3. **Capture evidence:** Record exact commands, exit codes, and checked scenarios so they go under `Cổng` in the review hand-off.

## Stage 5 — Focused Lens Review & Delivery

1. Run `playbooks/review-diff.md` (or `playbooks/review-invariants.md` when modifying a tested module) per slice (≤ 15 files), passing `gate:` results and Stage 4 runtime parity results under `Cổng`.
2. Fix every `nên sửa trước` and `nên sửa trong lượt này` finding in one pass, re-verify at `HEAD`, update BD docs (and generate or update the `[FEAT]` spec via `../../feature-spec/SKILL.md` when completing a screen/feature delivery, unless project rules define their own BD doc format or `.fe-kit/config.yaml` sets `feature_spec: "off"`), then run the final commit-gating verification after those files are final and commit per slice.
Edit gate: declare `Runtime owner:`, `Decision:`, and `Interface depth:` before the first edit of a source file the gate covers, as `rules/fe-implementation.md` says — and read `presets/legacy-rewrite/design.md` when `.fe-kit/config.yaml` enables `legacy-rewrite`.
