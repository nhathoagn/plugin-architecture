---
description: Review rules for a project that rewrites an old system. Read when `.fe-kit/config.yaml` lists the preset `legacy-rewrite`.
---

# Legacy rewrite — review

The project config names the old-system source in `legacy.source` and the change requests in `legacy.cr`.

## Preconditions (before spawning reviewers)

Run by the main session before fanning out (never inside a subagent reviewer):

- **Necessary (must have before review):**
  - Clear diff scope (`BASE..HEAD`, `--staged`, or file list).
  - Legacy reference (`legacy.source` or extracted screen spec in `legacy.cr`); if both are missing, stop and report.
  - Gate results (`gate:` commands + exit codes), or an explicit note of what was not run.
- **Sufficient (ask the user once before fan-out if the diff touches these and they were not provided):**
  - **UI design image** (Figma/screenshot) when the diff changes UI layout, labels, columns, or form structure.
  - **Original CR source** (Excel/doc/text) when the diff contains `@cr` tags, alters legacy behavior/labels, or the screen spec lacks a finalized `cr:` block.
  - **Runtime parity / browser check evidence** when the diff changes form validation, confirm flows, `onBlur`/`onChange` handlers, or SQL/data sources.
- **Ask once, never silently skip:** List all missing items in one short message and wait. If the user says to skip (e.g., "bỏ qua" / "review theo repo"), pass that scope note to reviewers and record every skipped input in one line under `Kết luận`.

## Review rules

- The old system is the business source. A behavior that matches the old system, with no change request against it, is not a finding. Do not report it. Say it only when the user asks.
- A behavior that differs from the old system, with no change request that names it, is a finding. Quote the old-system line and the new line.
- A change request wins over the old system. Quote the change-request entry.
- Do not use "the old code is written this way" to defend a code shape. The old system decides behavior, not structure.
- A message, a label, and a column order match the old system or the change request word for word, parameters included.
- An error marks the same field as the old system.
- When you cannot read the old-system source (the folder is missing or not in git), say that in one line under Kết luận. Do not guess the old behavior.
- **No orphan `@cr` tags:** Every `@cr <ID>` in code must exist in the project's `legacy.cr` source with a backing requirement. An undocumented or unbacked `@cr` is a blocking finding.
- **Full-text rules & conflict arbitration:** Read all relevant project rule files and local overrides in full (never rely on summary cards such as `CARD.md` or keyword `grep` alone). When two project rules contradict each other or code matching the old system conflicts with a project house rule without a CR, do not bounce findings across review rounds; resolve strictly by **(1)** CR / finalized local override (`~/.claude/fe-kit-overrides/<repo-name>.md`) → **(2)** newest exemplar screen in the repo → **(3)** report the unresolved conflict once clearly so the owner can decide and record it in the local override file.
- **Legacy rewrite blind spots:** Explicitly verify: (a) defaults defined outside `init` (constructors/DTOs, legacy HTML template attributes, lookup/clear/postback resets); (b) hidden event fall-through in legacy HTML templates (implicit Enter submit, missing `return false`/`preventDefault`, shared hidden dispatch inputs); and (c) per-region visibility state (shown/hidden/collapsed/disabled for each panel/table/button/banner) after `rerender` or postback — never verify text/messages alone.
- **Cross-screen pair check:** When the diff changes a screen that pairs with another screen (e.g., list + detail), check that both screens agree on shared data sources, constants, and CRs.
