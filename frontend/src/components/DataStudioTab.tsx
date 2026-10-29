import React, { useCallback, useEffect, useState } from 'react';
import { Layers, FileSpreadsheet, UploadCloud, RefreshCw, Database, Eye, AlertTriangle } from 'lucide-react';
import { api } from '../api/client';

interface DataStudioTabProps {
  projectId?: string;
}

type DatasetRow = {
  id: string;
  name: string;
  target_column?: string;
  task_type?: string;
  created_at?: string;
  rows?: number;
  cols?: number;
  sha256?: string;
};

/** Lists the project's registered datasets and their real statistical profiles. No mock data. */
export const DataStudioTab: React.FC<DataStudioTabProps> = ({ projectId }) => {
  const [datasets, setDatasets] = useState<DatasetRow[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [profile, setProfile] = useState<any>(null);
  const [loadingList, setLoadingList] = useState(false);
  const [loadingProfile, setLoadingProfile] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadDatasets = useCallback(async () => {
    if (!projectId) return;
    setLoadingList(true);
    setError(null);
    try {
      const list = await api.listDatasets(projectId);
      const withVersions = await Promise.all(
        (list || []).map(async (d: any) => {
          const detail = await api.getDataset(d.id).catch(() => null);
          const latest = (detail?.versions || []).sort(
            (a: any, b: any) => (b.version_number || 0) - (a.version_number || 0)
          )[0];
          return {
            id: d.id,
            name: d.name,
            target_column: d.target_column,
            task_type: d.task_type,
            created_at: d.created_at,
            rows: latest?.row_count,
            cols: latest?.column_count,
            sha256: latest?.sha256_hash,
          } as DatasetRow;
        })
      );
      withVersions.sort((a, b) => String(b.created_at || '').localeCompare(String(a.created_at || '')));
      setDatasets(withVersions);
    } catch (err: any) {
      setError(err?.message || 'Failed to load datasets.');
    } finally {
      setLoadingList(false);
    }
  }, [projectId]);

  useEffect(() => {
    loadDatasets();
  }, [loadDatasets]);

  const inspect = async (id: string) => {
    setActiveId(id);
    setProfile(null);
    setLoadingProfile(true);
    setError(null);
    try {
      setProfile(await api.getDatasetProfile(id));
    } catch (err: any) {
      setError(`Profile unavailable: ${err?.message || 'unknown error'}`);
    } finally {
      setLoadingProfile(false);
    }
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file || !projectId) return;
    setUploading(true);
    setError(null);
    try {
      await api.uploadDataset(file, projectId);
      await loadDatasets();
    } catch (err: any) {
      setError(`Upload failed: ${err?.message || 'unknown error'}`);
    } finally {
      setUploading(false);
    }
  };

  if (!projectId) {
    return (
      <div className="card p-6 rounded-2xl bg-[#0d1220] border border-white/[0.07] text-sm text-text-muted max-w-7xl mx-auto">
        Sign in and select a project to manage its datasets.
      </div>
    );
  }

  const active = datasets.find((d) => d.id === activeId);
  const columns: Record<string, any> = profile?.columns || {};

  return (
    <div className="space-y-6 max-w-7xl mx-auto">
      <div className="card bg-[#0e1422] border border-white/[0.08] p-6 rounded-2xl flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-indigo-500/10 text-indigo-400 border border-indigo-500/20 flex items-center justify-center font-bold">
            <Layers size={20} />
          </div>
          <div>
            <h1 className="text-xl font-bold text-white tracking-tight">Dataset Hub</h1>
            <p className="text-xs text-text-muted mt-0.5">
              Datasets registered in this project, with SHA-256 fingerprints and statistical profiles.
            </p>
          </div>
        </div>
        <button className="btn btn-secondary text-xs flex items-center gap-1.5 px-3 py-1.5" onClick={loadDatasets} disabled={loadingList}>
          <RefreshCw size={13} className={loadingList ? 'animate-spin' : ''} />
          <span>Refresh</span>
        </button>
      </div>

      <div className="card p-8 rounded-2xl bg-[#0d1220] border border-white/[0.08] text-center max-w-2xl mx-auto space-y-4">
        <input type="file" accept=".csv" id="datastudio-csv-upload" className="hidden" onChange={handleFileUpload} />
        <label htmlFor="datastudio-csv-upload" className="cursor-pointer block space-y-3">
          <div className="w-14 h-14 rounded-2xl bg-indigo-500/10 text-indigo-400 border border-indigo-500/20 flex items-center justify-center mx-auto">
            <UploadCloud size={28} />
          </div>
          <h3 className="text-sm font-bold text-white">{uploading ? 'Uploading and validating CSV...' : 'Upload a CSV dataset'}</h3>
          <p className="text-[11px] text-text-muted">CSV only · max 50 MB · duplicate column names are rejected</p>
        </label>
      </div>

      {error && (
        <div className="card p-4 rounded-2xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300 flex items-center gap-2">
          <AlertTriangle size={14} /> {error}
        </div>
      )}

      <div className="card p-5 rounded-2xl bg-[#0d1220] border border-white/[0.07] space-y-4">
        <div className="flex items-center gap-2 border-b border-white/[0.07] pb-3">
          <FileSpreadsheet size={16} className="text-indigo-400" />
          <span className="text-xs font-bold text-white uppercase tracking-wider">Project Datasets ({datasets.length})</span>
        </div>
        {!loadingList && datasets.length === 0 ? (
          <div className="text-xs text-text-muted py-4 text-center">No datasets registered in this project yet.</div>
        ) : (
          <div className="overflow-x-auto rounded-xl border border-white/[0.06]">
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="bg-[#121728] border-b border-white/[0.08] text-[11px] font-mono text-text-muted">
                  <th className="py-2.5 px-3">Name</th>
                  <th className="py-2.5 px-3">Target</th>
                  <th className="py-2.5 px-3">Task</th>
                  <th className="py-2.5 px-3">Rows</th>
                  <th className="py-2.5 px-3">Columns</th>
                  <th className="py-2.5 px-3">SHA-256</th>
                  <th className="py-2.5 px-3">Registered</th>
                  <th className="py-2.5 px-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/[0.04]">
                {datasets.map((d) => (
                  <tr key={d.id} className={`hover:bg-white/[0.02] ${activeId === d.id ? 'bg-indigo-500/[0.04]' : ''}`}>
                    <td className="py-2.5 px-3 font-semibold text-white font-mono">{d.name}</td>
                    <td className="py-2.5 px-3 text-text-secondary font-mono">{d.target_column ?? '—'}</td>
                    <td className="py-2.5 px-3 text-text-muted">{d.task_type ?? '—'}</td>
                    <td className="py-2.5 px-3 font-mono text-white">{d.rows?.toLocaleString() ?? '—'}</td>
                    <td className="py-2.5 px-3 font-mono text-text-secondary">{d.cols ?? '—'}</td>
                    <td className="py-2.5 px-3 font-mono text-text-muted">
                      {d.sha256 && d.sha256.length === 64 ? `${d.sha256.slice(0, 12)}…` : 'not recorded'}
                    </td>
                    <td className="py-2.5 px-3 text-text-muted text-[11px]">{d.created_at ? new Date(d.created_at).toLocaleString() : '—'}</td>
                    <td className="py-2.5 px-3 text-right">
                      <button
                        onClick={() => inspect(d.id)}
                        className={`btn text-[11px] px-2.5 py-1 ${activeId === d.id ? 'btn-primary' : 'btn-secondary text-text-secondary'}`}
                      >
                        <Eye size={11} className="mr-1 inline" />
                        {activeId === d.id ? 'Inspecting' : 'Inspect'}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {activeId && (
        <div className="card p-5 rounded-2xl bg-[#0d1220] border border-white/[0.07] space-y-4">
          <div className="flex items-center justify-between border-b border-white/[0.07] pb-3">
            <div className="flex items-center gap-2">
              <Database size={16} className="text-emerald-400" />
              <span className="text-xs font-bold text-white uppercase tracking-wider">Profile: {active?.name ?? activeId}</span>
            </div>
            {profile && (
              <div className="text-xs font-mono text-text-muted">
                Rows <strong className="text-white">{profile.row_count?.toLocaleString()}</strong> · Columns{' '}
                <strong className="text-white">{profile.column_count}</strong>
              </div>
            )}
          </div>
          {loadingProfile && <div className="text-center py-6 text-xs text-text-muted">Loading profile...</div>}
          {profile && (
            <div className="overflow-x-auto rounded-xl border border-white/[0.06]">
              <table className="w-full text-left text-xs border-collapse">
                <thead>
                  <tr className="bg-[#121728] border-b border-white/[0.08] text-[11px] font-mono text-text-muted">
                    <th className="py-2.5 px-3">Column</th>
                    <th className="py-2.5 px-3">Type</th>
                    <th className="py-2.5 px-3 text-right">Nulls</th>
                    <th className="py-2.5 px-3 text-right">Distinct</th>
                    <th className="py-2.5 px-3">Mean [min – max]</th>
                    <th className="py-2.5 px-3 text-right">Std</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/[0.04]">
                  {Object.entries(columns).map(([name, col]: [string, any]) => {
                    const s = col.stats || {};
                    const num = typeof s.mean === 'number';
                    return (
                      <tr key={name} className="hover:bg-white/[0.02]">
                        <td className="py-2.5 px-3 font-semibold text-white font-mono">{name}</td>
                        <td className="py-2.5 px-3">
                          <span className="badge badge-blue font-mono text-[10px]">{col.dtype}</span>
                        </td>
                        <td className="py-2.5 px-3 text-right font-mono text-text-secondary">{col.null_count}</td>
                        <td className="py-2.5 px-3 text-right font-mono text-text-secondary">{col.distinct_count}</td>
                        <td className="py-2.5 px-3 font-mono text-text-muted">
                          {num ? `${s.mean.toFixed(4)} [${Number(s.min).toFixed(2)} – ${Number(s.max).toFixed(2)}]` : 'categorical'}
                        </td>
                        <td className="py-2.5 px-3 text-right font-mono text-text-secondary">
                          {typeof s.std === 'number' ? s.std.toFixed(4) : '—'}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
