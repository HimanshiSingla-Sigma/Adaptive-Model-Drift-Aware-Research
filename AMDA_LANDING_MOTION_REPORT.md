# AMDA Landing Page — Motion Engineering Report (Stage 7)

Date: 2026-10-29. Scope: the public landing page only.

## Summary of changes
The landing page was rebuilt on the dark AMDA palette with scroll-driven, restrained motion, and every claim on it was brought in line with the implemented system (policy v1.1). The rest of the application is unchanged: all 10 dashboard screens were compared element by element with a pre-change baseline and are identical.

The main engineering issue found was that **Tailwind was not running** in this project: `index.css` contains a hand-written subset of utility classes, and about half of the landing page's classes had no effect. One consequence was that the hero CTA was white text on a near-white background (contrast about 1.06:1).

Tailwind v4 (already installed) is now enabled **only for the landing page**:
- `src/landing.css` loads Tailwind utilities with no preflight reset, and scans only `src/components/landing`.
- The compiled CSS is imported as a string (`?inline`) and attached as a `<style>` element while the landing page is mounted. It is removed on unmount.
- At attach time, every utility rule is scoped to `.landing-wrapper` descendants.

Two leaks were found and fixed on the way to this setup. A global stylesheet revealed a hidden dashboard-header button (`md:flex`). Mount-only loading still changed the sign-in modal's line height (`leading-relaxed`).

## Files
**Added:**
- `src/landing.css`
- `src/components/landing/DashboardPreview.tsx`
- `src/components/landing/DriftIllustration.tsx`
- `src/components/landing/WorkflowSection.tsx`
- `src/components/landing/ui/{cn.ts, AnimatedGridPattern.tsx, TextGenerateEffect.tsx, ShimmerButton.tsx, ContainerScroll.tsx, Timeline.tsx, BentoGrid.tsx, Reveal.tsx}`
- this report

**Modified:**
- `vite.config.ts` (registers `@tailwindcss/vite`)
- `package.json` and `package-lock.json`
- `src/index.css`: the `.landing-wrapper` and chapter-badge blocks only
- `src/components/landing/LandingPage.tsx` (rewritten)
- `CapabilitiesSection.tsx` (rewritten as a bento grid)
- `LandingHeader.tsx`, `LandingFooter.tsx`, `ArchitectureDiagram.tsx`, `ResearchTrustSection.tsx` (palette and text)

**Kept but no longer rendered:** `HeroFloatingObjects.tsx`, `PerspectiveGrid.tsx`. They contained invented values (Δ = 0.081, 0.824 → 0.867); they were not deleted.

**Not touched:** dashboards, auth, API, backend, database, other routes.

Backups of the pre-change landing files are in the session scratchpad (`backup_originals/landing_pre_motion/`).

## Dependencies
| Package | Version | Reason |
|---|---|---|
| motion | 14.7.1 (peer React 18 or 19) | Single animation engine for every adapted component |
| clsx, tailwind-merge | 2.1.1, 3.7.0 | `cn()` helper used by the adapted components |

No GSAP, three.js, @react-three/fiber or @tabler/icons-react was added.

## Component audit
| Library | Component | Landing-page section | Implemented? | Files changed | Verification | Reason omitted |
|---|---|---|---|---|---|---|
| Magic UI | Animated Grid Pattern | Hero background | Yes (adapted) | `ui/AnimatedGridPattern.tsx` | Rendered in browser; squares stop off-screen and under reduced motion (code) | — |
| React Bits | Split Text | Hero headline | No | — | — | Requires GSAP + SplitText plugin (second engine) |
| Aceternity | Text Generate Effect | Hero headline (used instead of Split Text) | Yes (adapted, inside semantic `<h1>`) | `ui/TextGenerateEffect.tsx` | Rendered; headline 68px at ≥1024px | — |
| Magic UI | Shimmer Button | Hero CTA, final CTA | Yes (adapted, AMDA colours, focus ring) | `ui/ShimmerButton.tsx`, `LandingFooter.tsx` | Rendered; destinations verified | — |
| Aceternity | Container Scroll Animation | Product preview | Yes (adapted: shorter track, scales up to 1, flat on mobile and under reduced motion) | `ui/ContainerScroll.tsx` | Transform measured: about 20° → about 5° → none as it scrolls; card stays inside the viewport | — |
| Aceternity | Timeline | Decision workflow | Yes (adapted: props, ResizeObserver, `<ol>`) | `ui/Timeline.tsx`, `WorkflowSection.tsx` | Rendered at 320–1920px; no overlaps | — |
| Aceternity | Tracing Beam | Workflow | No | — | — | Duplicates the Timeline's scroll beam |
| Aceternity | Bento Grid | Capabilities | Yes (adapted: rows grow with content, lucide icons) | `ui/BentoGrid.tsx`, `CapabilitiesSection.tsx` | Rendered; no clipping at 8 sizes | — |
| Aceternity | Card Spotlight | Capabilities | No; a CSS spotlight was used instead | `ui/BentoGrid.tsx` | Mouse pointers only, decorative | Pulls in three.js + @react-three/fiber |
| Aceternity | Moving Border | Final CTA | No | — | — | Duplicates the Shimmer accent |
| Magic UI | Number Ticker | Metrics | No | — | — | No verified metrics to show |
| React Bits | Count Up | Metrics | No | — | — | No verified metrics to show |
| React Bits | Scroll Reveal | Section copy | No; motion `whileInView` used instead | `ui/Reveal.tsx` | Revealed to opacity 1 when in view | Requires GSAP ScrollTrigger |

## Section behaviour
- **Header:** fades and slides in once (0.45 s). Fixed position, a translucent blurred background after scrolling, and all links kept. Below 640px it is compact (the sign-in button shows only its icon, with an aria-label).
- **Hero:** animated grid (masked, low opacity) with a soft top glow; the headline appears word by word with a blur fade; copy, CTAs and the metadata row reveal one after another. Nothing blocks interaction.
- **Preview (02):** scroll-linked perspective tilt, scale and translate, settling at mid-track. The dashboard is a labelled illustration: "Illustration · example values, not live data". Its values come from one synthetic test batch in the 2026-10-29 browser check, and the feature scores are marked illustrative.
- **Detect (03):** an interactive two-Gaussian illustration. W₁ = |μ| and KS D = 2Φ(|μ|/2) − 1 are exact for the drawn curves; the old fake "KS = W₁ × 1.6" and invented p-value are gone.
- **Decide (04):** a five-step timeline (Monitor → Detect and assess → Evaluate → Explain → Execute) with a scroll-traced beam. Action availability is stated honestly: SKIP is the default, REUSE and RETRAIN are available, and UPDATE is **Limited**, because no AutoML model type supports `partial_fit`. The section says it only describes the workflow.
- **Explore (05):** reveal-on-scroll; the architecture and research text are corrected to v1.1; a capabilities bento grid with a "Current limits" card.
- **Final CTA and footer:** Shimmer CTA and the same destinations; text corrected.

## Content corrections (rules 7–10)
**Removed:**
- "0% Stochastic"
- W₁ 0.084, KS 0.134 and p < 0.001 as facts
- "+0.043 vs Active Champion"
- "9,062 unseen instances"
- "Zero split-brain"
- the fabricated timed audit log
- latency claims (14.2 ms / 12.1 ms)
- "accuracy superiority" gate
- the "80/20 split" and "guarantee" wording

**Corrected:**
- rule P-03 "D ≥ θ₂ and Δ ≥ 0.05" now describes the v1.1 lower-bound utility
- fixed θ₁ = 0.05 now reads "calibrated per batch size"
- JS "divergence" now reads "distance"

**Kept:** ELEC2 "45,312 instances" (verified against the file).

## Verification
| Check | Result | Notes |
|---|---|---|
| `npx tsc --noEmit -p tsconfig.app.json` | **PASS** (exit 0) | The root `tsconfig.json` checks no files; this is the real check |
| `npx oxlint src/components/landing` | **PASS** (0 errors, 16 warnings) | 15 are unused imports that were already there; 1 `set-state-in-effect` comes from Magic UI's original grid code |
| `vite build --outDir <scratchpad>` | **PASS** | JS 661.65 kB (185.10 kB gzip), CSS 22.36 kB. Tracked `frontend/dist` not written. Chunk-size warning is app-wide; no pre-change size baseline was measured |
| Frontend unit tests | **NOT TESTED** | None exist in the project |
| Dashboard isolation (10 screens, 1,221 elements, 25 computed properties, 1024×768) | **PASS** | Identical to the pre-change baseline |
| Sign-in modal isolation | **PASS** | 0 differences with landing styles on or off |
| Viewports 320×568, 375×812, 390×844, 768×1024, 1024×768, 1280×800, 1440×900, 1920×1080 | **PASS** | Automated scan at 5 scroll positions each: no horizontal scroll, out-of-viewport elements, clipped buttons or overlapping text (fixed header excluded). Screenshots reviewed at 320 and 1440 |
| Links and CTAs (18 controls) | **PASS** | App destinations (Overview, AutoML Studio, Research), sign-in modal, and 8 in-page scroll targets |
| Console errors | **PASS** | None after a fresh load and a full scroll. A one-off "Invalid hook call" came from a stale Vite dependency cache after installing motion; cleared by rebuilding the cache |
| Content never left invisible | **PARTIAL** | Elements revealed to opacity 1 when in view while the pane was visible. The full-page sweep could not finish: the browser pane was hidden (0 animation frames per second), which freezes all animations at their starting state |
| Reduced motion | **NOT TESTED** (implemented in code) | The browser tool cannot emulate `prefers-reduced-motion`. Code path: `MotionConfig reducedMotion="user"`; the grid, headline, reveals, container tilt and timeline beam switch to static; shimmer, pulse and bounce stop via CSS; smooth scroll becomes instant |
| Page readable without JavaScript | **NOT APPLICABLE** | The app is a client-rendered React SPA; nothing renders without JS (unchanged from before) |

## Known issues and limitations
- The `Dₜ` subscript renders slightly loose at 320px.
- The landing stylesheet is applied when the page mounts. A very short unstyled flash is possible on slow devices; none was observed.
- Bundle size grew (motion, plus the landing CSS now inside the JS).
- The landing page's interactive drift slider is illustrative by design and labelled as such.

---

# React Bits integration (2026-10-29, second pass)

Installed as the user listed (`npx shadcn add @react-bits/<Name>-JS-CSS`). The shadcn CLI was **not** run, because it needs `shadcn init`, which would add a `@/` alias and may rewrite the global stylesheet. Instead, the same registry items (`https://reactbits.dev/r/<Name>-JS-CSS.json`) were written unchanged to `src/components/landing/reactbits/<Name>/`, each with a source header, and their declared npm dependencies were installed. All component CSS is class-prefixed (`ghost-fibers-*`, `magic-bento__*`, etc.); none collides with `index.css`.

**Mid-task change requests from the user:**
- Remove the hero layer that showed as a white box with a broken-image icon. This was the Swarm Cursor WebGL canvas, which had lost its graphics context.
- Tech Text for the hero text.
- Magic Bento wherever it applies.
- More dynamic Scroll Expand.
- Ghost Fibers across the whole page.
- Less empty space.

| Component | Section | Files | Implemented | Verification | Performance / accessibility |
|---|---|---|---|---|---|
| Ghost Fibers | Whole-page background (fixed layer) | `effects.tsx` (`PageFibers`), `LandingPage.tsx` | Yes | Canvas present and fixed at 390 and 1440 px; text readable over a contrast overlay | Lazy chunk (9.5 kB gz); `dpr` 1; no mouse or click effects; `paused` under reduced motion; static gradient fallback |
| Tech Text | Hero headline | `effects.tsx` (`HeroTechText`), `LandingPage.tsx` | Yes (component defaults; `intro="none"`) | Both lines draw (about 25k pixels each); the `assemble` intro left glyphs hidden (0 pixels), so it is not used | Canvas is `aria-hidden`; the real `<h1>` text is kept (`sr-only`); `sweep` off under reduced motion; lazy chunk (7 kB gz) |
| Scroll Expand | Hero → product preview | `ProductShowcase.tsx` | Yes (≥ 640 px with motion) | Pins and expands with zoom and title (screenshot); real Drift Monitor screenshot | Static framed screenshot on phones and under reduced motion; required changing `.landing-wrapper`, `html` and `body` from `overflow-x: hidden` to `clip` (hidden broke `position: sticky`) |
| Magic Bento | New "Inside a project" section | `InsideProject.tsx` | Yes | 6 cards at all sizes | Built-in demo visuals not used (they show invented figures such as "$48.2k", "+18%" and Slack/GitHub logos); backgrounds are real screenshots; tilt, magnetism and stars off; animations off under reduced motion |
| Electric Border | Static showcase frame; final CTA | `ProductShowcase.tsx`, `LandingFooter.tsx` | Yes | 1 instance at desktop, 2 on mobile and under reduced motion | `interactive` and `flicker` off; low intensity |
| Tilted Card | 2 capability cards | `CapabilitiesSection.tsx` | Yes | 2 present | No flip, no tooltip, no gyroscope; the component disables tilt on coarse pointers and reduced motion |
| Pixel Card | 2 capability cards | `CapabilitiesSection.tsx` | Yes | 2 present | Hover trigger; text stays readable; `noFocus` |
| Glass Icons | Capability icon row | `CapabilitiesSection.tsx` | Yes | 5 icons | lucide glyphs; 3 columns below 640 px |
| Masonry | "Inside the product" gallery | `ProductShowcase.tsx` (`ProductGallery`) | Yes | 5 real screenshots; no overlaps at rest (375, 390, 768, 1280, 1920) | Lightbox on, drag-reorder off; needs `@hugeicons/react` 1.1.10 and `@hugeicons/core-free-icons` 4.4.0 |
| Swarm Cursor | — | Files kept, not rendered | **Removed** at the user's request | — | Its canvas showed a lost-WebGL-context placeholder (white box, broken-image icon) |

**Other changes:**
- Five real screenshots in `src/assets/landing/*.webp` (27–68 kB each), captured from the running app on a synthetic test project.
- `reactbits.d.ts` with loose type declarations for the `.jsx` files.
- Spacing tightened throughout: section padding 24/32 → 16/20, explore gap 24 → 16, timeline steps 24 → 14, hero `min-h` 88 vh → 78 vh, footer margin 24 → 12.
- Masonry and Magic Bento make the page fuller.
- **Removed from the page:** the illustrative `DashboardPreview` (replaced by real screenshots), Container Scroll (replaced by Scroll Expand) and Animated Grid Pattern (replaced by Ghost Fibers). Their files are kept.

**Dependency changes:** `@hugeicons/react` ^1.1.10, `@hugeicons/core-free-icons` ^4.4.0 (Masonry and Magic Bento). No other packages.

## Verification (second pass)
| Check | Result |
|---|---|
| `tsc --noEmit -p tsconfig.app.json` | **PASS** |
| `oxlint src/components/landing` | **PASS** (0 errors). 46 warnings: 26 in the unchanged React Bits vendor files (React-compiler rules); the rest are unused imports that were already there, plus `only-export-components` in `effects.tsx` |
| `vite build` (scratch folder) | **PASS**. Main JS 219 kB gz (up from 185 kB); lazy chunks: Ghost Fibers, Tech Text, Scroll Expand, Masonry |
| Headless Chrome, 8 sizes × 3 modes (default, reduced motion via CDP media emulation, touch emulation), scanned at 8 scroll positions | **PASS**: no horizontal scroll, out-of-viewport elements or clipped controls at any size or mode. The only overlap hits were Masonry tiles still animating in; clean at rest and absent under reduced motion |
| Reduced motion | **PASS** (emulated): Scroll Expand falls back to the static figure, Swarm Cursor absent, fibers paused, no content left hidden |
| Content left invisible after a slow full scroll | **PASS** (default and reduced motion); the touch run's 2 hits were transient reveals |
| Console | **PASS**: no errors from the landing page. The 401s are pre-existing: `App.tsx` calls `refreshChampion()` for signed-out visitors |
| Dashboard isolation (10 screens, 1024×768) | **PASS**: identical to the original baseline |
| Keyboard and touch use of the cards | **PARTIAL**: touch emulation shows no tilt or Swarm Cursor; keyboard tab order not walked manually |

**Typography (Moerisan or Protica):** not started. Waiting for the licensed font files and the user's choice of placement.
