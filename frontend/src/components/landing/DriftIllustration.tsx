import React, { Suspense, lazy, useId, useRef, useState } from 'react';

// React Bits Laser Flow: a beam pours from the section divider onto the card's top edge (behind the card, no
// pointer events). Lazy, so the shader only loads with this section; it pauses off-screen and freezes under
// prefers-reduced-motion (built into the component). Without WebGL2 it draws nothing and the card is unchanged.
const LaserFlow = lazy(() => import('./reactbits/LaserFlow/LaserFlow.jsx'));

/** Standard normal CDF (Abramowitz-Stegun 7.1.26 erf approximation, |error| < 1.5e-7). */
const phi = (x: number) => {
  const z = Math.abs(x) / Math.SQRT2;
  const t = 1 / (1 + 0.3275911 * z);
  const erf = 1 - ((((1.061405429 * t - 1.453152027) * t + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-z * z);
  return x >= 0 ? 0.5 * (1 + erf) : 0.5 * (1 - erf);
};

/**
 * Interactive illustration: a reference N(0,1) and a batch N(μ,1). The two numbers shown are exact for these
 * two illustrated distributions (W₁ = |μ|, KS D = 2Φ(|μ|/2) − 1). They are not measurements of any dataset.
 */
export const DriftIllustration: React.FC = () => {
  const [mu, setMu] = useState(0.6);
  const cardRef = useRef<HTMLDivElement>(null);
  const sliderId = useId();
  const W = 480, H = 170, X0 = 20, X1 = 460, base = 140;
  const toX = (v: number) => X0 + ((v + 3.5) / 7.5) * (X1 - X0);
  const curve = (m: number) => {
    const pts: string[] = [];
    for (let v = -3.5; v <= 4.0001; v += 0.1) {
      const y = base - 110 * Math.exp(-0.5 * (v - m) ** 2);
      pts.push(`${toX(v).toFixed(1)},${y.toFixed(1)}`);
    }
    return `M ${pts.join(' L ')}`;
  };
  const ks = 2 * phi(Math.abs(mu) / 2) - 1;

  return (
    <div className="relative">
      <div
        className="pointer-events-none absolute -inset-x-6 bottom-0 -top-12 z-0 lg:-inset-x-16 lg:-top-28"
        style={{ maskImage: 'linear-gradient(to right, transparent, #000 14%, #000 86%, transparent)', WebkitMaskImage: 'linear-gradient(to right, transparent, #000 14%, #000 86%, transparent)' }}
        aria-hidden="true"
      >
        <Suspense fallback={null}>
          <LaserFlow
            surfaceRef={cardRef}
            beamPosition={0.5}
            color="#3B9BD3"
            intensity={1.2}
            beamWidth={1.2}
            flare={1.2}
            spread={1.2}
            fog={0.12}
            dust={1}
            streaks={1}
            dots={0.8}
            pulse={1}
            speed={1}
            mouseInteraction={false}
            dpr={Math.min(1.5, typeof window !== 'undefined' ? window.devicePixelRatio || 1 : 1)}
          />
        </Suspense>
      </div>
    <div ref={cardRef} className="relative z-10 rounded-3xl border border-amda-line bg-amda-surface p-5 sm:p-7">
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="font-editorial text-base font-bold text-amda-text">Reference vs. batch distribution</h3>
          <p className="font-tech-mono text-xs text-amda-muted">Interactive illustration · one feature</p>
        </div>
      </div>

      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label={`Two bell curves; the batch is shifted by ${mu.toFixed(2)} standard deviations`}>
        <line x1={X0} y1={base} x2={X1} y2={base} stroke="#23313B" />
        <path d={curve(0)} fill="none" stroke="#9BC4DD" strokeWidth="2.5" />
        <path d={curve(mu)} fill="none" stroke="#3B9BD3" strokeWidth="2" strokeDasharray="5 4" />
        <text x={X0} y={H - 8} fill="#94A1AA" fontSize="11" fontFamily="IBM Plex Mono">reference (solid)</text>
        <text x={X1} y={H - 8} fill="#94A1AA" fontSize="11" fontFamily="IBM Plex Mono" textAnchor="end">batch (dashed)</text>
      </svg>

      <label htmlFor={sliderId} className="mt-4 flex items-center justify-between text-xs text-amda-muted">
        <span>Shift the batch mean (in standard deviations)</span>
        <span className="font-tech-mono font-semibold text-amda-ice">{mu.toFixed(2)}</span>
      </label>
      <input
        id={sliderId}
        type="range"
        min={0}
        max={1.5}
        step={0.05}
        value={mu}
        onChange={(e) => setMu(parseFloat(e.target.value))}
        className="mt-2 w-full cursor-pointer accent-[#3B9BD3]"
      />

      <dl className="mt-5 grid grid-cols-2 gap-3 font-tech-mono text-xs">
        <div className="rounded-xl bg-amda-bg p-3">
          <dt className="text-amda-muted">Wasserstein-1 (σ units)</dt>
          <dd className="mt-1 text-base font-semibold text-amda-text">{Math.abs(mu).toFixed(3)}</dd>
        </div>
        <div className="rounded-xl bg-amda-bg p-3">
          <dt className="text-amda-muted">KS statistic D</dt>
          <dd className="mt-1 text-base font-semibold text-amda-text">{ks.toFixed(3)}</dd>
        </div>
      </dl>
      <p className="mt-3 text-[11px] leading-relaxed text-amda-muted">
        Exact for the two illustrated normal distributions. In AMDA, W₁ is normalised by the pooled range and every
        feature also gets Jensen–Shannon distance and PSI.
      </p>
    </div>
    </div>
  );
};
