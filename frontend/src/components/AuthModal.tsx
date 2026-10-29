import React, { useEffect, useRef, useState } from 'react';
import { X, Lock, Mail, User, ArrowRight, Loader2, Eye, EyeOff, Activity, GitBranch, ShieldCheck } from 'lucide-react';
import { api } from '../api/client';
import { AuthSession } from '../types';
import { AppBackground } from './shared/AppBackground';
import { GoogleSignInButton } from './shared/GoogleSignInButton';

interface AuthModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSuccess: (session: AuthSession) => void;
}

// What the platform actually does (same claims as the landing page)
const FEATURES = [
  { icon: Activity, title: 'Drift monitoring', text: 'KS, W₁, JS and PSI per feature against the champion’s own training data.' },
  { icon: GitBranch, title: 'Deterministic decisions', text: 'A fixed policy chooses SKIP, REUSE or RETRAIN; an LLM only explains.' },
  { icon: ShieldCheck, title: 'Governed promotion', text: 'A person approves; a candidate replaces the champion only after the gate.' },
];

/** Readable message for an auth failure; the API reports `API Error [status]: {"detail": ...}`. */
const authErrorMessage = (raw: string, isSignUp: boolean) => {
  if (/timed out|timeout|aborted/i.test(raw || '')) return 'The AMDA server took too long to respond. Try again in a moment.';
  const m = /\[(\d{3})\]:\s*([\s\S]*)$/.exec(raw || '');
  if (!m) return /fetch|network/i.test(raw) ? 'Can’t reach the AMDA server. Check that the backend is running.' : raw || 'Authentication failed.';
  const status = Number(m[1]);
  let detail = m[2];
  try { const d = JSON.parse(m[2]).detail; detail = typeof d === 'string' ? d : Array.isArray(d) ? d.map((x: any) => x.msg).join('; ') : m[2]; } catch { /* not JSON */ }
  if (status === 401 && !isSignUp) return 'Incorrect email or password.';
  if (status >= 500) return 'The server could not complete the request. Try again in a moment.';
  return detail;
};

/** Sign-in / create-account screen. Behaviour is unchanged: same API calls, fields, validation and session storage. */
export const AuthModal: React.FC<AuthModalProps> = ({ isOpen, onClose, onSuccess }) => {
  const [isSignUp, setIsSignUp] = useState(false);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const firstFieldRef = useRef<HTMLInputElement>(null);

  // Escape closes; focus moves into the form when it opens or the mode changes, and returns afterwards
  useEffect(() => {
    if (!isOpen) return;
    const previous = document.activeElement as HTMLElement | null;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => { window.removeEventListener('keydown', onKey); previous?.focus?.(); };
  }, [isOpen, onClose]);
  useEffect(() => {
    if (isOpen) requestAnimationFrame(() => firstFieldRef.current?.focus());
  }, [isOpen, isSignUp]);

  if (!isOpen) return null;

  const switchMode = (signUp: boolean) => { setIsSignUp(signUp); setError(null); };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!email || !password) {
      setError('Please provide both email and password.');
      return;
    }

    setLoading(true);
    setError(null);

    try {
      let session: AuthSession;
      if (isSignUp) {
        session = await api.signUp({
          email,
          password,
          display_name: displayName || undefined,
        });
      } else {
        session = await api.login({ email, password });
      }

      localStorage.setItem('amda_auth_session', JSON.stringify(session));
      onSuccess(session);
      onClose();
    } catch (err: any) {
      setError(authErrorMessage(err?.message || '', isSignUp));
    } finally {
      setLoading(false);
    }
  };

  // Google sign-in: the backend verifies Google's ID token and returns the same session shape as a password login
  const handleGoogleCredential = async (credential: string) => {
    setLoading(true);
    setError(null);
    try {
      const session: AuthSession = await api.googleSignIn(credential);
      localStorage.setItem('amda_auth_session', JSON.stringify(session));
      onSuccess(session);
      onClose();
    } catch (err: any) {
      // `true`: show the server's message (Google errors are not "incorrect password")
      setError(authErrorMessage(err?.message || '', true));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="amda-auth" role="dialog" aria-modal="true" aria-labelledby="amda-auth-title">
      <AppBackground className="amda-auth-particles" opacity={0.9} density={2} />
      <div className="amda-auth-scrim" onClick={onClose} aria-hidden="true" />

      <div className="amda-auth-card">
        <aside className="amda-auth-brand">
          <div className="amda-auth-logo">
            <span className="amda-brand-mark" aria-hidden="true">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
                <polygon points="12 2 2 22 22 22" />
                <line x1="12" y1="2" x2="12" y2="22" strokeWidth="1.6" opacity="0.7" />
                <line x1="7" y1="12" x2="17" y2="12" strokeWidth="1.8" opacity="0.8" />
              </svg>
            </span>
            <span>AMDA</span>
          </div>
          <h2 className="amda-auth-brand-title">Models change.<br /><span>AMDA adapts.</span></h2>
          <p className="amda-auth-brand-text">
            Monitor drift, evaluate model changes and make evidence-based lifecycle decisions in one workspace.
          </p>
          <ul className="amda-auth-features">
            {FEATURES.map(({ icon: Icon, title, text }) => (
              <li key={title}>
                <span className="amda-auth-feature-icon" aria-hidden="true"><Icon size={15} /></span>
                <span><strong>{title}</strong>{text}</span>
              </li>
            ))}
          </ul>
        </aside>

        <section className="amda-auth-form-panel">
          <div className="amda-auth-logo amda-auth-logo--compact" aria-hidden="true">
            <span className="amda-brand-mark">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
                <polygon points="12 2 2 22 22 22" />
                <line x1="12" y1="2" x2="12" y2="22" strokeWidth="1.6" opacity="0.7" />
                <line x1="7" y1="12" x2="17" y2="12" strokeWidth="1.8" opacity="0.8" />
              </svg>
            </span>
            <span>AMDA</span>
          </div>
          <div className="amda-auth-top">
            <div className="amda-auth-tabs" role="group" aria-label="Account">
              <button type="button" aria-pressed={!isSignUp} className={!isSignUp ? 'is-active' : ''} onClick={() => switchMode(false)}>Sign in</button>
              <button type="button" aria-pressed={isSignUp} className={isSignUp ? 'is-active' : ''} onClick={() => switchMode(true)}>Create account</button>
            </div>
            <button type="button" className="amda-icon-button" onClick={onClose} aria-label="Close">
              <X size={16} />
            </button>
          </div>

          <div className="amda-auth-heading">
            <h1 id="amda-auth-title">{isSignUp ? 'Create your workspace' : 'Welcome back'}</h1>
            <p>{isSignUp ? 'Your account gets its own project to start from.' : 'Sign in to continue to your projects.'}</p>
          </div>

          {error && (
            <div className="amda-auth-error" role="alert">{error}</div>
          )}

          <GoogleSignInButton
            mode={isSignUp ? 'signup' : 'signin'}
            disabled={loading}
            onCredential={handleGoogleCredential}
            onError={setError}
          />

          <form onSubmit={handleSubmit} className="amda-auth-form">
            {isSignUp && (
              <div className="amda-auth-field">
                <label htmlFor="amda-auth-name">Display name <span className="amda-muted">(optional)</span></label>
                <div className="amda-auth-input">
                  <User size={15} aria-hidden="true" />
                  <input
                    ref={firstFieldRef}
                    id="amda-auth-name"
                    type="text"
                    autoComplete="name"
                    placeholder="How your name appears"
                    value={displayName}
                    onChange={(e) => setDisplayName(e.target.value)}
                  />
                </div>
              </div>
            )}

            <div className="amda-auth-field">
              <label htmlFor="amda-auth-email">Email</label>
              <div className="amda-auth-input">
                <Mail size={15} aria-hidden="true" />
                <input
                  ref={isSignUp ? undefined : firstFieldRef}
                  id="amda-auth-email"
                  type="email"
                  required
                  autoComplete="email"
                  placeholder="you@company.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                />
              </div>
            </div>

            <div className="amda-auth-field">
              <label htmlFor="amda-auth-password">Password</label>
              <div className="amda-auth-input">
                <Lock size={15} aria-hidden="true" />
                <input
                  id="amda-auth-password"
                  type={showPassword ? 'text' : 'password'}
                  required
                  autoComplete={isSignUp ? 'new-password' : 'current-password'}
                  placeholder={isSignUp ? 'Choose a password' : 'Your password'}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />
                <button
                  type="button"
                  className="amda-auth-reveal"
                  onClick={() => setShowPassword((v) => !v)}
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  aria-pressed={showPassword}
                >
                  {showPassword ? <EyeOff size={15} /> : <Eye size={15} />}
                </button>
              </div>
            </div>

            <button type="submit" disabled={loading} className="amda-auth-submit">
              {loading ? (
                <><Loader2 size={15} className="amda-spin" aria-hidden="true" /> {isSignUp ? 'Creating account…' : 'Signing in…'}</>
              ) : (
                <>{isSignUp ? 'Create account' : 'Sign in'} <ArrowRight size={15} aria-hidden="true" /></>
              )}
            </button>
          </form>

          <p className="amda-auth-switch">
            {isSignUp ? 'Already have an account?' : 'New to AMDA?'}{' '}
            <button type="button" onClick={() => switchMode(!isSignUp)}>
              {isSignUp ? 'Sign in' : 'Create an account'}
            </button>
          </p>
        </section>
      </div>
    </div>
  );
};
