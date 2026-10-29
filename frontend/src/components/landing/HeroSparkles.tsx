/**
 * Golden Aceternity Sparkles under the hero divider (the line above "Drift metrics · Decisions"), after the
 * Aceternity sparkles demo: glowing gradient lines on the divider and particles fading downward. The particle engine
 * is lazy-loaded, sits behind the text and never takes clicks; under prefers-reduced-motion only the lines show.
 */
import React, { Suspense, lazy } from 'react';
import { usePrefersReducedMotion } from './effects';

const SparklesCore = lazy(() => import('./ui/sparkles').then((m) => ({ default: m.SparklesCore })));

const GOLD = '#F5C451';
const GOLD_LIGHT = '#FFE08A';

export const HeroSparkles: React.FC = () => {
  const reduceMotion = usePrefersReducedMotion();
  return (
    <div className="pointer-events-none absolute inset-x-0 top-0 h-32 sm:h-36" aria-hidden="true">
      {/* Glowing lines on the divider (wide soft line + narrow bright core), as in the demo */}
      <div className="absolute inset-x-[10%] top-0 h-[2px] blur-sm" style={{ background: `linear-gradient(to right, transparent, ${GOLD}, transparent)` }} />
      <div className="absolute inset-x-[10%] top-0 h-px" style={{ background: `linear-gradient(to right, transparent, ${GOLD}, transparent)` }} />
      <div className="absolute inset-x-[35%] top-0 h-[5px] blur-sm" style={{ background: `linear-gradient(to right, transparent, ${GOLD_LIGHT}, transparent)` }} />
      <div className="absolute inset-x-[35%] top-0 h-px" style={{ background: `linear-gradient(to right, transparent, ${GOLD_LIGHT}, transparent)` }} />

      {!reduceMotion && (
        <div
          className="absolute inset-0"
          // Fade the particle field out from the line downward and toward the sides (no hard edges)
          style={{
            maskImage: 'radial-gradient(ellipse 60% 100% at 50% 0%, #000 25%, transparent 75%)',
            WebkitMaskImage: 'radial-gradient(ellipse 60% 100% at 50% 0%, #000 25%, transparent 75%)',
          }}
        >
          <Suspense fallback={null}>
            <SparklesCore
              id="amda-hero-sparkles"
              background="transparent"
              minSize={0.4}
              maxSize={1.1}
              particleDensity={900}
              particleColor={GOLD}
              className="h-full w-full"
            />
          </Suspense>
        </div>
      )}
    </div>
  );
};
