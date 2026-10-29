import React from 'react';
import { Timeline, type TimelineEntry } from './ui/Timeline';
import { BlurHeading } from './ui/BlurHeading';
import { StarBox } from './ui/StarBox';

// Every box in this section carries a React Bits Star Border (rounded-2xl = 16px radius); slightly different lap
// times keep the stars from moving in lockstep
const Card: React.FC<{ children: React.ReactNode; duration?: number }> = ({ children, duration }) => (
  <StarBox radius={16} duration={duration}>
    <div className="rounded-2xl border border-amda-line bg-amda-surface p-5 text-sm leading-relaxed text-amda-muted sm:p-6">{children}</div>
  </StarBox>
);

const ACTIONS: { action: string; status: string; tone: 'ok' | 'limited'; detail: string }[] = [
  {
    action: 'SKIP',
    status: 'Default',
    tone: 'ok',
    detail: 'Kept when evidence is weak, drift is only in the inputs (labels show no loss), labels are missing, or the data is corrupted.',
  },
  {
    action: 'REUSE',
    status: 'Available',
    tone: 'ok',
    detail: 'Switch back to an archived champion whose recorded data matches the current regime and that measurably beats the current model.',
  },
  {
    action: 'RETRAIN',
    status: 'Available',
    tone: 'ok',
    detail: 'Train a candidate on the labelled batch. It must pass the candidate gate before it can be promoted.',
  },
  {
    action: 'UPDATE',
    status: 'Limited',
    tone: 'limited',
    detail: 'Only for estimators that support incremental learning (partial_fit). None of the four model types AutoML Studio trains support it.',
  },
];

const data: TimelineEntry[] = [
  {
    step: 'STEP 01',
    title: 'Monitor',
    content: (
      <Card duration={6}>
        Each new batch is compared with the champion's own recorded training data, its reference. Batches can be
        labelled or unlabelled; AMDA records which.
      </Card>
    ),
  },
  {
    step: 'STEP 02',
    title: 'Detect and assess drift',
    content: (
      <Card duration={6.8}>
        Every feature gets a Kolmogorov–Smirnov test, Wasserstein-1 distance, Jensen–Shannon distance, PSI and a
        missingness check. They combine into a severity score D<sub>t</sub> whose low/high thresholds are calibrated
        for the batch size, so small batches are not flagged by noise alone.
      </Card>
    ),
  },
  {
    step: 'STEP 03',
    title: 'Evaluate decision factors',
    content: (
      <div className="space-y-4">
        <Card duration={5.6}>
          With labels, AMDA measures the absolute drop in macro-F1 against the champion's baseline and bootstraps a
          95% lower bound. Each action's benefit is weighed against its cost; drift on its own never triggers
          retraining. Exactly one action is selected, deterministically.
        </Card>
        <ul className="grid list-none grid-cols-1 gap-3 p-0 sm:grid-cols-2" aria-label="Adaptation actions and their availability">
          {ACTIONS.map((a, i) => (
            <li key={a.action}>
              <StarBox radius={12} duration={5.2 + i * 0.6} className="h-full">
              <div className="h-full rounded-xl border border-amda-line bg-amda-bg p-4">
              <div className="flex items-center justify-between gap-2">
                <span className="font-tech-mono text-sm font-semibold text-amda-text">{a.action}</span>
                <span
                  className={`rounded-full px-2 py-0.5 font-tech-mono text-[11px] ${
                    a.tone === 'ok' ? 'bg-emerald-500/15 text-emerald-300' : 'bg-amber-500/15 text-amber-300'
                  }`}
                >
                  {a.status}
                </span>
              </div>
              <p className="mt-2 text-xs leading-relaxed text-amda-muted">{a.detail}</p>
              </div>
              </StarBox>
            </li>
          ))}
        </ul>
      </div>
    ),
  },
  {
    step: 'STEP 04',
    title: 'Explain the selected action',
    content: (
      <Card duration={7.2}>
        Every decision stores its inputs, reason codes and an evidence fingerprint. An optional language-model
        summary can describe the evidence, but it cannot choose or change the action.
      </Card>
    ),
  },
  {
    step: 'STEP 05',
    title: 'Execute an eligible action',
    content: (
      <Card duration={6.4}>
        A person approves the decision against its fingerprint; then the action runs. A retrained or reused model
        becomes a candidate, is compared with the champion on held-out rows by the multi-metric gate, and replaces it
        only through a separate, explicit promotion with an atomic swap.
      </Card>
    ),
  },
];

export const WorkflowSection: React.FC = () => (
  <Timeline
    data={data}
    heading={
      <>
        <span className="chapter-badge-box mb-3">
          <span className="chapter-badge-num">04</span>
          <span className="chapter-badge-text">DECIDE</span>
        </span>
        <BlurHeading
          className="max-w-3xl font-editorial text-3xl font-bold leading-tight tracking-tight text-amda-text sm:text-4xl lg:text-5xl"
          segments={[{ text: 'From a new batch to an' }, { text: 'accountable decision.', className: 'text-amda-ice' }]}
        />
      </>
    }
    description={
      <p className="mt-4 max-w-2xl text-sm leading-relaxed text-amda-muted sm:text-base">
        The intended workflow, step by step. This page only describes it; nothing here runs a model or changes a
        decision.
      </p>
    }
  />
);
