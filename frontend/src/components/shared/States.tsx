/**
 * Shared dashboard states. They never show fabricated data: loading is a neutral skeleton, empty and
 * unavailable states say so, errors show the server's message, and dialogs confirm destructive actions.
 */
import React, { useEffect, useRef } from 'react';
import { AlertTriangle, Inbox, Loader2, Lock, RefreshCw } from 'lucide-react';

export const LoadingState: React.FC<{ label?: string; rows?: number }> = ({ label = 'Loading…', rows = 3 }) => (
  <div className="amda-state" role="status" aria-live="polite">
    <span className="amda-state-row"><Loader2 size={14} className="amda-spin" aria-hidden="true" /> {label}</span>
    <div className="amda-skeleton-stack" aria-hidden="true">
      {Array.from({ length: rows }, (_, i) => <span key={i} className="amda-skeleton" style={{ width: `${92 - i * 14}%` }} />)}
    </div>
  </div>
);

export const EmptyState: React.FC<{ title: string; description?: React.ReactNode; action?: React.ReactNode }> = ({ title, description, action }) => (
  <div className="amda-state amda-state--empty">
    <Inbox size={20} className="amda-state-icon" aria-hidden="true" />
    <div className="amda-state-title">{title}</div>
    {description && <div className="amda-state-desc">{description}</div>}
    {action && <div className="amda-state-action">{action}</div>}
  </div>
);

export const ErrorState: React.FC<{ message: string; onRetry?: () => void }> = ({ message, onRetry }) => {
  const forbidden = /\b403\b|forbidden|not authori[sz]ed|access denied/i.test(message);
  if (forbidden) return <PermissionState message={message} />;
  return (
    <div className="amda-state amda-state--error" role="alert">
      <AlertTriangle size={18} className="amda-state-icon" aria-hidden="true" />
      <div className="amda-state-title">Could not load this data</div>
      <div className="amda-state-desc">{message}</div>
      {onRetry && (
        <button type="button" className="amda-button" onClick={onRetry}>
          <RefreshCw size={13} aria-hidden="true" /> Retry
        </button>
      )}
    </div>
  );
};

export const PermissionState: React.FC<{ message?: string }> = ({ message }) => (
  <div className="amda-state amda-state--error" role="alert">
    <Lock size={18} className="amda-state-icon" aria-hidden="true" />
    <div className="amda-state-title">You don’t have access to this project</div>
    {message && <div className="amda-state-desc">{message}</div>}
  </div>
);

/** Value that may be missing: renders an explicit "Not available" instead of a placeholder number */
export const Value: React.FC<{ value: unknown; digits?: number; suffix?: string }> = ({ value, digits, suffix = '' }) => {
  if (value === null || value === undefined || value === '' || (typeof value === 'number' && !Number.isFinite(value))) {
    return <span className="amda-na">Not available</span>;
  }
  if (typeof value === 'number' && digits !== undefined) return <>{value.toFixed(digits)}{suffix}</>;
  if (typeof value === 'object') return <span className="amda-mono">{JSON.stringify(value).slice(0, 120)}</span>;
  return <>{String(value)}{suffix}</>;
};

export type Tone = 'neutral' | 'info' | 'success' | 'warning' | 'danger';
export const StatusBadge: React.FC<{ tone?: Tone; children: React.ReactNode; title?: string }> = ({ tone = 'neutral', children, title }) => (
  <span className={`amda-badge amda-badge--${tone}`} title={title}>{children}</span>
);

/** Tone for an execution status string from the backend */
export const executionTone = (status?: string): Tone =>
  status === 'SUCCEEDED' ? 'success'
    : status === 'FAILED' || status === 'REJECTED' ? 'danger'
    : status === 'CANCELLED' ? 'neutral'
    : status ? 'info' : 'neutral';

/** Tone for an adaptation action (labels the action; it does not judge it) */
export const actionTone = (action?: string): Tone =>
  action === 'SKIP' ? 'neutral' : action === 'RETRAIN' ? 'warning' : action ? 'info' : 'neutral';

/** Accessible confirmation dialog (replaces window.confirm, which embedded browsers can auto-dismiss) */
export const ConfirmDialog: React.FC<{
  open: boolean;
  title: string;
  body?: React.ReactNode;
  confirmLabel?: string;
  danger?: boolean;
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}> = ({ open, title, body, confirmLabel = 'Confirm', danger, busy, onConfirm, onCancel }) => {
  const cancelRef = useRef<HTMLButtonElement>(null);
  // Latest onCancel in a ref, so re-renders (e.g. typing in a field in the body) don't re-run focus handling
  const onCancelRef = useRef(onCancel);
  useEffect(() => { onCancelRef.current = onCancel; }, [onCancel]);
  useEffect(() => {
    if (!open) return;
    const previous = document.activeElement as HTMLElement | null;
    cancelRef.current?.focus();
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onCancelRef.current(); };
    window.addEventListener('keydown', onKey);
    return () => { window.removeEventListener('keydown', onKey); previous?.focus?.(); };
  }, [open]);
  if (!open) return null;
  return (
    <div className="amda-dialog-backdrop" onClick={onCancel}>
      <div className="amda-dialog" role="dialog" aria-modal="true" aria-labelledby="amda-dialog-title" onClick={(e) => e.stopPropagation()}>
        <h2 id="amda-dialog-title" className="amda-dialog-title">{title}</h2>
        {body && <div className="amda-dialog-body">{body}</div>}
        <div className="amda-dialog-actions">
          <button ref={cancelRef} type="button" className="amda-button" onClick={onCancel} disabled={busy}>Cancel</button>
          <button type="button" className={`amda-button ${danger ? 'amda-button--danger' : 'amda-button--primary'}`} onClick={onConfirm} disabled={busy}>
            {busy ? 'Working…' : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
};

/** Card with an optional title row; the shared building block for dashboard panels */
export const Panel: React.FC<{ title?: React.ReactNode; actions?: React.ReactNode; className?: string; children: React.ReactNode }> = ({ title, actions, className, children }) => (
  <section className={`amda-panel ${className ?? ''}`}>
    {(title || actions) && (
      <div className="amda-panel-head">
        {title && <h2 className="amda-panel-title">{title}</h2>}
        {actions && <div className="amda-panel-actions">{actions}</div>}
      </div>
    )}
    {children}
  </section>
);
