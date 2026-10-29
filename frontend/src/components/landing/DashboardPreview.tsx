import React from 'react';
import { Activity, GitBranch, ShieldCheck, Info } from 'lucide-react';

/**
 * Static, labelled illustration of the AMDA workspace for the landing page showcase. It is not connected to
 * the API. The example values come from one synthetic test batch used in the 2026-10-29 browser check
 * (an inverted-label churn batch); they are not benchmark results.
 */
export const DashboardPreview: React.FC = () => {
  const features = [
    { name: 'tenure', s: 0.62 },
    { name: 'contract', s: 0.41 },
    { name: 'monthly_charges', s: 0.18 },
    { name: 'payment_method', s: 0.09 },
  ];

  return (
    <figure className="text-left" aria-label="Illustration of the AMDA monitoring and decision workspace">
      <div className="flex items-center justify-between gap-3 border-b border-amda-line px-4 py-3">
        <div className="flex items-center gap-1.5" aria-hidden="true">
          <span className="h-2.5 w-2.5 rounded-full bg-amda-line" />
          <span className="h-2.5 w-2.5 rounded-full bg-amda-line" />
          <span className="h-2.5 w-2.5 rounded-full bg-amda-line" />
        </div>
        <span className="inline-flex items-center gap-1.5 rounded-full border border-amda-ice/30 bg-amda-surface-2 px-2.5 py-1 font-tech-mono text-[11px] text-amda-ice">
          <Info size={12} aria-hidden="true" />
          Illustration · example values, not live data
        </span>
      </div>

      <div className="grid grid-cols-1 gap-3 p-4 md:grid-cols-3 md:p-5">
        <div className="rounded-xl border border-amda-line bg-amda-surface p-4">
          <div className="flex items-center gap-2 text-xs font-semibold text-amda-muted">
            <Activity size={14} className="text-amda-steel" aria-hidden="true" /> Drift severity D<sub>t</sub>
          </div>
          <div className="mt-2 font-tech-mono text-2xl font-semibold text-amda-text">0.157</div>
          <div className="mt-1 text-xs text-amda-muted">Category: high (thresholds calibrated for this batch size)</div>
        </div>
        <div className="rounded-xl border border-amda-line bg-amda-surface p-4">
          <div className="text-xs font-semibold text-amda-muted">Macro-F1 on the labelled batch</div>
          <div className="mt-2 font-tech-mono text-2xl font-semibold text-amda-text">0.264</div>
          <div className="mt-1 text-xs text-amda-muted">Absolute drop 0.363 vs the champion's baseline</div>
        </div>
        <div className="rounded-xl border border-amda-steel/40 bg-amda-surface-2 p-4">
          <div className="flex items-center gap-2 text-xs font-semibold text-amda-muted">
            <GitBranch size={14} className="text-amda-ice" aria-hidden="true" /> Policy decision
          </div>
          <div className="mt-2 font-tech-mono text-2xl font-semibold text-amda-ice">RETRAIN</div>
          <div className="mt-1 font-tech-mono text-[11px] text-amda-muted">RETRAIN_MEASURED_DEGRADATION · awaits approval</div>
        </div>

        <div className="rounded-xl border border-amda-line bg-amda-surface p-4 md:col-span-2">
          <div className="mb-3 text-xs font-semibold text-amda-muted">Per-feature drift score s<sub>j</sub></div>
          <ul className="space-y-2.5">
            {features.map((f) => (
              <li key={f.name} className="grid grid-cols-[8.5rem_1fr_3rem] items-center gap-3 text-xs">
                <span className="truncate font-tech-mono text-amda-text">{f.name}</span>
                <span className="h-1.5 overflow-hidden rounded-full bg-amda-line" aria-hidden="true">
                  <span className="block h-full rounded-full bg-amda-steel" style={{ width: `${f.s * 100}%` }} />
                </span>
                <span className="text-right font-tech-mono text-amda-muted">{f.s.toFixed(2)}</span>
              </li>
            ))}
          </ul>
        </div>
        <div className="rounded-xl border border-amda-line bg-amda-surface p-4">
          <div className="flex items-center gap-2 text-xs font-semibold text-amda-muted">
            <ShieldCheck size={14} className="text-emerald-400" aria-hidden="true" /> Candidate gate
          </div>
          <div className="mt-2 text-sm font-semibold text-amda-text">Passed on held-out batch rows</div>
          <div className="mt-1 text-xs text-amda-muted">Promotion still requires an explicit, recorded approval.</div>
        </div>
      </div>
      <figcaption className="border-t border-amda-line px-4 py-2.5 text-[11px] text-amda-muted">
        Example from a synthetic test batch. Feature scores are illustrative.
      </figcaption>
    </figure>
  );
};
