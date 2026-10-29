import React, { Suspense, lazy } from 'react';
import driftMonitorShot from '../../assets/landing/amda-drift-monitor.webp';
import overviewShot from '../../assets/landing/amda-overview.webp';
import approvalsShot from '../../assets/landing/amda-approvals.webp';
import modelsShot from '../../assets/landing/amda-models.webp';
import policyShot from '../../assets/landing/amda-policy-what-if.webp';
import { useMediaQuery, usePrefersReducedMotion } from './effects';
import ElectricBorder from './reactbits/ElectricBorder/ElectricBorder.jsx';

const ScrollExpand = lazy(() => import('./reactbits/ScrollExpand/ScrollExpand.jsx'));
const Masonry = lazy(() => import('./reactbits/Masonry/Masonry.jsx'));

/** Real screenshots of the running app (synthetic test project, 2026-10-29); not mock-ups. */
const CAPTION = 'Real AMDA screen · synthetic test project';

const StaticShot: React.FC = () => (
  <ElectricBorder color="#9BC4DD" glowColor="#3B9BD3" intensity={0.5} glow={0.4} flicker={0} chaos={0.3} speed={0.6} interactive={false} borderRadius={20}>
    <figure className="overflow-hidden rounded-[20px] border border-amda-line bg-amda-surface">
      <img src={driftMonitorShot} alt="AMDA Drift Monitor: per-feature drift statistics and performance evidence for a monitoring run" className="block h-auto w-full" loading="lazy" width={1440} height={900} />
      <figcaption className="border-t border-amda-line px-4 py-2.5 text-[11px] text-amda-muted">{CAPTION}</figcaption>
    </figure>
  </ElectricBorder>
);

/**
 * React Bits Scroll Expand: on wide screens with motion allowed, the Drift Monitor screenshot grows from a framed
 * card to the full viewport as the user scrolls out of the hero. Elsewhere the same screenshot is shown statically.
 */
export const ProductShowcase: React.FC = () => {
  const wide = useMediaQuery('(min-width: 640px)');
  const reduceMotion = usePrefersReducedMotion();

  if (!wide || reduceMotion) {
    return (
      <div className="mx-auto max-w-5xl px-6 pt-12 pb-20 sm:px-8 sm:pb-24">
        <StaticShot />
      </div>
    );
  }
  return (
    <Suspense fallback={<div className="mx-auto max-w-5xl px-6 py-16 sm:px-8"><StaticShot /></div>}>
      <ScrollExpand
        src={driftMonitorShot}
        mediaType="image"
        alt="AMDA Drift Monitor: per-feature drift statistics and performance evidence for a monitoring run"
        useWindowScroll
        title="Drift Monitor"
        scrollHint="Scroll to open"
        startWidth={38}
        startHeight={46}
        startRadius={22}
        endRadius={0}
        mediaZoom={1.18}
        scrollDistance={0.9}
        holdDistance={0.25}
        smoothing={0.12}
        overlayScrim={0.4}
      >
        <span className="rounded-full border border-amda-line bg-amda-bg/80 px-3 py-1.5 font-tech-mono text-[11px] text-amda-ice">{CAPTION}</span>
      </ScrollExpand>
    </Suspense>
  );
};

const GALLERY = [
  { id: 'overview', img: overviewShot, title: 'Overview', description: 'Counts, monitoring history and recent decisions' },
  { id: 'drift', img: driftMonitorShot, title: 'Drift Monitor', description: 'Per-feature KS, W₁, JS, PSI and performance evidence' },
  { id: 'approvals', img: approvalsShot, title: 'Decision Center', description: 'Each decision, its evidence and the full lifecycle' },
  { id: 'models', img: modelsShot, title: 'Models', description: 'Champion, version lineage and MLflow runs' },
  { id: 'policy', img: policyShot, title: 'Policy what-if', description: 'Policy v1.1 on hypothetical evidence' },
].map((item, i) => ({ ...item, width: 1440, height: 900, alt: `AMDA ${item.title} screen (${CAPTION})`, span: i === 1 ? 2 : 1 }));

/** React Bits Masonry: a gallery of real product screens (click to open the lightbox). */
export const ProductGallery: React.FC = () => (
  <div>
    <span className="mb-2 block font-tech-mono text-[11px] font-bold uppercase tracking-wider text-amda-steel">Inside the product</span>
    <h3 className="mb-2 font-editorial text-2xl font-bold tracking-tight text-amda-text sm:text-3xl">Real screens, not mock-ups</h3>
    <p className="mb-6 max-w-2xl text-sm text-amda-muted">{CAPTION}. Select a screen to enlarge it.</p>
    <Suspense fallback={<div className="h-64 rounded-2xl border border-amda-line bg-amda-surface" />}>
      <Masonry
        items={GALLERY}
        columnWidth={300}
        gap={14}
        radius={14}
        hoverEffect="zoom"
        captions="always"
        lightbox
        draggable={false}
        parallax={0}
      />
    </Suspense>
  </div>
);
