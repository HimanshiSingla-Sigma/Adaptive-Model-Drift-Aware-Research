import React, { Suspense, lazy, useMemo, useState } from 'react';
import {
  Database,
  Activity,
  GitBranch,
  ShieldCheck,
  Award,
  Sparkles,
  Lock,
} from 'lucide-react';
import { useMediaQueryNow } from './effects';
import { ICONS, stageSlide, type PipelineStage } from './pipelineSlides';

// React Bits Circular Carousel (orbit preset: cards stay flat and facing the viewer so their text stays legible)
const CircularCarousel = lazy(() => import('./reactbits/CircularCarousel/CircularCarousel.jsx'));

export const ArchitectureDiagram: React.FC = () => {
  const [activeStep, setActiveStep] = useState<number>(0);
  const wide = useMediaQueryNow('(min-width: 640px)');

  const steps = [
    {
      id: 0,
      title: 'Data Sources',
      subtitle: 'Batches & Champion Reference',
      desc: 'New labelled or unlabelled batches, compared with the champion\'s recorded training data (its reference).',
      icon: Database,
      slideIcon: ICONS.database,
      summary: 'New batches, compared with the champion\'s own training data.',
      accent: 'neutral' as const,
      badge: 'INPUT',
      badgeColor: 'bg-[#192D3A] text-amda-muted',
    },
    {
      id: 1,
      title: 'Drift Analysis',
      subtitle: 'Multidimensional Metrics',
      desc: 'Per-feature Kolmogorov–Smirnov test, Wasserstein-1 distance, Jensen–Shannon distance and PSI, combined into a severity score D_t.',
      icon: Activity,
      slideIcon: ICONS.activity,
      summary: 'KS, Wasserstein-1, Jensen–Shannon and PSI per feature, combined into D_t.',
      accent: 'steel' as const,
      badge: 'OBSERVE',
      badgeColor: 'bg-[#192D3A] text-amda-steel',
    },
    {
      id: 2,
      title: 'Policy Engine',
      subtitle: 'Deterministic Policy v1.1',
      desc: 'Lower-bound utility over measured, label-based evidence selects exactly one of SKIP, REUSE, UPDATE or RETRAIN. Drift alone never triggers retraining.',
      icon: GitBranch,
      slideIcon: ICONS.gitBranch,
      summary: 'One action from measured evidence: SKIP, REUSE, UPDATE or RETRAIN.',
      accent: 'ice' as const,
      badge: 'DECIDE',
      badgeColor: 'bg-amda-ice text-amda-bg',
    },
    {
      id: 3,
      title: 'Candidate Evaluation',
      subtitle: 'Holdout Validation Gate',
      desc: 'Candidate and champion are scored on the same held-out rows; the multi-metric gate requires a macro-F1 gain with a bootstrap confidence bound above zero and no guardrail regressions.',
      icon: ShieldCheck,
      slideIcon: ICONS.shieldCheck,
      summary: 'Candidate and champion scored on the same held-out rows.',
      accent: 'steel' as const,
      badge: 'VALIDATE',
      badgeColor: 'bg-[#192D3A] text-amda-steel',
    },
    {
      id: 4,
      title: 'Model Registry',
      subtitle: 'Atomic Champion Swap',
      desc: 'Explicit, approved promotion through an atomic compare-and-swap, with MLflow lineage and rollback.',
      icon: Award,
      slideIcon: ICONS.award,
      summary: 'Approved, atomic promotion with MLflow lineage and rollback.',
      accent: 'success' as const,
      badge: 'PROMOTE',
      badgeColor: 'bg-emerald-500/15 text-emerald-300',
    },
  ];

  const slides = useMemo(
    () => steps.map((st, i) => ({
      src: stageSlide({ title: st.title, subtitle: st.subtitle, summary: st.summary, badge: st.badge, icon: st.slideIcon, accent: st.accent } as PipelineStage, i, steps.length),
      alt: `${st.title}: ${st.summary}`,
      title: st.title,
      subtitle: st.subtitle,
    })),
    // steps is static content
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [],
  );
  const active = steps[activeStep] ?? steps[0];
  const ActiveIcon = active.icon;

  return (
    <div className="w-full">
      {/* 5 stages on a React Bits Circular Carousel; the active stage's full text is shown beside it as real text */}
      <div className="grid grid-cols-1 items-center gap-6 lg:grid-cols-12">
        <div className="relative h-[290px] sm:h-[420px] lg:col-span-7">
          <Suspense fallback={null}>
            <CircularCarousel
              items={slides}
              preset="orbit"
              cardWidth={wide ? 230 : 170}
              aspectRatio={0.8}
              gap={wide ? 28 : 18}
              autoplay="step"
              interval={3.5}
              pauseOnHover
              focusOnClick
              draggable
              intro="rise"
              fadeColor="#070C10"
              depthFade={0.65}
              cornerRadius={wide ? 16 : 12}
              onChange={(index: number) => setActiveStep(index)}
            />
          </Suspense>
        </div>

        <div className="lg:col-span-5">
          <div className="rounded-2xl border border-amda-line bg-amda-surface p-5 sm:p-6" aria-hidden="true">
            <div className="mb-4 flex items-center justify-between">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-amda-steel text-amda-bg">
                <ActiveIcon size={18} />
              </div>
              <span className={`rounded-full px-2.5 py-1 font-tech-mono text-[10px] font-bold ${active.badgeColor}`}>{active.badge}</span>
            </div>
            <p className="mb-1 font-tech-mono text-[11px] text-amda-muted">Stage 0{activeStep + 1} of 05</p>
            <h4 className="font-editorial text-xl font-bold text-amda-text">{active.title}</h4>
            <p className="mb-3 font-tech-mono text-[11px] font-medium text-amda-steel">{active.subtitle}</p>
            <p className="text-sm leading-relaxed text-amda-muted">{active.desc}</p>
            <div className="mt-5 flex items-center gap-1.5">
              {steps.map((st) => (
                <span key={st.id} className={`h-1.5 rounded-full transition-all duration-300 ${st.id === activeStep ? 'w-6 bg-amda-ice' : 'w-1.5 bg-amda-line'}`} />
              ))}
            </div>
            <p className="mt-4 font-tech-mono text-[10px] text-amda-subtle">Drag, use the arrow keys, or click a card</p>
          </div>
          {/* Every stage as text for screen readers (the panel above follows the carousel visually) */}
          <ol className="sr-only">
            {steps.map((st, i) => (
              <li key={st.id}>Stage {i + 1}, {st.title} ({st.subtitle}): {st.desc}</li>
            ))}
          </ol>
        </div>
      </div>

      {/* Sidecar: Separate LLM Explanation Layer */}
      <div className="mt-6 p-4 sm:p-5 rounded-2xl bg-[#192D3A] border border-white/10 text-amda-text shadow-xl">
        <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
          <div className="flex items-center gap-3.5">
            <div className="w-9 h-9 rounded-xl bg-purple-500/20 border border-purple-400/30 text-purple-300 flex items-center justify-center shrink-0">
              <Sparkles size={18} />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="font-editorial font-bold text-sm text-white">
                  Optional: LLM Explanation Layer (Groq / LangGraph)
                </span>
                <span className="font-tech-mono text-[9px] px-2 py-0.5 rounded bg-purple-500/30 text-purple-200 border border-purple-400/30 uppercase font-semibold">
                  Explanatory Only
                </span>
              </div>
              <p className="text-xs text-amda-muted mt-0.5">
                Writes a plain-language summary of the recorded evidence. It cannot select or change an action; without a Groq key a deterministic template is used.
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0 self-end sm:self-center font-tech-mono text-xs px-3 py-1.5 rounded-xl bg-white/10 text-white border border-white/15">
            <Lock size={12} className="text-emerald-400" />
            <span>Explains only, never decides</span>
          </div>
        </div>
      </div>
    </div>
  );
};
