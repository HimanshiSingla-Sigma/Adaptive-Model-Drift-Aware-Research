# AMDA Authenticated Dashboard — Design Specification (Stage 2)

Date: 2026-10-29. Status: **specification only; nothing implemented.** It is based on the Stage 1 audit of the current repository.

## 0. Ground rules carried into implementation
- Every visible number comes from an existing endpoint listed in §9. Missing data is shown as "Not available", never as an estimate.
- The decision engine stays in the backend. The UI displays `selected_action`, `reason_codes`, `utility_scores` and the rest exactly as returned, with no client-side policy logic, thresholds or re-scoring.
- No API, schema, auth, policy or landing-page behaviour changes. The landing page is touched once, to import the shared tokens; its rendered output must not change, verified by a style fingerprint.
- **New dependency:** React Bits Particles (registry files only, no npm packages). No router and no chart library; see §11.

## 1. Visual reference (actual landing implementation)
| Token | Value | Use in dashboard |
|---|---|---|
| bg | `#070C10` | App background |
| surface | `#151C21` | Cards, sidebar |
| surface-2 | `#192D3A` | Active nav, selected rows, secondary panels |
| line | `#23313B` | Borders and dividers |
| ice | `#9BC4DD` | Primary emphasis, active text, focus ring |
| steel | `#3B9BD3` | Links, charts, primary button background (with `#070C10` text for contrast) |
| text | `#E3EBF2` | Body text |
| muted | `#94A1AA` | Secondary text |
| Status colours | emerald / amber / rose (existing) | Pass, warning, fail only; never decorative |

**Typography:**
- Manrope (`.font-editorial`) for page titles and section headings.
- Inter for UI text, tables and forms.
- IBM Plex Mono (`.font-tech-mono`) for IDs, metrics, reason codes and labels.
- Protica is not installed and is not used.

**Shape:**
- Radius: 12px on controls, 16px on cards.
- Borders: 1px `line`.
- Shadows: one soft level, for elevated overlays only.
- No glows on cards. At most one or two Electric Border highlights (§7).

**Mechanism:**
1. Move the tokens to `src/styles/tokens.css` (CSS variables, plain CSS, no Tailwind).
2. `index.css` maps its existing variables onto them: `--bg-canvas` → `#070C10`, `--accent-primary` → `#3B9BD3`, `--text-secondary` → `#94A1AA`, and so on.
3. The landing page's `@theme` block reads the same variables.

This re-themes the dashboard at the variable level first, then component by component. Hard-coded hex values (`#0d1220` ×33, `#111728` ×21, and others) and the indigo/purple utilities (175) are replaced inside each component as it is touched.

## 2. Background — Particles (only effect)
- **Source:** official registry item `Particles-JS-CSS`, copied unchanged to `src/components/shared/reactbits/Particles/`, with a source header, using the same method as the landing components. No npm packages.
- **Mounting:** once, in a new `AppBackground` inside the authenticated shell: `position: fixed; inset: 0; z-index: 0; pointer-events: none`. The shell content sits on `z-index: 1`; modals and toasts stay above as now.
- **Settings:**

| Setting | Value |
|---|---|
| `particleCount` | about 90 (about 50 below 768px) |
| `particleColors` | `['#9BC4DD', '#3B9BD3']` |
| `opacity` | about 0.35 |
| `speed` | 0.05 |
| `moveParticlesOnHover` | false |
| `clickBurst` | false |
| `hoverEffect` | `'parallax'` (the default; the source treats it as no pointer effect, and `'none'` is not a valid value) |
| `pixelRatio` | at most 1.5 |
| `paused` | true when the user prefers reduced motion |

- **Fallback:** a static `#070C10` background if WebGL2 is unavailable.
- **Landing page:** keeps Ghost Fibers. Because the landing page unmounts on entry to the dashboard, only one WebGL background exists at a time; this is verified by counting canvases.
- **Not added:** any other background effect (grid, gradient animation, fibers, video).

## 3. Application shell
- **Sidebar** (desktop ≥ 1024px, persistent): AMDA mark and wordmark as on the landing header. The nav items stay unchanged, in the same order: Landing, Overview, AutoML Studio, Projects, Datasets, Models, Drift Monitor, Adaptation, Approvals, Research, LangGraph & XAI, Settings. Two small visual groups help orientation: "Workspace" (Overview to Models) and "Lifecycle" (Drift Monitor to Approvals). Active item uses `surface-2` with an `ice` left bar and `aria-current="page"`. The persistence-mode card stays.
- **Header:** page title plus a one-line description per screen (from a single map), the project selector, persistence badge and account controls (existing).
- **Project selector — fixes the Stage 1 bug:** selecting a project updates a shared `activeProject` used by every screen (today only the name changes). Implemented in `App.tsx` state and passed down; there is no backend change, and AutoML Studio's own selector is kept in sync with it.
- **Tablet and mobile (< 1024px):** the sidebar becomes an off-canvas drawer opened from a header button. It traps focus, closes on Escape, keeps focus visible, and the drawer is not rendered when closed.
- **Content:** max width 1280px; 24px gutter (16px under 640px); 24px gap between cards.
- **Breadcrumbs:** only where a screen has a detail view (§5, §6).

## 4. Overview
Rows:
1. **Project summary:** project name; counts of datasets, model versions and monitoring runs; current champion version; each linked to its screen.
2. **Monitoring health:** latest completed run (time, `drift_summary` severity, D_t with its calibrated θ values, labelled performance if `labels_available`), plus the existing monitoring-history chart.
3. **Decisions:** the latest 5 decisions (action, reason codes, time, execution status) with a link to the Decision Center.
4. **Lifecycle activity:** the latest executions and promotions, from `/adaptation/projects/{pid}/executions` and champion history.
5. **Quick actions:** Train model, Evaluate a batch (opens AutoML Studio drift mode), Review approvals.

Rules:
- **Empty project:** shows "Train your first model" with a real link.
- **Missing data:** every card that has none says so ("No monitoring runs yet").
- **No invented metrics:** no health score and no trend arrows.

## 5. Projects and models
- **Projects:** card grid (existing data: champion version, champion training data, access role) plus a details drawer (datasets, versions, latest run, decisions; all existing endpoints). Selecting a project switches the active project (§3).
- **Datasets:** existing table and profile; restyled only.
- **Models:**
  - **Champion card:** the misleading labels are fixed ("Production Incumbent" → "Champion v{n}"; "Verified Holdout Performance" → "Holdout performance at registration").
  - **Version lineage:** each version shows its status (CHAMPION, CANDIDATE, REJECTED, ARCHIVED, from `/models/versions`) and gate result where recorded.
  - **MLflow table:** column kept as "Stage at logging".
  - **Champion history:** a new panel reads the existing `/adaptation/projects/{pid}/champion/history` endpoint, which has no screen yet.
- **Rollback:** the backend endpoint exists. Exposing it is a separate decision; it is **not** in this spec unless you ask.

## 6. Decision Center (replaces the Approvals screen's content; same nav item and destination)
Built from `/adaptation/projects/{pid}/decisions`, `/adaptation/decisions/{id}`, `/decisions/{id}/plan`, `/projects/{pid}/executions` and `/executions/{id}`.

| Panel | Fields (as returned) |
|---|---|
| Decision header | `selected_action`, `created_at`, project, `model_version_id`, `policy_engine_version`, `evidence_fingerprint` (short) |
| Measurements | Monitoring run link; `overall_severity_category`; `macro_f1_degradation`; `labels_available`; `labelled_count` and `labelled_class_count` |
| Thresholds | From the linked run's `calculation_config.thresholds` (calibrated θ₁/θ₂) and `decision_state` where present; shown as "threshold used", never recomputed |
| Engine output | `reason_codes`, `evidence_label` (R_t), `utility_scores` per action, `benefit_lower_bounds`, `confidence` / `confidence_by_action`, `confidence_level`, `rejected_reasons` per action, `not_modelled` |
| Rationale | `decision_reason` verbatim; optional "Explain" button (existing endpoint), labelled "LLM or template explanation; does not change the action" |
| Execution | Latest attempt `status`, `attempt` count, `execution_metrics` (candidate gate result and reasons), `error_details`, `rejection_reason`; promotion state |
| History | Table of past decisions with filters (action, executed or not) |

Actions:
- **Approve, reject, run and promote** use the existing calls and safeguards (fingerprint, champion check, U11 retries, explicit promotion reason, inline policy approval).
- **No optimistic updates:** the UI re-reads the server after every action, and shows "Completed" only when `status === 'SUCCEEDED'` (and "Promoted" only after promote returns).
- **Wording:** "deterministic policy v1.1 selected this action".

AutoML Studio keeps its inline flow unchanged (§11).

## 7. Lifecycle view (on the Decision Center and Overview)
Stages: Data → Preprocess → Train → Evaluate → Register → Monitor → Drift assessment → Decision → Adaptation → Candidate evaluation → Promotion. Each stage's state is derived only from records:

| Stage | Source | States |
|---|---|---|
| Data, Preprocess, Train, Evaluate, Register | Champion version (`/models/versions`, project status) | Done if the champion exists, otherwise "Not started" |
| Monitor, Drift | Latest monitoring run | Done, Failed or Not started |
| Decision | Latest decision | Shows the action |
| Adaptation | Latest execution status | Not started / Approved / Running / Succeeded / Failed / Rejected / Cancelled |
| Candidate evaluation | `execution_metrics.passed_validation` | Pass, Fail or Not run |
| Promotion | Champion history entry for that candidate | Done or Pending |

- Nothing defaults to done; unknown stages say so.
- Hover and focus show the source record.
- The **Electric Border** (one of the two allowed highlights) frames the stage that needs user action (for example "awaiting approval"), only when one exists. The second highlight is optional, on the latest decision card.

## 8. Shared UI states
New `src/components/shared/` primitives: `PageHeader`, `Card`, `StatusBadge`, `EmptyState`, `ErrorState` (with retry), `LoadingState` (skeleton, no fake data), `PermissionState` (for 403 responses), `ConfirmDialog` (reject / cancel / promote), `Toast` (success only after a server confirmation; errors show the server message).

`confirm()` and `alert()` in dashboard code are replaced by `ConfirmDialog` and `Toast`. Native dialogs are auto-dismissed in embedded browsers and hide errors.

## 9. Data mapping (all existing endpoints)
| Visible item | Endpoint and field |
|---|---|
| Datasets count | `GET /datasets?project_id` → length |
| Model versions and champion | `GET /models/versions?project_id`; `GET /models/champion` |
| Monitoring runs, severity, D_t, θ | `GET /monitoring/projects/{pid}/runs` → `drift_summary`, `calculation_config.thresholds`, `performance_metrics` |
| Decisions | `GET /adaptation/projects/{pid}/decisions` → record and `evidence_snapshot` fields (§6) |
| Executions and attempts | `GET /adaptation/projects/{pid}/executions` |
| Champion history | `GET /adaptation/projects/{pid}/champion/history` (new UI use; endpoint exists) |
| Project list and roles | `GET /projects` → `champion_version`, `champion_training_data`, `owner_id` |

## 10. Accessibility
- **Navigation:** landmarks (`nav`, `main`, `header`); `aria-current` on the active nav item; visible focus (2px `ice` outline); focus moves to the page heading on screen change.
- **Overlays:** the drawer and dialogs trap and restore focus.
- **Contrast:** body text and muted text both meet 4.5:1 or better (§1).
- **Colour:** status is never conveyed by colour alone (text label plus icon).
- **Tables:** proper `th` / `scope`.
- **Motion:** Particles paused and transitions under 150ms when the user prefers reduced motion; no autoplaying motion in data areas.

## 11. Scope decisions and gaps
- **AutoML Studio (1,866 lines):** only re-themed (tokens, dead-class fixes, `confirm()` → `ConfirmDialog`). Its workflow and API calls are not restructured, to limit regression risk.
- **No router:** screens remain `activeTab` states; deep links would need a router dependency (separate approval).
- **No chart library:** existing SVG charts are restyled. Charts not supported by existing data are not added.
- **Missing backend capabilities (not simulated):** a cross-project "all decisions" feed (endpoints are per project); per-stage timestamps for preprocessing and training (only the version creation time exists); model "health" scores (none exist).
- **Policy what-if screen ("Adaptation"):** kept, clearly labelled as a simulator. Note: it stores a decision record on each evaluation (backend behaviour, unchanged).

## 12. Files proposed for change
- **New:** `src/styles/tokens.css`, `src/components/shared/*` (primitives, `AppBackground`, Particles registry files and type declarations), `src/components/DecisionCenter.tsx`, `src/components/LifecycleView.tsx`, `src/components/ProjectDetails.tsx`.
- **Modified (dashboard):** `App.tsx` (active project, background, drawer state), `index.css` (token mapping, dead-class fixes), `Sidebar.tsx`, `Header.tsx`, `OverviewTab.tsx`, `ProjectsTab.tsx`, `ModelsTab.tsx`, `MonitoringTab.tsx`, `DataStudioTab.tsx`, `ApprovalsTab.tsx` (renders `DecisionCenter`), `AutoMLStudioTab.tsx` (re-theme only), `SettingsModal.tsx`, `AuthModal.tsx`, `ResearchTab.tsx`, `OrchestrationTab.tsx`, `PolicyTab.tsx` (re-theme), `api/client.ts` (add `getChampionHistory` for the existing endpoint).
- **Landing:** `src/landing.css` imports `tokens.css` (no visual change; verified).
- **Possibly removed:** `Navbar.tsx` (unused; removed only with your approval).
- **Protected:** everything under `src/amda/` (backend), `supabase/`, `configs/`, `protocol_*.yaml`, and the landing components.

## 13. Regression risks and verification plan
| Risk | Mitigation and check |
|---|---|
| Token re-mapping shifts the landing page | Landing computed-style fingerprint before and after must be identical |
| Re-theme breaks layout | Headless Chrome scan at 8 sizes for each screen (overflow, overlap, clipped controls) |
| Project switching wiring | Script: create 2 projects, switch, confirm every screen requests the new `project_id` (network log) |
| Decision Center shows stale or false states | Run decide → approve → run → promote and reject / fail / retry flows on the isolated backend; compare UI text with API JSON |
| Particles blocks interaction or duplicates | Count canvases (exactly 1), `elementFromPoint` hits content not the canvas, reduced-motion pauses it |
| Accessibility | Keyboard walk of shell, drawer, dialogs; axe-core is not installed, so contrast is checked by computation |
| Backend untouched | Full backend suite (359 tests) after each stage; `git diff --stat src/amda` stays empty |

Commands: `tsc --noEmit -p tsconfig.app.json`, `oxlint src`, `vite build` (scratch folder), backend `unittest`, headless Chrome scripts (CDP), and the before/after style fingerprints.

## 14. Implementation order (after approval)
1. Tokens and shell (sidebar, header, drawer, active-project fix).
2. Particles background.
3. Shared state components.
4. Overview.
5. Projects and Models.
6. Drift Monitor.
7. Decision Center and Lifecycle.
8. Re-theme the remaining screens.

Each step is followed by the diff review and checks in §13, with a report and a stop if anything regresses.
