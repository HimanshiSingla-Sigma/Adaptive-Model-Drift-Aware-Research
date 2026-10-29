/**
 * Startup screen shown when the website first loads: Aceternity Image Generation Loader sweeping "AMDA" in pixels over
 * the AMDA background. It hides once the app has rendered and the fonts are ready, after a short minimum (so it never
 * just flashes) and at most MAX_MS (so it can never block the site), then fades out and unmounts.
 */
import React, { useEffect, useState } from 'react';
import { ImageGenerationLoader } from './ImageGenerationLoader';

const MIN_MS = 900;
const MAX_MS = 4000;
const FADE_MS = 450;

export const BootLoader: React.FC = () => {
  const reduceMotion = typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const [phase, setPhase] = useState<'show' | 'leaving' | 'gone'>('show');

  useEffect(() => {
    let cancelled = false;
    const started = performance.now();
    const minMs = reduceMotion ? 300 : MIN_MS;
    // Ready = the app has painted (next frame after mount) and web fonts are loaded
    const painted = new Promise<void>((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve())));
    const fonts = (document.fonts?.ready ?? Promise.resolve()).then(() => undefined);
    const ready = Promise.all([painted, fonts]).then(() => new Promise<void>((resolve) => setTimeout(resolve, Math.max(0, minMs - (performance.now() - started)))));
    const cap = new Promise<void>((resolve) => setTimeout(resolve, MAX_MS));
    Promise.race([ready, cap]).then(() => {
      if (cancelled) return;
      setPhase('leaving');
      setTimeout(() => !cancelled && setPhase('gone'), reduceMotion ? 0 : FADE_MS);
    });
    return () => { cancelled = true; };
  }, [reduceMotion]);

  if (phase === 'gone') return null;
  return (
    <div className={`amda-boot${phase === 'leaving' ? ' is-leaving' : ''}`} role="status" aria-live="polite">
      <span className="amda-boot-label">Loading AMDA…</span>
      {/* As in the Aceternity demo, the loader sweeps across a card (here: the AMDA mark), not the whole screen */}
      <div className="amda-boot-card">
        <span className="amda-boot-mark" aria-hidden="true">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
            <polygon points="12 2 2 22 22 22" />
            <line x1="12" y1="2" x2="12" y2="22" strokeWidth="1" opacity="0.7" />
            <line x1="7" y1="12" x2="17" y2="12" strokeWidth="1.2" opacity="0.8" />
          </svg>
        </span>
        <ImageGenerationLoader
          effect="scale-wave"
          easing="ease-in-out"
          text="AMDA"
          cellSize={5}
          gap={2}
          bandHeight={64}
          duration={1800}
          colors={['#9BC4DD', '#1D4A66']}
          overlayOpacity={0.18}
        />
      </div>
    </div>
  );
};
