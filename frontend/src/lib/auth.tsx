/* eslint-disable react-refresh/only-export-components */
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import { ApiError, authApi, type AuthResponse, type User } from "./api";

const SESSION_KEY = "ruletrace.session.v1";
const ADMIN_KEY = "ruletrace.admin-token.v1";

export interface Session {
  token: string;
  expiresAt: string;
  user: User;
}

interface AuthValue {
  session: Session | null;
  user: User | null;
  token: string | null;
  adminToken: string | null;
  adminMode: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (
    email: string,
    password: string,
    displayName: string,
    legal: { terms_of_service_version: string; privacy_policy_version: string },
  ) => Promise<void>;
  logout: () => Promise<void>;
  setAdminToken: (token: string) => void;
  clearAdminToken: () => void;
}

const AuthContext = createContext<AuthValue | null>(null);

function readSession(): Session | null {
  try {
    const raw = window.localStorage.getItem(SESSION_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Session;
    if (!parsed.token || !parsed.user) return null;
    if (new Date(parsed.expiresAt).getTime() <= Date.now()) {
      window.localStorage.removeItem(SESSION_KEY);
      return null;
    }
    return parsed;
  } catch {
    return null;
  }
}

function persistSession(session: Session | null) {
  try {
    if (session) window.localStorage.setItem(SESSION_KEY, JSON.stringify(session));
    else window.localStorage.removeItem(SESSION_KEY);
  } catch {
    // Storage can be unavailable in private modes; the in-memory session still works.
  }
}

function readAdminToken(): string | null {
  try {
    return window.sessionStorage.getItem(ADMIN_KEY);
  } catch {
    return null;
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(readSession);
  const [adminToken, setAdminTokenState] = useState<string | null>(readAdminToken);

  useEffect(() => {
    persistSession(session);
  }, [session]);

  const sessionToken = session?.token;
  useEffect(() => {
    const controller = new AbortController();
    if (!sessionToken) return () => controller.abort();
    authApi
      .me(sessionToken, controller.signal)
      .then((user) => {
        setSession((current) => (current ? { ...current, user } : current));
      })
      .catch((error: unknown) => {
        if (error instanceof ApiError && error.status === 401) {
          setSession(null);
        }
      });
    return () => controller.abort();
  }, [sessionToken]);

  useEffect(() => {
    const onUnauthorized = () => setSession(null);
    window.addEventListener("ruletrace:unauthorized", onUnauthorized);
    return () => window.removeEventListener("ruletrace:unauthorized", onUnauthorized);
  }, []);

  const acceptAuth = useCallback((response: AuthResponse) => {
    setSession({
      token: response.access_token,
      expiresAt: response.expires_at,
      user: response.user,
    });
  }, []);

  const login = useCallback(
    async (email: string, password: string) => {
      acceptAuth(await authApi.login({ email, password }));
    },
    [acceptAuth],
  );

  const register = useCallback(
    async (
      email: string,
      password: string,
      displayName: string,
      legal: { terms_of_service_version: string; privacy_policy_version: string },
    ) => {
      acceptAuth(
        await authApi.register({
          email,
          password,
          display_name: displayName.trim() || undefined,
          terms_of_service_version: legal.terms_of_service_version,
          privacy_policy_version: legal.privacy_policy_version,
        }),
      );
    },
    [acceptAuth],
  );

  const logout = useCallback(async () => {
    const current = session;
    setSession(null);
    if (current) {
      try {
        await authApi.logout(current.token);
      } catch {
        // The local session is already cleared; server revocation is best-effort.
      }
    }
  }, [session]);

  const setAdminToken = useCallback((token: string) => {
    const trimmed = token.trim();
    setAdminTokenState(trimmed || null);
    try {
      if (trimmed) window.sessionStorage.setItem(ADMIN_KEY, trimmed);
      else window.sessionStorage.removeItem(ADMIN_KEY);
    } catch {
      // Ignore storage failures.
    }
  }, []);

  const clearAdminToken = useCallback(() => {
    setAdminTokenState(null);
    try {
      window.sessionStorage.removeItem(ADMIN_KEY);
    } catch {
      // Ignore storage failures.
    }
  }, []);

  const value = useMemo<AuthValue>(
    () => ({
      session,
      user: session?.user ?? null,
      token: session?.token ?? null,
      adminToken,
      adminMode: session?.user.role === "admin",
      login,
      register,
      logout,
      setAdminToken,
      clearAdminToken,
    }),
    [session, adminToken, login, register, logout, setAdminToken, clearAdminToken],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used inside AuthProvider");
  return value;
}
