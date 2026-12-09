# Fixed-viewport Fin workspace — design implementation plan

This is a **global Fin UI** change, stacked on the bank-registry functional PR #21.
All six workspaces share the same shell: Home, Money, Portfolio, Payouts,
Activity, and Reconciliation. Changes to the bank and cash accounting model
belong to the functional PR, not this design branch.

## UI rules

- Keep a persistent title bar, navigation rail, as-of date control and active
  workspace frame. Ordinary area and object navigation fetches only the
  workspace content and updates browser history, without remounting the shell.
- The document itself must not scroll on a typical desktop viewport. Collections
  use search and previous/next pages, and inspector information uses pages
  rather than a tall document.
- Home uses local tabs for balances, next actions and pending payments.
- On narrow screens, the collection and selected object's details become
  switchable views instead of a long vertical stack.
- Do not silently hide money or actions. If extreme zoom, very short screens,
  or a single indivisible widget cannot fit, allow a contained overflow as an
  accessibility fallback rather than clipping essential content.
- Keep usable HTML links when scripting is off. Financial mutations remain in
  the audited FastAPI endpoints, with CSRF, confirmation and balance history.
- No user-entered financial or account information is placed in remote
  storage, build fixtures or GitHub.

## Delivery stages

1. **Shared shell and navigation**: global viewport, stable rail/date, dynamic
   section replacement, paginated lists and detail panels, mobile view
   selector, six-area server regression coverage. This is the first commit.
2. **Forms and dense detail views**: replace lengthy forms with compact,
   step-based dialogs; audit every create/edit/delete/confirm/import path
   for complete validation, accessible focus, keyboard use and no lost data.
3. **Content fit and performance**: layout measurements, responsive and zoom
   tests, multi-currency and long-bank-name cases, network-error handling,
   script-disabled fallback and partial-refresh checks.

## Acceptance checks

Check at 1440x900, 1366x768, 1024x768 and a narrow phone-width viewport;
test browser zoom 100%, 125% and 200% with synthetic data. The app shell must
remain stable while navigating each of the six areas; page controls must
reach every item and preserve selection. Stress test long IBANs, many bank
accounts/cards, 50+ payouts and long forms. A true zero-scroll requirement
cannot be guaranteed under arbitrary browser zoom/accessibility text sizes:
the fallback must reveal content rather than trap or truncate it.

Run `ruff check .`, `ruff format --check .`, `python -m pytest`,
`node --check src/fin/web/static/workspace.js` and
`node --check src/fin/web/static/workspace-layout.js`; verify GitHub Actions
on Python 3.12/3.13/3.14. Do not mark manual browser checks as passed until run.

## PR topology

Functional: PR #21 targets `master`.
Design: `feat/global-fixed-workspace` starts at
`690515ee8f12e5248c76523576130ddeb9058934` and targets
`feat/bank-registry-multiaccounts-v6`; it will be re-targeted to `master`
only after PR #21 is merged and the ancestry is checked. No rebase,
history rewrite or assistant-initiated merge.


## 2026-12-08: navigation visual regression from user video

A captured Money -> Home transition momentarily rendered the pre-enhancement
Home page with all sections and the rail footnote; then the fixed tabbed
workspace appeared. This is a layout flash during a hard document navigation,
not a reason to shrink fonts or hide content. Prevent this with a small local
synchronous head bootstrap: it marks the enhanced layout before CSS is painted
when JavaScript is enabled. When JS is disabled, the accessible native HTML
fallback still scrolls normally.

The in-place navigator also handles the logo/Home URL and leaves the current
workspace intact with an error message on a fetch failure; it must not
silently fall back to an entire page reload. Keep header, rail and date picker
stable across Home, Money, Portfolio, Payouts, Activity and Reconciliation.
Manual browser replay at 30 FPS and low-powered/offline operation remain
required; source-only regression tests do not prove zero visual shift.

### Repeated section switches

Rail updates can turn relative links into absolute ones. Match the normalized
same-origin `/bank` URL so repeated clicks do not reload the document.
Chromium CI opens all six sections, returns Home via the logo, and goes back.
It verifies that no extra document is loaded and the header, rail, and date
input remain mounted.

Run the browser test locally with a disposable SQLite database:

```shell
python -m pip install -e ".[dev,browser]"
python -m playwright install chromium
python -m pytest -v browser_tests
```
