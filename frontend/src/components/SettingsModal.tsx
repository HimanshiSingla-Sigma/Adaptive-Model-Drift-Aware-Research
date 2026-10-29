import React from 'react';
import {
  Settings,
  X,
  Database,
  Sliders,
  Cpu,
  Shield,
  Layers,
  Terminal,
  Info,
} from 'lucide-react';
import { HealthStatus, PlatformInfo, AuthSession } from '../types';

interface SettingsModalProps {
  isOpen: boolean;
  onClose: () => void;
  health: HealthStatus | null;
  info: PlatformInfo | null;
  session: AuthSession | null;
}

export const SettingsModal: React.FC<SettingsModalProps> = ({
  isOpen,
  onClose,
  health,
  info,
  session,
}) => {
  if (!isOpen) return null;

  const persistenceMode = health?.persistence?.mode || 'Local Memory';
  const isSupabase = health?.persistence?.supabase_connected || persistenceMode.toLowerCase().includes('supabase');

  return (
    <div className="amda-modal-backdrop" onClick={onClose}>
      <div
        className="relative w-full max-w-xl p-6 rounded-2xl bg-[#0e1424] border border-white/10 shadow-2xl space-y-6"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-center justify-between pb-4 border-b border-white/[0.08]">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-indigo-500/10 border border-indigo-500/20 text-indigo-400 flex items-center justify-center">
              <Settings size={18} />
            </div>
            <div>
              <h2 className="text-base font-bold text-white">Platform Settings & Configuration</h2>
              <p className="text-xs text-text-muted">Runtime configuration (decision policy amda_policy_v1.1)</p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg text-text-muted hover:text-white hover:bg-white/5 transition"
          >
            <X size={16} />
          </button>
        </div>

        {/* Content Tabs / Sections */}
        <div className="space-y-4 max-h-[70vh] overflow-y-auto pr-1">
          {/* Persistence Configuration */}
          <div className="card p-4 rounded-xl bg-white/[0.02] border border-white/[0.06] space-y-2">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-xs font-semibold text-white">
                <Database size={14} className="text-indigo-400" />
                <span>Persistence Backend</span>
              </div>
              <span className={`badge ${isSupabase ? 'badge-green' : 'badge-blue'} text-[10px]`}>
                {isSupabase ? 'Supabase PostgreSQL' : 'Local Memory Store'}
              </span>
            </div>
            <p className="text-xs text-text-muted">
              {isSupabase
                ? 'Supabase PostgreSQL. The API uses the service-role key, so project access is enforced by the API on every request, not by row-level security.'
                : 'In-memory store. Everything is lost when the backend restarts.'}
            </p>
          </div>

          {/* Deterministic Research Protocol */}
          <div className="card p-4 rounded-xl bg-white/[0.02] border border-white/[0.06] space-y-2.5">
            <div className="flex items-center gap-2 text-xs font-semibold text-white">
              <Cpu size={14} className="text-purple-400" />
              <span>Deterministic Protocol Seeds</span>
            </div>
            <p className="text-xs text-text-muted">
              The five frozen protocol seeds used for multi-seed evaluation (protocol_v1.yaml):
            </p>
            <div className="flex items-center gap-2 flex-wrap">
              {(info?.protocol?.seeds || [42, 123, 456, 789, 1024]).map((s) => (
                <span key={s} className="px-2.5 py-1 rounded-lg bg-purple-500/10 border border-purple-500/20 text-purple-300 font-mono text-xs">
                  {s}
                </span>
              ))}
            </div>
          </div>

          {/* Algorithm 1 Thresholds */}
          <div className="card p-4 rounded-xl bg-white/[0.02] border border-white/[0.06] space-y-3">
            <div className="flex items-center gap-2 text-xs font-semibold text-white">
              <Sliders size={14} className="text-amber-400" />
              <span>Decision Policy v1.1 (configs/policies/amda_policy_v1_1.yaml)</span>
            </div>
            <div className="grid grid-cols-2 gap-3 text-xs">
              <div className="p-2.5 rounded-lg bg-black/20 border border-white/[0.04]">
                <div className="text-[10px] text-text-muted">Drift thresholds θ₁ / θ₂</div>
                <div className="font-mono font-semibold text-white mt-0.5">P95 / P99 null, per batch size</div>
              </div>
              <div className="p-2.5 rounded-lg bg-black/20 border border-white/[0.04]">
                <div className="text-[10px] text-text-muted">Degradation τ moderate / severe</div>
                <div className="font-mono font-semibold text-white mt-0.5">0.05 / 0.10 macro-F1 (absolute)</div>
              </div>
              <div className="p-2.5 rounded-lg bg-black/20 border border-white/[0.04]">
                <div className="text-[10px] text-text-muted">Costs (λ = 0.5)</div>
                <div className="font-mono font-semibold text-emerald-400 mt-0.5">retrain 1.0 · update 0.3 · reuse 0.1</div>
              </div>
              <div className="p-2.5 rounded-lg bg-black/20 border border-white/[0.04]">
                <div className="text-[10px] text-text-muted">Confidence</div>
                <div className="font-mono font-semibold text-indigo-400 mt-0.5">95% lower bound (B = 1000)</div>
              </div>
            </div>
          </div>

          {/* Active Session & Project */}
          <div className="card p-4 rounded-xl bg-white/[0.02] border border-white/[0.06] space-y-2">
            <div className="flex items-center gap-2 text-xs font-semibold text-white">
              <Shield size={14} className="text-emerald-400" />
              <span>Active Session Security</span>
            </div>
            <div className="space-y-1 text-xs text-text-secondary">
              <div className="flex justify-between">
                <span className="text-text-muted">User ID:</span>
                <span className="font-mono text-white text-[11px]">{session?.user?.id || 'guest-anonymous'}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-text-muted">User Email:</span>
                <span className="text-white text-[11px]">{session?.user?.email || 'local@amda.platform'}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-text-muted">Role:</span>
                <span className="text-emerald-400 font-semibold text-[11px] uppercase">
                  {(session?.user as any)?.role || 'PROJECT OWNER'}
                </span>
              </div>
            </div>
          </div>
        </div>

        {/* Footer */}
        <div className="flex justify-end pt-2 border-t border-white/[0.08]">
          <button
            onClick={onClose}
            className="btn btn-primary text-xs px-5 py-2"
          >
            Close Settings
          </button>
        </div>
      </div>
    </div>
  );
};
