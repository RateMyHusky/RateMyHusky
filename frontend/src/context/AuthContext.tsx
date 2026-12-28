import { createContext, useContext, useState, useEffect, useCallback, useRef } from 'react';
import type { ReactNode } from 'react';
import { maintenanceGuard, SESSION_REJECTED_EVENT } from '../api/api';
import { clearTranscript } from '../utils/askWidget';
import { clearRecent } from '../utils/recentProfessors';
import { revokeSession } from '../utils/signOut';
import './BookmarksContext.css';

const API_BASE = import.meta.env.VITE_API_URL || '';
const TOKEN_KEY = 'auth_token';
const ME_RETRY_MS = 5000;

interface User {
  email: string;
  name: string;
  picture: string;
}

interface AuthContextType {
  user: User | null;
  loading: boolean;
  login: () => void;
  /** Local-dev sign-in that skips Google (backend needs DEV_LOGIN=1; see auth_dev_login).
   *  `as` picks a separate dev account. Resolves to an error message, or null once signed in. */
  devLogin: (as?: string) => Promise<string | null>;
  /** Signs this browser out before it returns; the promise waits for the server. */
  logout: () => Promise<void>;
  /** Asks the server whether the stored session is still good, after a call was refused.
   *  Resolves to whether this browser is still signed in. */
  recheckSession: () => Promise<boolean>;
}

const AuthContext = createContext<AuthContextType>({
  user: null,
  loading: true,
  login: () => {},
  devLogin: async () => null,
  logout: async () => {},
  recheckSession: async () => false,
});

function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

function storeToken(token: string) {
  localStorage.setItem(TOKEN_KEY, token);
}

function clearToken() {
  localStorage.removeItem(TOKEN_KEY);
}

// The redirect sign-in returns its token in the URL fragment. Only accept one this
// tab asked for: otherwise a link carrying someone else's token would silently sign
// the visitor into that account (and their bookmarks and Ask questions would land in it).
const PENDING_KEY = 'auth_redirect_started';
const PENDING_MAX_AGE_MS = 15 * 60 * 1000;

function startRedirectSignIn(returnTo: string) {
  try {
    sessionStorage.setItem(PENDING_KEY, String(Date.now()));
  } catch {
    // storage blocked: the returning token will be ignored and the user stays signed out
  }
  window.location.href = `${API_BASE}/api/auth/google?returnTo=${encodeURIComponent(returnTo)}`;
}

function takeRedirectSignIn(): boolean {
  try {
    const started = Number(sessionStorage.getItem(PENDING_KEY));
    sessionStorage.removeItem(PENDING_KEY);
    return Number.isFinite(started) && started > 0 && Date.now() - started < PENDING_MAX_AGE_MS;
  } catch {
    return false;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const popupRef = useRef<Window | null>(null);
  const userRef = useRef<User | null>(null);
  // A sign-out the server hasn't answered yet. It revokes every token issued before it lands,
  // so a sign-in waits for it rather than have its new token revoked.
  const signingOut = useRef<Promise<void> | null>(null);
  const [signOutFailed, setSignOutFailed] = useState(false);

  // The Ask transcript holds the signed-in account's questions, and the recently viewed list its
  // browsing: forget both whenever that account goes away (signed out here or in another tab, or
  // replaced by another account).
  const applyUser = useCallback((next: User | null) => {
    const prev = userRef.current;
    if (prev && prev.email !== next?.email) {
      clearTranscript();
      clearRecent();
    }
    userRef.current = next;
    setUser(next);
  }, []);

  const fetchUser = useCallback(function check(retry = true): Promise<void> {
    const token = getStoredToken();
    if (!token) {
      applyUser(null);
      return Promise.resolve();
    }
    // A 429 (campus NAT shares one IP's limit), a 5xx or a dropped request says
    // nothing about the token: keep it and the current user, and try once more.
    const transient = () => {
      if (retry) setTimeout(() => check(false), ME_RETRY_MS);
    };
    return fetch(`${API_BASE}/api/auth/me`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then(res => {
        // Maintenance redirect: tab is navigating away, keep the token.
        if (maintenanceGuard(res)) return undefined;
        if (res.status === 401) return null;
        if (!res.ok) {
          transient();
          return undefined;
        }
        return res.json();
      })
      .then(data => {
        // Another tab changed the token while this was in flight; the check that
        // change started will answer for the new one.
        if (data === undefined || getStoredToken() !== token) return;
        if (data) {
          applyUser(data);
        } else {
          // Clearing fires a storage event that signs out every tab: only for a rejected token.
          clearToken();
          // The transcript and recent list may be from this token's account even if this tab never
          // showed it signed in (an expired token on reload).
          clearTranscript();
          clearRecent();
          applyUser(null);
        }
      })
      .catch(transient);
  }, [applyUser]);

  const recheckSession = useCallback(async () => {
    await fetchUser();
    return getStoredToken() !== null;
  }, [fetchUser]);

  // Another call was refused: ask /api/auth/me whether the session is over, so this
  // tab stops looking signed in while its actions fail.
  useEffect(() => {
    const handler = () => { fetchUser(); };
    window.addEventListener(SESSION_REJECTED_EVENT, handler);
    return () => window.removeEventListener(SESSION_REJECTED_EVENT, handler);
  }, [fetchUser]);

  // Check for token in URL fragment (mobile redirect flow)
  useEffect(() => {
    const hash = window.location.hash;
    if (hash.includes('auth_token=')) {
      const token = hash.split('auth_token=')[1]?.split('&')[0];
      if (token && takeRedirectSignIn()) storeToken(token);
      // Strip the token from the URL either way so it isn't left in history.
      window.history.replaceState(null, '', window.location.pathname + window.location.search);
    }
    // Handle auth errors from backend redirect
    const params = new URLSearchParams(window.location.search);
    const authError = params.get('auth_error');
    if (authError) {
      params.delete('auth_error');
      const cleaned = params.toString();
      window.history.replaceState(null, '', window.location.pathname + (cleaned ? `?${cleaned}` : ''));
    }
  }, []);

  useEffect(() => {
    fetchUser().finally(() => setLoading(false));
  }, [fetchUser]);

  // Listen for popup completion
  useEffect(() => {
    const handler = (e: MessageEvent) => {
      const expectedOrigin = API_BASE ? new URL(API_BASE).origin : window.location.origin;
      if (e.origin !== expectedOrigin) return;
      if (e.data?.type === 'auth_complete' && e.data?.token) {
        storeToken(e.data.token);
        fetchUser();
        popupRef.current = null;
      }
      // Backwards compat
      if (e.data === 'auth_complete') {
        fetchUser();
        popupRef.current = null;
      }
    };
    window.addEventListener('message', handler);
    return () => window.removeEventListener('message', handler);
  }, [fetchUser]);

  // The token is shared by every tab, so a sign-in or sign-out in one tab updates
  // the others instead of leaving them showing the old account.
  useEffect(() => {
    const handler = (e: StorageEvent) => {
      if (e.key === TOKEN_KEY || e.key === null) fetchUser();
    };
    window.addEventListener('storage', handler);
    return () => window.removeEventListener('storage', handler);
  }, [fetchUser]);

  const login = useCallback(() => {
    const isMobile = /Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent);
    const returnTo = window.location.pathname + window.location.search;
    const signOut = signingOut.current;
    const redirect = () => {
      if (signOut) signOut.then(() => startRedirectSignIn(returnTo));
      else startRedirectSignIn(returnTo);
    };
    setSignOutFailed(false);

    if (isMobile) {
      redirect();
      return;
    }

    // Desktop: popup flow
    const w = 500;
    const h = 600;
    const left = window.screenX + (window.outerWidth - w) / 2;
    const top = window.screenY + (window.outerHeight - h) / 2;

    // Opened during the click either way, or the browser blocks it; it goes on to Google once
    // a sign-out still under way has finished.
    const signInUrl = new URL(`${API_BASE}/api/auth/google?popup=1`, window.location.href).href;
    const popup = window.open(
      signOut ? 'about:blank' : signInUrl,
      'signin',
      `width=${w},height=${h},left=${left},top=${top},popup=1`,
    );

    if (popup) {
      popupRef.current = popup;
      if (signOut) {
        try {
          popup.document.title = 'Signing in';
          popup.document.body.textContent = 'Finishing your sign-out first...';
        } catch { /* a reused popup can still be on Google's page: it just shows no note */ }
        signOut.then(() => { if (!popup.closed) popup.location.href = signInUrl; });
      }
      const interval = setInterval(() => {
        if (popup.closed) {
          clearInterval(interval);
          fetchUser();
          popupRef.current = null;
        }
      }, 500);
    } else {
      redirect();
    }
  }, [fetchUser]);

  const devLogin = useCallback(async (as?: string): Promise<string | null> => {
    setSignOutFailed(false);
    await signingOut.current;
    let res: Response;
    try {
      res = await fetch(`${API_BASE}/api/auth/dev-login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(as === undefined ? {} : { as }),
      });
    } catch {
      return "Couldn't reach the backend.";
    }
    if (res.status === 404) return 'Dev sign-in is off. Set DEV_LOGIN=1 in backend/.env and restart the backend.';
    // The backend's origin check only allows localhost:5173 and FRONTEND_URL.
    if (res.status === 403) return `The backend refuses ${window.location.origin}. Run the frontend on localhost:5173 or set FRONTEND_URL to this origin.`;
    const data = await res.json().catch(() => null);
    // The backend answers every error as JSON; an empty 5xx is Vite's proxy failing to connect.
    if (!data && res.status >= 500) return "Couldn't reach the backend. Is it running on port 5001?";
    if (!res.ok || typeof data?.token !== 'string') return data?.error || `Dev sign-in failed (${res.status}).`;
    storeToken(data.token);
    await fetchUser();
    return null;
  }, [fetchUser]);

  const logout = useCallback(async () => {
    const token = getStoredToken();
    // This browser signs out first, so a slow or failed request never leaves the token
    // behind. The Ask transcript holds this account's questions: don't leave it for the
    // next person.
    clearToken();
    clearTranscript();
    applyUser(null);
    setSignOutFailed(false);
    if (!token) return;
    const request = revokeSession(`${API_BASE}/api/auth/logout`, token, {
      // A retry would also end a session another tab has started since.
      superseded: () => getStoredToken() !== null,
      onResponse: maintenanceGuard,
    }).then(revoked => {
      if (signingOut.current === request) signingOut.current = null;
      if (!revoked) setSignOutFailed(true);
    });
    signingOut.current = request;
    await request;
  }, [applyUser]);

  return (
    <AuthContext.Provider value={{ user, loading, login, devLogin, logout, recheckSession }}>
      {children}
      {signOutFailed && (
        <div className="saved-toast" role="status">
          You're signed out here, but your other devices may still be signed in. To sign them out,
          sign in and sign out again.
          <button type="button" onClick={() => setSignOutFailed(false)}>Dismiss</button>
        </div>
      )}
    </AuthContext.Provider>
  );
}

export const useAuth = () => useContext(AuthContext);
