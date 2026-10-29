/**
 * Landing-page wrappers around the React Bits components in ./reactbits (official JS-CSS registry files).
 * Every wrapper has a static fallback, honours prefers-reduced-motion, and keeps decorative layers out of the
 * pointer/keyboard path. Heavy WebGL effects are code-split with React.lazy.
 */
import React, { Suspense, lazy, useEffect, useRef, useState } from 'react';

const GhostFibers = lazy(() => import('./reactbits/GhostFibers/GhostFibers.jsx'));
const TechText = lazy(() => import('./reactbits/TechText/TechText.jsx'));

/** Live matchMedia value read on the first render (for layout that must not flip after mount). */
export const useMediaQueryNow = (query: string) => {
  const [matches, setMatches] = useState(() => (typeof window !== 'undefined' ? window.matchMedia(query).matches : false));
  useEffect(() => {
    const mql = window.matchMedia(query);
    const update = () => setMatches(mql.matches);
    update();
    mql.addEventListener('change', update);
    return () => mql.removeEventListener('change', update);
  }, [query]);
  return matches;
};

/** Live matchMedia value (false during the first render, then the real value). */
export const useMediaQuery = (query: string) => {
  const [matches, setMatches] = useState(false);
  useEffect(() => {
    const mql = window.matchMedia(query);
    const update = () => setMatches(mql.matches);
    update();
    mql.addEventListener('change', update);
    return () => mql.removeEventListener('change', update);
  }, [query]);
  return matches;
};

export const usePrefersReducedMotion = () => useMediaQuery('(prefers-reduced-motion: reduce)');
/** Mouse or trackpad (not touch-only devices). */
export const useFinePointer = () => useMediaQuery('(hover: hover) and (pointer: fine)');

/** Static backdrop shown while the fibers load, when WebGL2 is unavailable, and as the base layer. */
const StaticBackdrop = () => (
  <div
    aria-hidden="true"
    className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_70%_55%_at_50%_20%,rgba(59,155,211,0.14),transparent_70%)]"
  />
);

/**
 * React Bits Ghost Fibers as the background of the whole landing page: a fixed layer behind every section, with
 * slow, fine, low-opacity icy-blue fibers. It stops animating under prefers-reduced-motion.
 */
export const PageFibers: React.FC = () => {
  const reduceMotion = usePrefersReducedMotion();
  return (
    <div aria-hidden="true" className="pointer-events-none fixed inset-0 z-0 overflow-hidden">
      <StaticBackdrop />
      <div className="absolute inset-0 opacity-60">
        <Suspense fallback={null}>
          <GhostFibers
            glowColor="#3B9BD3"
            lineColor="#9BC4DD"
            secondaryColor="#3B9BD3"
            speed={0.22}
            rollSpeed={0.06}
            threads={44}
            thickness={0.7}
            particles={0.15}
            sparkle={0.1}
            glow={0.45}
            brightness={0.55}
            vignette={0.55}
            grain={0.03}
            mouseInteraction={false}
            pulseOnClick={false}
            intro={!reduceMotion}
            paused={reduceMotion}
            dpr={1}
          />
        </Suspense>
      </div>
      {/* Contrast overlay: keeps text readable above the fibers on every section */}
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_60%_50%_at_50%_45%,rgba(7,12,16,0.6),rgba(7,12,16,0.3)_75%,rgba(7,12,16,0.2))]" />
    </div>
  );
};

/**
 * React Bits Tech Text for the hero headline, with the component's default type styling (weight 600, -0.05em
 * tracking, dashed construction guides, interactive letters). It draws on a canvas, so the caller keeps the real
 * heading text in the DOM for assistive technology; this layer is aria-hidden. Static text is the fallback.
 */
export const HeroTechText: React.FC<{ text: string; accent?: boolean; fitLeft?: boolean }> = ({ text, accent, fitLeft }) => {
  const reduceMotion = usePrefersReducedMotion();
  // Size is fixed per breakpoint from the first render (no prop change right after mount); re-keyed on resize
  const pick = () => (window.innerWidth >= 1024 ? 112 : window.innerWidth >= 640 ? 80 : 46);
  const [fontSize, setFontSize] = useState(pick);
  const boxRef = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    const onResize = () => setFontSize(pick());
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, []);
  // fitLeft (two-column hero): left-aligned, and scaled down (in 4px steps, never above the breakpoint size)
  // so the text fits its column. TechText keeps a 5% margin inside its canvas; the box is widened by that
  // margin on both sides so the ink starts at the column edge.
  const [fitSize, setFitSize] = useState<number | null>(null);
  useEffect(() => {
    if (!fitLeft || !boxRef.current) return;
    const box = boxRef.current;
    const measure = () => {
      const column = box.parentElement?.getBoundingClientRect().width || 0;
      const ctx = document.createElement('canvas').getContext('2d');
      if (!column || !ctx) return;
      const base = pick();
      ctx.font = `600 ${base}px ${getComputedStyle(box).fontFamily}`;
      const ink = ctx.measureText(text).width;
      setFitSize(Math.min(base, Math.floor((base * column) / ink / 4) * 4));
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(box.parentElement || box);
    return () => ro.disconnect();
  }, [fitLeft, text]);
  const size = fitLeft && fitSize ? fitSize : fontSize;
  const color = accent ? '#9BC4DD' : '#E3EBF2';
  const fallback = (
    <span className="block font-editorial font-bold tracking-tight" style={{ fontSize: size, color, lineHeight: 1.1, textAlign: fitLeft ? 'left' : undefined }}>
      {text}
    </span>
  );
  const fitStyle = fitLeft ? { width: 'calc(100% / 0.9)', marginLeft: 'calc(-100% * 0.05 / 0.9)' } : {};
  return (
    <span ref={boxRef} aria-hidden="true" className={fitLeft ? 'block' : 'block w-full'} style={{ height: Math.round(size * 1.35), ...fitStyle }}>
      <Suspense fallback={fallback}>
        <TechText
          key={`${size}-${fitLeft ? 'l' : 'c'}`}
          text={text}
          fontSize={size}
          color={color}
          accentColor="#3B9BD3"
          intro="none"
          sweep={!reduceMotion}
          align={fitLeft ? 'left' : 'center'}
          className="h-full w-full"
        />
      </Suspense>
    </span>
  );
};
