# New UI

Use this when the task adds a component, page, form, or hook.

1. Read `references/ownership.md`. Record the five ownership fields in the output template in `SKILL.md`.
2. Read `references/reuse.md`. Record the reuse decision in that same template.
3. Read `references/performance.md` only if the new UI fetches, lists, or streams. Otherwise write `n/a` in the performance section and say why.
4. Read `references/code-quality.md`. Record the Code Quality section before you name files, helpers, and types. After the last edit, fill the sweep table for each file you created or edited. Follow the fix rule in Sweep.
5. Read `references/posd-checklist.md` before writing any implementation. Every interface the new UI creates — a component prop list, a hook return, an exported function signature, an error path — is designed here, not discovered in the diff: score it against O1, O2, O7, O8, O10, O13 and fill one row of the Interface Depth table per interface before the first edit. Fix a FAIL at design time; one that stays needs the reason written. After the last edit re-score the rows against the real signatures. A new UI that creates no exported interface writes `n/a` and says why.
6. Read `references/audit.md` when the new UI owns data or an action. Fill the Operational flow, Error handling, and Extension rows before you write the code, and every row after the last edit. Otherwise write `n/a` for the Audit section and say why.
7. Read `references/feature-isolation.md` when the new UI adds behavior to an existing screen, feature, or shared component. Fill its table before you write code. Otherwise (a brand-new standalone screen) write `n/a` for Feature Isolation and say why; guarantee 3 (separation) still applies.
8. Read `references/external.md`. For a match, read the installed skill file, or fetch it per that file. If none match, write `n/a` under Departures / Notes and name the skip.
9. **Validation & Error State Matrix:** For any form with validation or confirm dialogs, record a compact matrix (`field × trigger × FE/BE owner × error surface/title × UI side-effect`) before the first edit.
10. **Shared-UI Blast Radius check:** Before modifying a shared component (`components/` or `components/ui/`) to serve one screen, verify whether an existing prop/hook already solves it and grep all callers to record the blast radius.
11. **Post-feature spec:** After implementation and Verify pass for a new feature, screen, or user-facing capability (and unless `.fe-kit/config.yaml` sets `feature_spec: "off"` or project rules override it), follow `../../feature-spec/SKILL.md` to write or update the `[FEAT]` document from `../../feature-spec/templates/feature-spec.md` in `<first spec_dir>/features/<slug>.md` (`docs/features/<slug>.md` by default).

Edit gate: declare `Runtime owner:`, `Decision:`, and `Interface depth:` before the first edit of a source file the gate covers, as `rules/fe-implementation.md` says — not only `.tsx`; the gate also covers `.ts`, `.jsx`, `.js`, `.mjs`, `.cjs`, `.vue`, `.svelte`, `.astro`, `.mdx`, and the other source languages.
