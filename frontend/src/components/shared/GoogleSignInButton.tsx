/**
 * "Continue with Google" via Google Identity Services. The client ID comes from the backend (/auth/providers), so it
 * is configured in one place; when it is not set the button renders nothing. Google's own button is used, as its
 * branding rules require. The credential (a Google ID token) is handed to `onCredential` and verified by the backend.
 */
import React, { useEffect, useRef, useState } from 'react';
import { api } from '../../api/client';

type GoogleId = {
  initialize: (config: Record<string, unknown>) => void;
  renderButton: (parent: HTMLElement, options: Record<string, unknown>) => void;
};
declare global {
  interface Window { google?: { accounts: { id: GoogleId } } }
}

let providersPromise: Promise<string | null> | null = null;
const googleClientId = () => {
  providersPromise ??= api.getAuthProviders().then((p) => p.google_client_id || null).catch(() => null);
  return providersPromise;
};

let scriptPromise: Promise<void> | null = null;
const loadGoogleScript = () => {
  scriptPromise ??= new Promise<void>((resolve, reject) => {
    if (window.google?.accounts?.id) return resolve();
    const script = document.createElement('script');
    script.src = 'https://accounts.google.com/gsi/client';
    script.async = true;
    script.onload = () => resolve();
    script.onerror = () => { scriptPromise = null; reject(new Error('Google sign-in could not be loaded.')); };
    document.head.appendChild(script);
  });
  return scriptPromise;
};

export const GoogleSignInButton: React.FC<{ mode: 'signin' | 'signup'; disabled?: boolean; onCredential: (credential: string) => void; onError?: (message: string) => void }> = ({
  mode,
  disabled,
  onCredential,
  onError,
}) => {
  const slotRef = useRef<HTMLDivElement>(null);
  const callbackRef = useRef(onCredential);
  const errorRef = useRef(onError);
  const [clientId, setClientId] = useState<string | null>(null);

  // Latest callbacks without re-initialising Google on every render
  useEffect(() => { callbackRef.current = onCredential; errorRef.current = onError; }, [onCredential, onError]);
  useEffect(() => { let alive = true; googleClientId().then((id) => alive && setClientId(id)); return () => { alive = false; }; }, []);

  useEffect(() => {
    if (!clientId || !slotRef.current) return;
    let alive = true;
    loadGoogleScript()
      .then(() => {
        const google = window.google?.accounts?.id;
        if (!alive || !google || !slotRef.current) return;
        google.initialize({
          client_id: clientId,
          callback: (response: { credential?: string }) => response.credential && callbackRef.current(response.credential),
          ux_mode: 'popup',
          auto_select: false,
          cancel_on_tap_outside: true,
        });
        slotRef.current.innerHTML = '';
        google.renderButton(slotRef.current, {
          type: 'standard',
          theme: 'filled_black',
          size: 'large',
          shape: 'pill',
          text: mode === 'signup' ? 'signup_with' : 'continue_with',
          logo_alignment: 'left',
          width: Math.min(400, Math.max(200, Math.floor(slotRef.current.getBoundingClientRect().width))),
        });
      })
      .catch((err: Error) => errorRef.current?.(err.message));
    return () => { alive = false; };
  }, [clientId, mode]);

  if (!clientId) return null;
  return (
    <div className="amda-auth-google">
      <div ref={slotRef} className={`amda-auth-google-slot${disabled ? ' is-disabled' : ''}`} />
      <div className="amda-auth-divider" role="separator"><span>or</span></div>
    </div>
  );
};
