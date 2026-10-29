/**
 * Hero emblem: a geometric "A" (the AMDA mark) electrified with React Bits Electric Logo.
 * The effect is confined to its own square box (the component clips with overflow: hidden), so its filaments and
 * sparks never reach the heading or buttons. It pauses off-screen (the component's own IntersectionObserver).
 * Under prefers-reduced-motion, or without WebGL2, a static SVG of the same mark is shown instead.
 */
import React, { Suspense, lazy, useMemo } from 'react';
import { usePrefersReducedMotion } from './effects';

const ElectricLogo = lazy(() => import('./reactbits/ElectricLogo/ElectricLogo.jsx'));

// Geometric A: outer legs, inner counter (even-odd) and crossbar, on a 200×200 canvas
const A_PATH = 'M100 14 L182 184 H150 L132 146 H68 L50 184 H18 Z M100 66 L78 116 H122 Z';
// One thin tilted orbit, traced together with the A so the same electric effect runs along it
const ORBIT = '<ellipse cx="100" cy="112" rx="96" ry="30" transform="rotate(-18 100 112)" fill="none" stroke="#fff" stroke-width="3"/>';
const EMBLEM_SRC = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(
  `<svg xmlns="http://www.w3.org/2000/svg" width="400" height="400" viewBox="0 0 200 200"><path d="${A_PATH}" fill="#fff" fill-rule="evenodd"/>${ORBIT}</svg>`,
)}`;

const hasWebGL2 = () => {
  try {
    return !!document.createElement('canvas').getContext('webgl2');
  } catch {
    return false;
  }
};

const StaticEmblem: React.FC = () => (
  <svg viewBox="0 0 200 200" className="h-full w-full" aria-hidden="true">
    <defs>
      <filter id="amda-emblem-glow" x="-30%" y="-30%" width="160%" height="160%">
        <feGaussianBlur stdDeviation="4" result="b" />
        <feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge>
      </filter>
    </defs>
    <g transform="translate(20 20) scale(0.8)" filter="url(#amda-emblem-glow)">
      <ellipse cx="100" cy="112" rx="96" ry="30" transform="rotate(-18 100 112)" fill="none" stroke="#3B9BD3" strokeOpacity="0.55" strokeWidth="1.5" />
      <path d={A_PATH} fill="none" fillRule="evenodd" stroke="#9BC4DD" strokeWidth="2.5" strokeLinejoin="round" />
    </g>
  </svg>
);

export const HeroEmblem: React.FC<{ compact?: boolean }> = ({ compact }) => {
  const reduceMotion = usePrefersReducedMotion();
  const webgl = useMemo(hasWebGL2, []);
  const animated = webgl && !reduceMotion;
  return (
    <div
      className={`relative mx-auto aspect-square w-full ${compact ? 'max-w-[240px]' : 'max-w-[480px]'}`}
      aria-hidden="true"
      data-amda-emblem={animated ? 'electric' : 'static'}
      // Fade the square canvas edge into the page so the effect has no visible box
      style={{ maskImage: 'radial-gradient(closest-side, #000 80%, transparent 100%)', WebkitMaskImage: 'radial-gradient(closest-side, #000 80%, transparent 100%)' }}
    >
      {animated ? (
        <Suspense fallback={<StaticEmblem />}>
          <ElectricLogo
            src={EMBLEM_SRC}
            color="#9BC4DD"
            glowColor="#3B9BD3"
            scale={0.78}
            intensity={0.85}
            glow={0.7}
            thickness={1.4}
            strands={3}
            bend={0.5}
            crackle={1.1}
            arcs={compact ? 0.5 : 1}
            flicker={0.25}
            fill={0}
            speed={1.4}
            interactive={false}
            theme="dark"
          />
        </Suspense>
      ) : (
        <StaticEmblem />
      )}
    </div>
  );
};
