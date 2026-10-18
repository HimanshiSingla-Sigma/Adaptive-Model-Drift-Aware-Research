import React, { useEffect, useState } from 'react';
import { Layers, FileSpreadsheet, CheckCircle2, AlertCircle, RefreshCw } from 'lucide-react';
import { api } from '../api/client';

export const DataStudioTab: React.FC = () => {
  const [profile, setProfile] = useState<any>(null);
  const [loading, setLoading] = useState(false);

  const loadProfile = async () => {
    setLoading(true);
    try {
      const data = await api.getDatasetProfile('elec2');
      setProfile(data);
    } catch (err) {
      console.error('Failed to load dataset profile:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadProfile();
  }, []);

  return (
    <div>
      <div className="card">
        <div className="card-header">
          <span className="card-title">
            <Layers size={18} color="#3b82f6" /> Registered Dataset: ELEC2 (Australian New South Wales Electricity Market)
          </span>
          <button className="btn-secondary" onClick={loadProfile} disabled={loading} style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: '0.82rem' }}>
            <RefreshCw size={14} className={loading ? 'animate-spin' : ''} /> Refresh Profile
          </button>
        </div>

        <div className="grid-4" style={{ marginBottom: 16 }}>
          <div style={{ background: 'rgba(255, 255, 255, 0.02)', padding: 12, borderRadius: 8 }}>
            <div className="stat-label">Total Rows</div>
            <div className="stat-value" style={{ fontSize: '1.3rem' }}>{profile ? profile.row_count.toLocaleString() : '45,312'}</div>
          </div>
          <div style={{ background: 'rgba(255, 255, 255, 0.02)', padding: 12, borderRadius: 8 }}>
            <div className="stat-label">Columns</div>
            <div className="stat-value" style={{ fontSize: '1.3rem' }}>{profile ? profile.column_count : '9'}</div>
          </div>
          <div style={{ background: 'rgba(255, 255, 255, 0.02)', padding: 12, borderRadius: 8 }}>
            <div className="stat-label">Target Column</div>
            <div className="stat-value" style={{ fontSize: '1.3rem', color: '#60a5fa' }}>class (UP / DOWN)</div>
          </div>
          <div style={{ background: 'rgba(255, 255, 255, 0.02)', padding: 12, borderRadius: 8 }}>
            <div className="stat-label">Data Partitioning</div>
            <div className="stat-value" style={{ fontSize: '1.1rem', color: '#34d399' }}>60% Tr / 20% Val / 20% Te</div>
          </div>
        </div>

        <div style={{ marginTop: 12 }}>
          <h3 style={{ fontSize: '0.95rem', fontWeight: 600, marginBottom: 10, color: 'var(--text-secondary)' }}>
            Statistical Feature Distribution (Quantiles & Cardinality)
          </h3>
          {profile && profile.features ? (
            <table className="data-table">
              <thead>
                <tr>
                  <th>Feature Name</th>
                  <th>Type</th>
                  <th>Missing Count</th>
                  <th>Unique Values</th>
                  <th>Mean / Range</th>
                  <th>Std Deviation</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(profile.features).map(([name, stats]: [string, any]) => (
                  <tr key={name}>
                    <td><strong>{name}</strong></td>
                    <td><span className="badge badge-blue">{stats.dtype || 'float64'}</span></td>
                    <td>{stats.missing_count || 0}</td>
                    <td>{stats.unique_count || 'N/A'}</td>
                    <td>
                      {stats.mean !== undefined ? `${stats.mean.toFixed(4)} [${stats.min?.toFixed(2)} - ${stats.max?.toFixed(2)}]` : 'Categorical'}
                    </td>
                    <td>{stats.std !== undefined ? stats.std.toFixed(4) : 'N/A'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <div style={{ padding: 20, textAlign: 'center', color: 'var(--text-secondary)' }}>Loading feature profile...</div>
          )}
        </div>
      </div>
    </div>
  );
};
