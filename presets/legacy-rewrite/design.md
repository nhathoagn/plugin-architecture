---
description: Design questions before code in a project that rewrites an old system. Read when `.fe-kit/config.yaml` lists the preset `legacy-rewrite`.
---

# Legacy rewrite — design questions

Answer each question that applies before the first edit. Write the answer under Departures / Notes, with its source line. Skip a question that does not apply.

- Which old-system event fills or reads each field you touch? Name each one with `file:line`.
- Does a change request add, remove, or rename this field, column, or message? Name the entry. With no entry, keep the old behavior.
- After submit, does the field show the value the old system normalized (trim, case, width)?
- Do the client and the server allow the same characters?
- Does each limit (maximum days, maximum rows) match the old system or the change request?
- A reversed date range: what does the old system do?
- A message: is it the same text, with the same parameters, on the same field as the old system?
- A lookup or a popup: which other fields does the old system fill on return? Does the new code fill the same fields?
- An export or a print: are the columns, their order, the headers, and the encoding the same as the old system or the change request?
- **Client-side validation & confirm order:** What is the exact check order in the old HTML/JS (client screen check → `alert`/`confirm` → server field rule → server business check), and does the client intentionally let any invalid input pass to the server after `OK`? Name `file:line`.
- **Error surface, title, and field highlight:** Where does each error appear (popup `alert`, error banner, warning block), what title does it use (or does the old code clear the header), and which field gets highlighted for FE vs BE errors?
- **Screen state on error / blur / select change:** Does an error hide previous results or detail panels? Do `onBlur`/`onChange` handlers recalculate dependent fields or toggle warnings?
- **Defaults outside `init`:** Check field defaults defined outside the `init` event (DTO/form-model initializers, HTML template `value`/`checked`/`selected` attributes, lookup/clear handlers, and postback reset branches).
- **Hidden event fall-through in legacy HTML templates:** Check implicit Enter-key form submits, `onclick`/`onchange` handlers missing `return false`/`preventDefault` that fall through to a postback, shared hidden dispatch fields, and switch/handler fall-throughs.
- **Per-region visibility state after `rerender`/postback:** Check and record the shown/hidden/collapsed/disabled state of every screen region (filter panel, header/summary, result table, detail panel, action buttons, error/warning banner) after `rerender`, validation error, lookup return, or postback — never verify text/messages alone.
- **Cross-screen parity & conflict arbitration:** If this screen belongs to a pair/group (e.g., list + detail), confirm all screens in the group use the same data source and CR list. Read all project rule files in full (never summary-only cards or keyword `grep`). When two project rules conflict with each other or a project rule conflicts with confirmed legacy behavior, resolve strictly in order: **(1)** CR or finalized local override (`~/.claude/fe-kit-overrides/<repo-name>.md`) → **(2)** newest exemplar screen in the repo → **(3)** stop, ask the user once, and record the decision in the local override file.
