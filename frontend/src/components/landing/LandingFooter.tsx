import React from 'react';
import { ArrowRight, LogIn, ChevronRight, Scale, ShieldCheck } from 'lucide-react';
import { ShimmerButton } from './ui/ShimmerButton';
import { Reveal } from './ui/Reveal';
import ElectricBorder from './reactbits/ElectricBorder/ElectricBorder.jsx';
import { BlurHeading } from './ui/BlurHeading';

interface LandingFooterProps {
  onOpenAuth: () => void;
  onEnterPlatform: () => void;
  onNavigateToResearch: () => void;
}

export const LandingFooter: React.FC<LandingFooterProps> = ({
  onOpenAuth,
  onEnterPlatform,
  onNavigateToResearch,
}) => {
  const scrollToSection = (id: string) => {
    const el = document.getElementById(id);
    if (el) el.scrollIntoView({ behavior: 'smooth' });
  };

  return (
    <footer className="relative z-10 w-full mt-20 border-t border-[#23313B] bg-[#192D3A]/60">
      {/* Final Cinematic Call to Action */}
      <div className="max-w-7xl mx-auto px-6 sm:px-8 pt-20 pb-16">
        <ElectricBorder color="#9BC4DD" glowColor="#3B9BD3" intensity={0.45} glow={0.35} flicker={0} chaos={0.3} speed={0.5} interactive={false} borderRadius={24}>
        <div className="p-8 sm:p-14 rounded-3xl bg-gradient-to-br from-amda-surface-2 via-amda-surface to-amda-bg border border-amda-line text-amda-text shadow-2xl shadow-black/40 relative overflow-hidden">
          {/* Subtle geometric line accents */}
          <div className="absolute right-0 top-0 bottom-0 w-1/2 bg-[radial-gradient(ellipse_at_top_right,rgba(155,196,221,0.14),transparent_70%)] pointer-events-none" />

          <Reveal className="relative z-10 max-w-2xl">
            <span className="font-tech-mono text-[11px] uppercase font-bold tracking-wider text-amda-ice mb-3 block">
              Autonomous MLOps Platform
            </span>

            <BlurHeading
              className="font-editorial text-3xl sm:text-4xl lg:text-5xl font-bold text-amda-text tracking-tight leading-tight mb-4"
              segments={[{ text: 'Make model adaptation a disciplined process.' }]}
            />

            <p className="text-sm text-amda-muted leading-relaxed mb-8">
              Bring drift signals, lifecycle policies, and model evaluation into a workflow you can inspect and improve.
            </p>

            <div className="flex flex-wrap items-center gap-4">
              <ShimmerButton onClick={onEnterPlatform} className="text-sm font-bold gap-2">
                <span>Explore AMDA</span>
                <ArrowRight size={14} aria-hidden="true" />
              </ShimmerButton>

              <button
                onClick={onNavigateToResearch}
                className="bg-white/5 hover:bg-white/10 text-amda-text border border-white/15 text-sm font-semibold px-5 py-3 rounded-[14px] transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-amda-ice"
              >
                Read the methodology
              </button>
            </div>
          </Reveal>
        </div>
        </ElectricBorder>

        {/* Footer Links & Wordmark */}
        <div className="pt-16 pb-8 grid grid-cols-1 md:grid-cols-4 gap-8 border-b border-[#23313B]">
          <div className="md:col-span-2 space-y-3">
            <div className="flex items-center gap-3">
              <div className="w-7 h-7 rounded-lg bg-amda-steel flex items-center justify-center font-bold text-white text-sm shadow-sm">
                A
              </div>
              <span className="font-editorial font-bold text-lg text-amda-text tracking-tight">
                AMDA
              </span>
            </div>
            <p className="text-xs text-amda-muted leading-relaxed max-w-md">
              Adaptive Model Drift-Aware Autonomous MLOps Platform. Dataset-agnostic drift telemetry, deterministic policy v1.1 adaptation decisions, and explicit compare-and-swap champion promotion.
            </p>
            <div className="font-tech-mono text-[10px] text-amda-muted">
              Release v4.4 · Local PostgreSQL & In-Memory Mode
            </div>
          </div>

          <div>
            <h4 className="font-tech-mono text-[11px] font-bold uppercase tracking-wider text-amda-text mb-3">
              Navigation
            </h4>
            <ul className="space-y-2 text-xs text-amda-muted font-medium">
              <li>
                <button
                  onClick={() => scrollToSection('chapter-capabilities')}
                  className="hover:text-amda-ice transition"
                >
                  Product Capabilities
                </button>
              </li>
              <li>
                <button
                  onClick={() => scrollToSection('chapter-architecture')}
                  className="hover:text-amda-ice transition"
                >
                  Technical Architecture
                </button>
              </li>
              <li>
                <button
                  onClick={() => scrollToSection('chapter-research')}
                  className="hover:text-amda-ice transition"
                >
                  Research & Methodology
                </button>
              </li>
              <li>
                <button
                  onClick={onEnterPlatform}
                  className="hover:text-amda-ice transition text-amda-steel font-semibold"
                >
                  MLOps Workspace Studio →
                </button>
              </li>
            </ul>
          </div>

          <div>
            <h4 className="font-tech-mono text-[11px] font-bold uppercase tracking-wider text-amda-text mb-3">
              Platform & Access
            </h4>
            <ul className="space-y-2 text-xs text-amda-muted font-medium">
              <li>
                <button onClick={onOpenAuth} className="hover:text-amda-ice transition">
                  Researcher Sign In
                </button>
              </li>
              <li>
                <button onClick={onOpenAuth} className="hover:text-amda-ice transition">
                  Create Workspace Account
                </button>
              </li>
              <li>
                <button onClick={onNavigateToResearch} className="hover:text-amda-ice transition">
                  ELEC2 Benchmark Baseline
                </button>
              </li>
            </ul>
          </div>
        </div>

        {/* Bottom copyright notice */}
        <div className="pt-8 flex flex-col sm:flex-row items-center justify-between text-[11px] text-amda-muted font-tech-mono gap-2">
          <span>© 2026 AMDA Autonomous MLOps Research Platform. All rights reserved.</span>
          <div className="flex items-center gap-4">
            <span>Deterministic Policy Engine</span>
            <span>•</span>
            <span>LLM explains, never decides</span>
          </div>
        </div>
      </div>
    </footer>
  );
};
