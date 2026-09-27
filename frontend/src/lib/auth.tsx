import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, ApiError, getToken, setBusinessId, setToken } from "./api";
import type { Area, Business, Level, Me, User } from "./types";

const RANK: Record<Level, number> = { read: 1, write: 2, full: 3 };

interface AuthState {
  user: User | null;
  business: Business | null;
  me: Me | null;
  loading: boolean;
  /** Mirrors the server's role check, to hide what would be refused anyway. */
  can: (area: Area, level?: Level) => boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (data: { name: string; email: string; password: string; business_name: string }) => Promise<void>;
  /** Start a session from a token the server just issued (Google sign-in, password reset). */
  signInWithToken: (token: string) => Promise<void>;
  logout: () => void;
  refresh: () => Promise<void>;
  switchBusiness: (id: number) => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    if (!getToken()) {
      setMe(null);
      return;
    }
    try {
      setMe(await api<Me>("/auth/me"));
    } catch (e) {
      // Access to the remembered business was removed: fall back to the user's own.
      if (e instanceof ApiError && e.status === 403) {
        setBusinessId(null);
        setMe(await api<Me>("/auth/me"));
      } else throw e;
    }
  }, []);

  useEffect(() => {
    refresh()
      .catch(() => setToken(null))
      .finally(() => setLoading(false));
  }, [refresh]);

  const login = async (email: string, password: string) => {
    const res = await api<{ access_token: string }>("/auth/login", { body: { email, password } });
    setToken(res.access_token);
    setBusinessId(null);
    await refresh();
  };

  const register: AuthState["register"] = async (data) => {
    const res = await api<{ access_token: string }>("/auth/register", { body: data });
    setToken(res.access_token);
    setBusinessId(null);
    await refresh();
  };

  const signInWithToken = async (token: string) => {
    setToken(token);
    setBusinessId(null);
    await refresh();
  };

  const logout = () => {
    setToken(null);
    setBusinessId(null);
    setMe(null);
  };

  const switchBusiness = async (id: number) => {
    setBusinessId(id);
    await refresh();
  };

  const can = (area: Area, level: Level = "read") => {
    const have = me?.permissions[area];
    return !!have && RANK[have] >= RANK[level];
  };

  return (
    <AuthContext.Provider value={{ user: me?.user ?? null, business: me?.business ?? null, me, loading, can, login, register, signInWithToken, logout, refresh, switchBusiness }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
