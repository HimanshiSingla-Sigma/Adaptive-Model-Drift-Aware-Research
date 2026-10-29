import React from 'react';
import { Activity, GitBranch, ShieldCheck, History, Upload, CheckCircle2 } from 'lucide-react';
import MagicBento from './reactbits/MagicBento/MagicBento.jsx';
import { Reveal } from './ui/Reveal';
import { useMediaQuery, usePrefersReducedMotion } from './effects';
import overviewShot from '../../assets/landing/amda-overview.webp';
import driftMonitorShot from '../../assets/landing/amda-drift-monitor.webp';
import approvalsShot from '../../assets/landing/amda-approvals.webp';
import modelsShot from '../../assets/landing/amda-models.webp';
import policyShot from '../../assets/landing/amda-policy-what-if.webp';
import gateShot from '../../assets/landing/amda-candidate-gate.webp';
import { BlurHeading } from './ui/BlurHeading';

const icon = (I: React.ComponentType<{ size?: number }>) => <I size={16} />;

/**
 * React Bits Magic Bento: what one AMDA project contains. Images are real screenshots (synthetic test project);
 * no built-in Magic Bento demo visuals are used, because they show invented figures.
 */
export const InsideProject: React.FC = () => {
  const reduceMotion = usePrefersReducedMotion();
  const md = useMediaQuery('(min-width: 768px)');
  const lg = useMediaQuery('(min-width: 1024px)');
  const items = [
    { title: 'Train a first champion', description: 'Upload a CSV, pick a classifier; it must beat a majority-class baseline.', icon: icon(Upload), label: 'AutoML', image: overviewShot, colSpan: lg ? 2 : 1 },
    { title: 'Watch every batch', description: 'KS, W₁, JS distance and PSI per feature against the champion’s own data.', icon: icon(Activity), label: 'Monitor', image: driftMonitorShot, colSpan: lg ? 2 : 1, rowSpan: md ? 2 : 1 },
    { title: 'One deterministic decision', description: 'SKIP, REUSE, UPDATE or RETRAIN from measured evidence.', icon: icon(GitBranch), label: 'Decide', image: policyShot },
    { title: 'Approve, then run', description: 'Nothing executes without an approval tied to the evidence fingerprint.', icon: icon(CheckCircle2), label: 'Approve', image: approvalsShot },
    { title: 'Gate before promotion', description: 'Candidates must beat the champion on held-out rows.', icon: icon(ShieldCheck), label: 'Validate', image: gateShot },
    { title: 'Full lineage', description: 'Every model version keeps its data reference, status and MLflow run.', icon: icon(History), label: 'Govern', image: modelsShot, colSpan: lg ? 3 : 1 },
  ];

  return (
    <div className="mx-auto max-w-7xl px-6 sm:px-8">
      <Reveal>
        <span className="mb-2 block font-tech-mono text-[11px] font-bold uppercase tracking-wider text-amda-steel">Inside a project</span>
        <BlurHeading
          className="mb-3 max-w-3xl font-editorial text-3xl font-bold tracking-tight text-amda-text sm:text-4xl"
          segments={[{ text: 'From the first upload to a' }, { text: 'governed champion.', className: 'text-amda-ice' }]}
        />
        <p className="mb-8 max-w-2xl text-sm text-amda-muted sm:text-base">
          Background images are real AMDA screens from a synthetic test project.
        </p>
      </Reveal>
      <MagicBento
        items={items}
        columns={lg ? 4 : md ? 2 : 1}
        rowHeight={md ? 210 : 190}
        gap={14}
        radius={18}
        theme="dark"
        glowColor="155, 196, 221"
        enableStars={false}
        enableTilt={false}
        enableMagnetism={false}
        clickEffect={false}
        intro={!reduceMotion}
        disableAnimations={reduceMotion}
      />
    </div>
  );
};
