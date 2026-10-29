import React from 'react';
import {
  Activity,
  GitBranch,
  ShieldCheck,
  Award,
  Layers,
  ArrowUpRight,
  TrendingUp,
  Sliders,
  CheckCircle2,
  RefreshCw,
} from 'lucide-react';

interface HeroFloatingObjectsProps {
  pointerOffset?: { x: number; y: number };
}

export const HeroFloatingObjects: React.FC<HeroFloatingObjectsProps> = ({
  pointerOffset = { x: 0, y: 0 },
}) => {
  return (
    <div className="relative w-full h-[520px] sm:h-[600px] flex items-center justify-center pointer-events-none select-none">
      {/* 
        Object A — Drift Detection (Two overlapping probability distributions)
        Floating top-left of the visual cluster
      */}
      <div
        className="absolute left-[2%] sm:left-[8%] top-[8%] sm:top-[12%] z-20 anim-float-a pointer-events-auto"
        style={{
          transform: `translate3d(${pointerOffset.x * -25}px, ${pointerOffset.y * -20}px, 0) rotate(-6deg)`,
        }}
      >
        <div className="tile-3d-box w-52 sm:w-60 p-4 bg-gradient-to-br from-[#5ea6ff] via-[#2675F5] to-[#1453c7]">
          <div className="tile-glass-shine" />

          {/* Header */}
          <div className="flex items-center justify-between mb-2 text-white">
            <div className="flex items-center gap-1.5">
              <Activity size={14} className="text-white" />
              <span className="font-tech-mono text-[10px] font-bold tracking-wider uppercase">
                Drift Analysis
              </span>
            </div>
            <span className="font-tech-mono text-[9px] px-1.5 py-0.5 rounded bg-white/20 text-white font-semibold">
              $W_1$ & KS
            </span>
          </div>

          {/* SVG Overlapping Distribution Curves */}
          <div className="h-16 w-full pt-1">
            <svg className="w-full h-full overflow-visible" viewBox="0 0 180 60">
              <defs>
                <linearGradient id="refGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#ffffff" stopOpacity="0.4" />
                  <stop offset="100%" stopColor="#ffffff" stopOpacity="0.0" />
                </linearGradient>
                <linearGradient id="currGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#DCE8FC" stopOpacity="0.3" />
                  <stop offset="100%" stopColor="#DCE8FC" stopOpacity="0.0" />
                </linearGradient>
              </defs>

              {/* Baseline Reference Gaussian Curve */}
              <path
                d="M 10 50 Q 55 5 90 20 T 170 50 Z"
                fill="url(#refGrad)"
              />
              <path
                d="M 10 50 Q 55 5 90 20 T 170 50"
                fill="none"
                stroke="#ffffff"
                strokeWidth="2"
                strokeLinecap="round"
              />

              {/* Drifted Current Distribution Curve */}
              <path
                d="M 25 50 Q 80 12 120 28 T 175 50 Z"
                fill="url(#currGrad)"
              />
              <path
                d="M 25 50 Q 80 12 120 28 T 175 50"
                fill="none"
                stroke="#DCE8FC"
                strokeWidth="1.6"
                strokeDasharray="3 3"
                strokeLinecap="round"
              />

              {/* Threshold marker */}
              <line x1="90" y1="12" x2="90" y2="50" stroke="#F6F8FC" strokeWidth="1" strokeDasharray="2 2" />
              <circle cx="90" cy="18" r="2.5" fill="#ffffff" />
            </svg>
          </div>

          <div className="flex items-center justify-between pt-2 border-t border-white/20 text-[10px] text-white/90 font-tech-mono">
            <span>Baseline $P_0(X)$</span>
            <span className="font-bold">Δ = 0.081</span>
          </div>
        </div>
      </div>

      {/* 
        Object B — Deterministic Policy Engine (REUSE, UPDATE, RETRAIN, SKIP)
        Dominant center-right tile with bold 3D depth
      */}
      <div
        className="absolute left-[38%] sm:left-[44%] top-[18%] sm:top-[22%] z-30 anim-float-b pointer-events-auto"
        style={{
          transform: `translate3d(${pointerOffset.x * -15}px, ${pointerOffset.y * -12}px, 0) rotate(3deg)`,
        }}
      >
        <div className="tile-3d-box w-60 sm:w-72 p-5 bg-gradient-to-br from-[#68b1ff] via-[#2675F5] to-[#124fbf]">
          <div className="tile-glass-shine" />

          <div className="flex items-center justify-between mb-3 text-white">
            <div className="flex items-center gap-2">
              <div className="w-6 h-6 rounded-md bg-white/25 flex items-center justify-center">
                <GitBranch size={14} className="text-white" />
              </div>
              <span className="font-editorial font-bold text-sm tracking-tight">
                Policy Engine
              </span>
            </div>
            <span className="font-tech-mono text-[9px] px-2 py-0.5 rounded-full bg-white text-[#2675F5] font-bold">
              Algorithm 1
            </span>
          </div>

          <p className="text-[11px] text-white/85 leading-snug mb-3.5">
            Deterministic multi-condition decision routing based on drift severity and validation evidence.
          </p>

          {/* 4 State Action Badges */}
          <div className="grid grid-cols-2 gap-2 text-[10px] font-tech-mono">
            <div className="flex items-center justify-between p-2 rounded-lg bg-white/15 border border-white/20 text-white">
              <span className="font-bold">REUSE</span>
              <span className="text-[8px] opacity-80">Low drift</span>
            </div>
            <div className="flex items-center justify-between p-2 rounded-lg bg-white/15 border border-white/20 text-white">
              <span className="font-bold">UPDATE</span>
              <span className="text-[8px] opacity-80">Incremental</span>
            </div>
            <div className="flex items-center justify-between p-2 rounded-lg bg-white/30 border border-white/40 text-white font-bold shadow-sm">
              <span className="flex items-center gap-1">
                <span className="w-1.5 h-1.5 rounded-full bg-emerald-300" />
                <span>RETRAIN</span>
              </span>
              <span className="text-[8px] opacity-90">Severe</span>
            </div>
            <div className="flex items-center justify-between p-2 rounded-lg bg-white/15 border border-white/20 text-white">
              <span className="font-bold">SKIP</span>
              <span className="text-[8px] opacity-80">No benefit</span>
            </div>
          </div>
        </div>
      </div>

      {/* 
        Object C — Candidate Validation & Holdout Gate
        Bottom-left tile
      */}
      <div
        className="absolute left-[8%] sm:left-[16%] bottom-[12%] sm:bottom-[16%] z-25 anim-float-c pointer-events-auto"
        style={{
          transform: `translate3d(${pointerOffset.x * -35}px, ${pointerOffset.y * -25}px, 0) rotate(5deg)`,
        }}
      >
        <div className="tile-3d-box w-52 sm:w-60 p-4 bg-gradient-to-br from-[#5aa3ff] via-[#2675F5] to-[#1556cb]">
          <div className="tile-glass-shine" />

          <div className="flex items-center justify-between mb-2 text-white">
            <div className="flex items-center gap-1.5">
              <ShieldCheck size={14} className="text-white" />
              <span className="font-tech-mono text-[10px] font-bold uppercase tracking-wider">
                Candidate Gate
              </span>
            </div>
            <span className="font-tech-mono text-[9px] px-1.5 py-0.5 rounded bg-emerald-400/30 text-emerald-100 border border-emerald-300/40 font-semibold">
              PASSED
            </span>
          </div>

          <div className="space-y-2 py-1 text-[11px] text-white">
            <div className="flex justify-between items-center">
              <span className="text-white/80">Champion Accuracy:</span>
              <span className="font-tech-mono font-bold">0.824</span>
            </div>
            <div className="flex justify-between items-center">
              <span className="text-white/80">Candidate Accuracy:</span>
              <span className="font-tech-mono font-bold text-white flex items-center gap-1">
                <span>0.867</span>
                <span className="text-[9px] text-emerald-200">+4.3%</span>
              </span>
            </div>
          </div>

          {/* Acceptance threshold bar */}
          <div className="w-full h-1.5 rounded-full bg-white/25 mt-2 overflow-hidden">
            <div className="h-full bg-white rounded-full w-[85%]" />
          </div>
          <div className="flex justify-between text-[8px] font-tech-mono text-white/70 pt-1">
            <span>Threshold: +0.01</span>
            <span>Target Achieved</span>
          </div>
        </div>
      </div>

      {/* 
        Object D — Model Lifecycle & Champion Promotion
        Top-right subtle tile
      */}
      <div
        className="absolute right-[4%] sm:right-[12%] top-[6%] sm:top-[10%] z-15 anim-float-a pointer-events-auto"
        style={{
          transform: `translate3d(${pointerOffset.x * -20}px, ${pointerOffset.y * -15}px, 0) rotate(-4deg)`,
        }}
      >
        <div className="tile-3d-box w-48 sm:w-56 p-4 bg-gradient-to-br from-[#6cb3ff] via-[#2675F5] to-[#1656ca]">
          <div className="tile-glass-shine" />

          <div className="flex items-center gap-2 mb-2 text-white">
            <Award size={14} className="text-amber-200" />
            <span className="font-tech-mono text-[10px] font-bold uppercase tracking-wider">
              Champion Lifecycle
            </span>
          </div>

          <div className="py-1 text-[11px] text-white space-y-1.5 font-tech-mono">
            <div className="flex items-center gap-2 text-white/90">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-300" />
              <span>v2.1 Candidate Verified</span>
            </div>
            <div className="flex items-center gap-2 text-white/90">
              <span className="w-1.5 h-1.5 rounded-full bg-amber-200" />
              <span>CAS Swap Lock: Ready</span>
            </div>
          </div>

          <div className="pt-2 mt-2 border-t border-white/20 flex justify-between items-center text-[9px] font-tech-mono text-white/80">
            <span>Audit Fingerprint:</span>
            <span className="text-white font-bold">SHA-256</span>
          </div>
        </div>
      </div>

      {/* 
        Object E — Continuous Data Signals
        Right-middle tile
      */}
      <div
        className="absolute right-[6%] sm:right-[16%] bottom-[16%] sm:bottom-[20%] z-20 anim-float-b pointer-events-auto"
        style={{
          transform: `translate3d(${pointerOffset.x * -30}px, ${pointerOffset.y * -20}px, 0) rotate(8deg)`,
        }}
      >
        <div className="tile-3d-box w-44 sm:w-52 p-3.5 bg-gradient-to-br from-[#5fa7ff] via-[#2675F5] to-[#124ebf]">
          <div className="tile-glass-shine" />

          <div className="flex items-center justify-between mb-2 text-white">
            <div className="flex items-center gap-1.5">
              <Layers size={13} className="text-white" />
              <span className="font-tech-mono text-[10px] font-bold uppercase tracking-wider">
                Telemetry
              </span>
            </div>
            <span className="w-2 h-2 rounded-full bg-emerald-300 animate-pulse" />
          </div>

          {/* Bar Chart Bars */}
          <div className="flex items-end gap-1.5 h-10 pt-1">
            {[45, 65, 30, 80, 55, 95, 70, 85].map((val, idx) => (
              <div
                key={idx}
                className="flex-1 bg-white/75 rounded-t-sm"
                style={{ height: `${val}%` }}
              />
            ))}
          </div>

          <div className="flex justify-between items-center pt-2 text-[9px] font-tech-mono text-white/80 border-t border-white/15">
            <span>Feature Stream</span>
            <span>Batch Active</span>
          </div>
        </div>
      </div>
    </div>
  );
};
