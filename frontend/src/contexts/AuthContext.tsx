import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import { authApi, getErrorMessage, getToken, setToken } from "../lib/api";
import type { User } from "../types";

interface AuthContextValue {
  user: User | null;
  loading: boolean;
  isAuthenticated: boolean;
  error: string | null;
  login: (email: string, password: string) => Promise<User>;
  signup: (name: string, email: string, password: string) => Promise<User>;
  logout: () => void;
  updateUser: (
    updates: Partial<Pick<User, "name" | "email" | "picture">>,
  ) => Promise<void>;
  loginWithToken: (token: string) => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetchUser = useCallback(async () => {
    if (!getToken()) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      const { data } = await authApi.me();
      setUser(data.user);
    } catch {
      setToken(null);
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void fetchUser();
  }, [fetchUser]);

  const login = async (email: string, password: string): Promise<User> => {
    setError(null);
    try {
      const { data } = await authApi.login(email, password);
      setToken(data.token);
      setUser(data.user);
      return data.user;
    } catch (err) {
      const message = getErrorMessage(err);
      setError(message);
      throw err;
    }
  };

  const signup = async (
    name: string,
    email: string,
    password: string,
  ): Promise<User> => {
    setError(null);
    try {
      const { data } = await authApi.signup(name, email, password);
      setToken(data.token);
      setUser(data.user);
      return data.user;
    } catch (err) {
      const message = getErrorMessage(err);
      setError(message);
      throw err;
    }
  };

  const logout = () => {
    setToken(null);
    setUser(null);
    setError(null);
  };

  const updateUser = async (
    updates: Partial<Pick<User, "name" | "email" | "picture">>,
  ): Promise<void> => {
    const { data } = await authApi.update(updates);
    setUser(data.user);
  };

  const loginWithToken = async (token: string): Promise<void> => {
    setToken(token);
    const { data } = await authApi.me();
    setUser(data.user);
  };

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      loading,
      isAuthenticated: Boolean(user),
      error,
      login,
      signup,
      logout,
      updateUser,
      loginWithToken,
    }),
    [user, loading, error],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return context;
}
