import React, { useState, useEffect, useLayoutEffect } from 'react';
import { ArrowRight, ChevronDown } from 'lucide-react';
import { MotionConfig } from 'motion/react';
import { LandingHeader } from './LandingHeader';
import { ChapterIndicator } from './ChapterIndicator';
import { ArchitectureDiagram } from './ArchitectureDiagram';
import { CapabilitiesSection } from './CapabilitiesSection';
import { ResearchTrustSection } from './ResearchTrustSection';
import { LandingFooter } from './LandingFooter';
import { ProductShowcase } from './ProductShowcase';
import { PageFibers, HeroTechText, useMediaQueryNow } from './effects';
import { HeroEmblem } from './HeroEmblem';
import { HeroSparkles } from './HeroSparkles';
import { InsideProject } from './InsideProject';
import { DriftIllustration } from './DriftIllustration';
import { WorkflowSection } from './WorkflowSection';
import { ShimmerButton } from './ui/ShimmerButton';
import { Reveal } from './ui/Reveal';
import { HealthStatus, PlatformInfo, AuthSession } from '../../types';
// Compiled landing stylesheet (Tailwind utilities + tokens) as a string. It is attached only while the landing
// page is mounted, so the generated utilities can never restyle the application screens.
import landingCss from '../../landing.css?inline';
import { BlurHeading } from './ui/BlurHeading';

interface LandingPageProps {
  onEnterPlatform: (targetTab?: string) => void;
  onOpenAuth: () => void;
  health: HealthStatus | null;
  info: PlatformInfo | null;
  session: AuthSession | null;
}

/** Split a selector list on top-level commas (commas inside :is(), :not(), [..] are kept). */
const splitSelectors = (list: string) => {
  const parts: string[] = [];
  let depth = 0;
  let start = 0;
  for (let i = 0; i < list.length; i++) {
    const ch = list[i];
    if (ch === '(' || ch === '[') depth++;
    else if (ch === ')' || ch === ']') depth--;
    else if (ch === ',' && depth === 0) {
      parts.push(list.slice(start, i));
      start = i + 1;
    }
  }
  parts.push(list.slice(start));
  return parts.map((p) => p.trim()).filter(Boolean);
};

/**
 * Prefix every top-level utility rule with `.landing-wrapper `, so the landing utilities only match inside the
 * landing page and never restyle overlays rendered next to it (e.g. the sign-in modal). Theme variables on
 * :root/:host and nested rules (relative to their parent) are left unchanged.
 */
const scopeToLanding = (rules: CSSRuleList) => {
  for (const rule of Array.from(rules)) {
    if (rule instanceof CSSStyleRule) {
      if (/^(:root|:host)/.test(rule.selectorText)) continue;
      rule.selectorText = splitSelectors(rule.selectorText)
        .map((sel) => `.landing-wrapper ${sel}`)
        .join(', ');
    } else if (rule instanceof CSSMediaRule || rule instanceof CSSSupportsRule || rule instanceof CSSLayerBlockRule) {
      scopeToLanding(rule.cssRules);
    }
  }
};

const CHAPTERS = [
  { id: 'chapter-01', num: 1, label: 'WELCOME' },
  { id: 'chapter-02', num: 2, label: 'PREVIEW' },
  { id: 'chapter-03', num: 3, label: 'DETECT' },
  { id: 'chapter-04', num: 4, label: 'DECIDE' },
  { id: 'chapter-05', num: 5, label: 'EXPLORE' },
];

export const LandingPage: React.FC<LandingPageProps> = ({ onEnterPlatform, onOpenAuth, session }) => {
  const [activeChapter, setActiveChapter] = useState<number>(1);
  const [chapterLabel, setChapterLabel] = useState<string>('WELCOME');
  const wide = useMediaQueryNow('(min-width: 1024px)');

  useLayoutEffect(() => {
    const style = document.createElement('style');
    style.dataset.amdaLanding = 'true';
    style.textContent = landingCss;
    document.head.appendChild(style);
    if (style.sheet) scopeToLanding(style.sheet.cssRules);
    return () => style.remove();
  }, []);

  // Ensure window scrolling is enabled on the landing page
  useEffect(() => {
    document.documentElement.style.overflowY = 'visible';
    document.documentElement.style.overflowX = 'clip';
    document.body.style.overflowY = 'visible';
    document.body.style.overflowX = 'clip';
    return () => {
      document.documentElement.style.overflowY = '';
      document.documentElement.style.overflowX = '';
      document.body.style.overflowY = '';
      document.body.style.overflowX = '';
    };
  }, []);

  // Chapter indicator follows the section in view
  useEffect(() => {
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (!entry.isIntersecting) return;
          const found = CHAPTERS.find((c) => c.id === entry.target.id);
          if (found) {
            setActiveChapter(found.num);
            setChapterLabel(found.label);
          }
        });
      },
      { root: null, rootMargin: '-20% 0px -40% 0px', threshold: 0.1 },
    );
    CHAPTERS.forEach((c) => {
      const el = document.getElementById(c.id);
      if (el) observer.observe(el);
    });
    return () => observer.disconnect();
  }, []);

  // Smooth scrolling only when the user has not asked for reduced motion
  const scrollToId = (id: string) => {
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    document.getElementById(id)?.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth' });
  };

  return (
    <MotionConfig reducedMotion="user">
      <div className="landing-wrapper">
        <PageFibers />

        <LandingHeader
          onOpenAuth={onOpenAuth}
          onEnterPlatform={() => onEnterPlatform('overview')}
          hasActiveSession={!!session}
        />

        <div className="fixed bottom-6 left-6 z-40 hidden sm:block" aria-hidden="true">
          <ChapterIndicator currentChapter={activeChapter} chapterLabel={chapterLabel} />
        </div>

        <main className="relative z-10">
          {/* ================================================================ 01 HERO */}
          <section id="chapter-01" className="relative flex min-h-[78vh] flex-col justify-center overflow-hidden pt-28 pb-8">
            <div className="relative z-10 mx-auto w-full max-w-6xl px-4 text-center sm:px-8 lg:grid lg:max-w-7xl lg:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)] lg:items-center lg:gap-14 lg:text-left">
              {/* Text column (two columns from 1024px; centred single column below) */}
              <div className="min-w-0">
              <Reveal>
                <p className="inline-flex flex-wrap items-center justify-center gap-2 rounded-full border border-amda-line bg-amda-surface/80 px-3 py-1.5 font-tech-mono text-[11px] font-semibold text-amda-ice">
                  <span className="h-1.5 w-1.5 rounded-full bg-amda-steel" aria-hidden="true" />
                  DRIFT MONITORING · DETERMINISTIC POLICY · GOVERNED PROMOTION
                </p>
              </Reveal>

              <h1 className="mt-4">
                <span className="sr-only">Models change. AMDA adapts.</span>
                <HeroTechText text="Models change." fitLeft={wide} />
                <HeroTechText text="AMDA adapts." accent fitLeft={wide} />
              </h1>

              <Reveal delay={0.25}>
                <p className="mx-auto mt-2 max-w-2xl text-base leading-relaxed text-amda-muted sm:text-lg lg:mx-0">
                  Monitor drift, evaluate model changes, and make evidence-based lifecycle decisions through a
                  transparent, policy-driven MLOps workflow.
                </p>
              </Reveal>

              <Reveal delay={0.35}>
                <div className="mt-8 flex flex-wrap items-center justify-center gap-4 lg:justify-start">
                  <ShimmerButton onClick={() => onEnterPlatform('automl')} className="gap-2.5 px-7 py-4 text-sm font-bold">
                    <span>Explore AMDA</span>
                    <ArrowRight size={16} aria-hidden="true" />
                  </ShimmerButton>
                  <button
                    onClick={() => scrollToId('chapter-architecture')}
                    className="rounded-[14px] border border-amda-line bg-amda-surface/70 px-6 py-4 text-sm font-semibold text-amda-text transition duration-200 hover:border-amda-steel/50 hover:bg-amda-surface-2 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-amda-ice"
                  >
                    View the architecture
                  </button>
                </div>
              </Reveal>

              {/* Emblem below the buttons on smaller screens */}
              {!wide && (
                <div className="mx-auto mt-8 w-full max-w-[240px]">
                  <HeroEmblem compact />
                </div>
              )}

              <Reveal delay={0.45}>
                <div className="relative mx-auto mt-8 max-w-2xl lg:mx-0">
                <HeroSparkles />
                <dl className="relative z-10 flex flex-wrap items-center justify-center gap-x-6 gap-y-2 border-t border-amda-line pt-6 font-tech-mono text-xs text-amda-muted lg:justify-start">
                  <div>
                    <dt className="inline font-semibold text-amda-text">Drift metrics: </dt>
                    <dd className="inline">KS · W₁ · JS · PSI</dd>
                  </div>
                  <div>
                    <dt className="inline font-semibold text-amda-text">Decisions: </dt>
                    <dd className="inline">deterministic; an LLM only explains</dd>
                  </div>
                </dl>
                </div>
              </Reveal>
              </div>

              {/* Emblem column (desktop) */}
              {wide && (
                <div className="hidden lg:block">
                  <HeroEmblem />
                </div>
              )}
            </div>

            <div className="relative z-10 flex justify-center pt-6">
              <button
                onClick={() => scrollToId('chapter-02')}
                className="flex flex-col items-center gap-1.5 font-tech-mono text-xs text-amda-muted transition hover:text-amda-ice focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-amda-ice"
              >
                <span>DISCOVER THE WORKFLOW</span>
                <ChevronDown size={14} className="animate-bounce" aria-hidden="true" />
              </button>
            </div>
          </section>

          {/* ================================================================ 02 PRODUCT PREVIEW */}
          <section id="chapter-02" className="relative border-t border-amda-line" aria-labelledby="preview-heading">
            <div className="mx-auto max-w-4xl px-6 pt-20 text-center sm:px-8 sm:pt-28">
              <Reveal>
                <span className="chapter-badge-box mb-3">
                  <span className="chapter-badge-num">02</span>
                  <span className="chapter-badge-text">PREVIEW</span>
                </span>
                <BlurHeading
                  id="preview-heading"
                  className="justify-center font-editorial text-3xl font-bold tracking-tight text-amda-text sm:text-4xl lg:text-5xl"
                  segments={[{ text: 'One workspace,' }, { text: 'from drift to decision.', className: 'text-amda-ice' }]}
                />
                <p className="mx-auto mt-4 max-w-2xl text-sm leading-relaxed text-amda-muted sm:text-base">
                  Monitoring, the policy decision and the candidate gate sit side by side, each with the evidence
                  behind it. Scroll to open the Drift Monitor.
                </p>
              </Reveal>
            </div>
            <ProductShowcase />
          </section>

          <section className="relative border-t border-amda-line py-20 sm:py-28" aria-label="Inside a project">
            <InsideProject />
          </section>

          {/* ================================================================ 03 DETECT */}
          <section id="chapter-03" className="relative border-t border-amda-line py-20 sm:py-28" aria-labelledby="detect-heading">
            <div className="mx-auto max-w-7xl px-6 sm:px-8">
              <div className="grid grid-cols-1 items-center gap-12 lg:grid-cols-12">
                <Reveal className="space-y-4 lg:col-span-5">
                  <span className="chapter-badge-box mb-2">
                    <span className="chapter-badge-num">03</span>
                    <span className="chapter-badge-text">DETECT</span>
                  </span>
                  <BlurHeading
                    id="detect-heading"
                    className="font-editorial text-3xl font-bold leading-tight tracking-tight text-amda-text sm:text-4xl lg:text-5xl"
                    segments={[{ text: 'Change begins' }, '\n', { text: 'in the data.', className: 'text-amda-ice' }]}
                  />
                  <p className="text-sm leading-relaxed text-amda-muted sm:text-base">
                    AMDA compares every batch with the champion's own training data, feature by feature, and combines
                    the statistics into one severity score.
                  </p>
                  <ul className="space-y-2 text-sm text-amda-muted">
                    <li>· Weights: KS 0.4, Wasserstein-1 0.3, Jensen–Shannon 0.3</li>
                    <li>· Low/high thresholds calibrated for each batch size</li>
                    <li>· Drift alone never triggers retraining; labelled performance decides</li>
                  </ul>
                </Reveal>
                <Reveal delay={0.1} className="lg:col-span-7">
                  <DriftIllustration />
                </Reveal>
              </div>
            </div>
          </section>

          {/* ================================================================ 04 DECIDE (workflow) */}
          <section id="chapter-04" className="relative border-t border-amda-line pt-20 sm:pt-28" aria-label="Decision workflow">
            <WorkflowSection />
          </section>

          {/* ================================================================ 05 EXPLORE */}
          <section id="chapter-05" className="relative border-t border-amda-line py-20 sm:py-28" aria-labelledby="explore-heading">
            <div className="mx-auto max-w-7xl space-y-20 px-6 sm:space-y-24 sm:px-8">
              <Reveal>
                <span className="chapter-badge-box mb-2">
                  <span className="chapter-badge-num">05</span>
                  <span className="chapter-badge-text">EXPLORE AMDA</span>
                </span>
                <BlurHeading
                  id="explore-heading"
                  className="max-w-2xl font-editorial text-3xl font-bold leading-tight tracking-tight text-amda-text sm:text-4xl lg:text-5xl"
                  segments={[{ text: 'Build a more disciplined' }, '\n', { text: 'model lifecycle.', className: 'text-amda-ice' }]}
                />
                <p className="mt-3 max-w-2xl text-sm leading-relaxed text-amda-muted sm:text-base">
                  Explore the platform, understand its architecture, and examine how drift-aware adaptation fits into
                  your ML workflow.
                </p>
              </Reveal>

              <div id="chapter-architecture" className="scroll-mt-24 space-y-6 pt-4">
                <Reveal>
                  <span className="mb-2 block font-tech-mono text-[11px] font-bold uppercase tracking-wider text-amda-steel">
                    Technical Architecture
                  </span>
                  <h3 className="font-editorial text-2xl font-bold tracking-tight text-amda-text sm:text-3xl">
                    End-to-End Governance Pipeline
                  </h3>
                </Reveal>
                <ArchitectureDiagram />
              </div>

              <div id="chapter-capabilities" className="scroll-mt-24 pt-6">
                <CapabilitiesSection />
              </div>

              <div id="chapter-research" className="scroll-mt-24 pt-6">
                <ResearchTrustSection onNavigateToResearch={() => onEnterPlatform('research')} />
              </div>
            </div>
          </section>
        </main>

        <LandingFooter
          onOpenAuth={onOpenAuth}
          onEnterPlatform={() => onEnterPlatform('overview')}
          onNavigateToResearch={() => onEnterPlatform('research')}
        />
      </div>
    </MotionConfig>
  );
};
