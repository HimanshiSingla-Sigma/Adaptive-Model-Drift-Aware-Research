import React from 'react';
import { Activity, GitBranch, ShieldCheck, History, Upload, AlertTriangle } from 'lucide-react';
import { BentoGrid, BentoGridItem } from './ui/BentoGrid';
import { Reveal } from './ui/Reveal';
import { ProductGallery } from './ProductShowcase';
import TiltedCard from './reactbits/TiltedCard/TiltedCard.jsx';
import PixelCard from './reactbits/PixelCard/PixelCard.jsx';
import GlassIcons from './reactbits/GlassIcons/GlassIcons.jsx';
import { useMediaQuery } from './effects';
import { BlurHeading } from './ui/BlurHeading';

const Icon: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-amda-surface-2 text-amda-ice" aria-hidden="true">
    {children}
  </div>
);

/** React Bits Tilted Card around a capability card: restrained tilt and a soft icy glare (no flip, no tooltip). */
const Tilted: React.FC<{ className?: string; children: React.ReactNode }> = ({ className, children }) => (
  <div className={`h-[17rem] ${className ?? ''}`}>
    <TiltedCard
      containerHeight="100%"
      containerWidth="100%"
      imageHeight="100%"
      imageWidth="100%"
      rotateAmplitude={6}
      scaleOnHover={1.02}
      showTooltip={false}
      flipOnClick={false}
      glare={0.25}
      glareColor="#9BC4DD"
      shadow={0.3}
      perspective={900}
      radius={16}
      gyroscope={false}
      floating={false}
      intro={false}
    >
      {children}
    </TiltedCard>
  </div>
);

/** React Bits Pixel Card: icy pixels revealed on hover, behind fully readable text. */
const Pixel: React.FC<{ className?: string; children: React.ReactNode }> = ({ className, children }) => (
  <PixelCard
    colors={['#192D3A', '#3B9BD3', '#9BC4DD']}
    glowColor="#3B9BD3"
    opacity={0.45}
    radius={16}
    trigger="hover"
    clickPulse={false}
    intro={false}
    noFocus
    className={`w-full ${className ?? ''}`}
    style={{
      '--pixel-card-surface': '#151C21',
      '--pixel-card-edge': '#23313B',
      '--pixel-card-edge-active': 'rgba(155,196,221,0.35)',
    } as React.CSSProperties}
  >
    {children}
  </PixelCard>
);

const ICON_ITEMS = [
  { icon: <Activity />, label: 'Drift' },
  { icon: <GitBranch />, label: 'Decisions' },
  { icon: <ShieldCheck />, label: 'Gate' },
  { icon: <History />, label: 'Lineage' },
  { icon: <Upload />, label: 'AutoML' },
];

export const CapabilitiesSection: React.FC = () => {
  const narrow = useMediaQuery('(max-width: 639px)');
  return (
    <div>
      <Reveal>
        <span className="mb-2 block font-tech-mono text-[11px] font-bold uppercase tracking-wider text-amda-steel">Capabilities</span>
        <BlurHeading
          className="mb-6 max-w-3xl font-editorial text-2xl font-bold tracking-tight text-amda-text sm:text-3xl lg:text-4xl"
          segments={[{ text: 'Built for ML systems that need more than alerts.' }]}
        />
      </Reveal>

      {/* React Bits Glass Icons: one consistent glass treatment for the capability icons (lucide glyphs) */}
      <div className="py-14 mb-10 sm:py-16" aria-label="Capability areas">
        <GlassIcons
          items={ICON_ITEMS}
          columns={narrow ? 3 : 5}
          size={narrow ? 60 : 72}
          gap={narrow ? 36 : 52}
          tint="#9BC4DD"
          tintOpacity={0.14}
          iconColor="#E3EBF2"
          labels="always"
          theme="dark"
          intro={false}
        />
      </div>

      <BentoGrid>
        <Tilted className="md:col-span-2">
          <BentoGridItem
            className="h-full"
            icon={<Icon><Activity size={18} /></Icon>}
            title="Multivariate drift monitoring"
            description="Per-feature Kolmogorov–Smirnov, Wasserstein-1, Jensen–Shannon distance, PSI and missingness, combined into one severity score with thresholds calibrated for each batch size."
          />
        </Tilted>
        <Pixel>
          <BentoGridItem
            className="h-full border-0 bg-transparent"
            icon={<Icon><GitBranch size={18} /></Icon>}
            title="Deterministic decisions"
            description="Policy v1.1 selects one action from measured, label-based evidence using a 95% lower-bound utility. No language model is in the decision path."
          />
        </Pixel>
        <Pixel>
          <BentoGridItem
            className="h-full border-0 bg-transparent"
            icon={<Icon><ShieldCheck size={18} /></Icon>}
            title="Evidence-gated promotion"
            description="A candidate must beat the champion on held-out rows (macro-F1 +0.01 with a bootstrap confidence bound above zero, no guardrail regressions) and is promoted only by explicit approval."
          />
        </Pixel>
        <Tilted className="md:col-span-2">
          <BentoGridItem
            className="h-full"
            icon={<Icon><History size={18} /></Icon>}
            title="Lineage and audit trail"
            description="Each decision keeps its inputs, reason codes and evidence fingerprint. Each model version keeps its training-data reference, status and MLflow run."
          />
        </Tilted>
        <BentoGridItem
          spotlight
          icon={<Icon><Upload size={18} /></Icon>}
          title="Dataset-agnostic AutoML"
          description="Upload a CSV and train a random forest, gradient boosting, logistic regression or decision tree classifier. The first champion must beat a majority-class baseline."
        />
        <BentoGridItem
          className="md:col-span-2"
          icon={<Icon><AlertTriangle size={18} /></Icon>}
          title="Current limits"
          description={
            <ul className="list-disc space-y-1 pl-5">
              <li>UPDATE needs an incrementally trainable model; none of the AutoML model types are.</li>
              <li>The benchmark table in the Research section is not yet produced by a reproducible run and is labelled unverified.</li>
              <li>Classification only; regression is not supported.</li>
            </ul>
          }
        />
      </BentoGrid>

      <div className="mt-20">
        <ProductGallery />
      </div>
    </div>
  );
};
