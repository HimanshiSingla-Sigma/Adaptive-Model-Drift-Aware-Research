# AMDA Dashboard Redesign — Stage 4 Verification Report

Date: 2026-10-29. All checks ran against the isolated in-memory backend (no Supabase or Groq credentials) and the Vite dev server, in headless Chrome, unless stated otherwise. PASS means the check was run and passed; NOT TESTED means it was not run.

## Results

| Area | Check | Result |
|---|---|---|
| Build | `tsc --noEmit -p tsconfig.app.json` | PASS |
| Build | `oxlint src` | PASS (0 errors, 138 warnings, most in vendored React Bits files) |
| Build | `vite build` | PASS (main bundle 232.6 kB gzip; ElectricLogo + ogl 22.6 kB gzip, lazy) |
| Backend | No backend file changed during the dashboard work (`src/amda/*.py` newer than the tokens file) | PASS (0 files) |
| Backend | Python test suite | NOT TESTED in this stage (no backend changes; last run 359/359 at Stage 1) |
| Layout | All 11 screens (10 nav items + Settings) at 1440, 390, 320: no horizontal scroll, no clipped elements, no console errors | PASS |
| Shell | Project switcher scopes every screen; sidebar drawer below 1024 px (Escape, focus) | PASS (Stage 3 run) |
| Background | Particles is the only dashboard background; pointer-events none; static under reduced motion | PASS (Stage 3 run) |
| Decision Center | UI text matches API JSON (action, reason codes, rationale, utilities; no `[object Object]`) | PASS |
| Decision Center | Reject with reason (focus kept in dialog) → REJECTED stored and shown | PASS |
| Decision Center | Approve → Run → live status refresh → SUCCEEDED shown | PASS |
| Decision Center | Promote → policy-approval prompt → approve policy → promotion APPLIED and shown | PASS |
| Overview | Monitoring health shows stored severity, D_t, calibrated θ₁/θ₂, labelled macro-F1; lifecycle from records | PASS |
| Sign-in | Create account, sign in, wrong password (readable error), Escape, focus, labels, 1440/390/320 | PASS |
| Landing | Still loads at 1440 and 390 with no overflow or errors; 8 BlurText headings; electric hero emblem; 11 images at 2880 px; no dashboard background on the landing page | PASS |
| Landing | Computed-style fingerprint against the pre-dashboard baseline | NOT TESTED (baseline file was lost when the scratch folder was wiped) |
| Data integrity | Fabricated fallback metrics removed (Models: 0.8652 / 87.8% / 0.8540 → "Not available") | PASS (code change, verified visually) |
| Persistence | Real backend on Supabase | NOT TESTED (cloud schema is missing 6 tables and 30 columns; migration `supabase/migrations/20261029_sync_with_backend.sql` written, not applied) |
| MLflow | Registration / rollback end to end on the real backend | NOT TESTED (depends on the real backend run) |

## Re-theme approach (step 8)

Screens kept their markup and behaviour. Utility classes they used that had no CSS rule (130) were added to `src/index.css` with the shared tokens, scoped with `:where(.amda-app-shell, .amda-modal-backdrop)` so they add no specificity and cannot reach the landing page. A cascade bug was fixed: `.hidden` was declared after the responsive `sm:block` / `md:flex` rules, so those elements were hidden at every size.

## Fixes found during verification

- AutoML Studio: a dataset card showed "Selected" before anything was loaded; the project selector text ran under its arrow; step labels and connectors were invisible.
- Decision Center: polling while an attempt is QUEUED/RUNNING; `decision_state` no longer printed as `[object Object]`.
- Drift Monitor: run selector and performance Δ spacing.
- Overview: chart legend swatches; policy version read from the stored decision instead of a hard-coded "policy v1.1".
- Header: two rows at ≤420 px so the page title stays readable.

## Known limitations

- Dashboard and landing screenshots show "Local memory" because they come from the isolated test backend.
- The Overview chart's flat lines reflect the synthetic showcase project's data.
