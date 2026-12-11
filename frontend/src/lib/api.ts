import axios, { AxiosError } from "axios";

import type { User } from "../types";

const TOKEN_KEY = "tripmate_token";

export const api = axios.create({
  baseURL: import.meta.env.VITE_API_URL ?? "",
  headers: { "Content-Type": "application/json" },
});

export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setToken(token: string | null): void {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    /* ignore storage errors */
  }
}

type ErrorBody = {
  error?: string;
  message?: string;
  detail?: string | Array<{ msg?: string }>;
};

export function getErrorMessage(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const ax = error as AxiosError<ErrorBody>;
    const body = ax.response?.data;
    if (body) {
      if (typeof body.error === "string") return body.error;
      if (typeof body.message === "string") return body.message;
      if (typeof body.detail === "string") return body.detail;
      if (Array.isArray(body.detail)) {
        const joined = body.detail
          .map((item) => item?.msg)
          .filter(Boolean)
          .join(", ");
        if (joined) return joined;
      }
    }
    return ax.message ?? "Request failed";
  }
  if (error instanceof Error) return error.message;
  return String(error);
}

api.interceptors.request.use((config) => {
  const token = getToken();
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

api.interceptors.response.use(
  (response) => response,
  (error: AxiosError) => {
    if (error.response?.status === 401) {
      setToken(null);
    }
    return Promise.reject(error);
  },
);

export const authApi = {
  me: () => api.get<{ user: User }>("/api/auth/me"),
  login: (email: string, password: string) =>
    api.post<{ user: User; token: string }>("/api/auth/login", {
      email,
      password,
    }),
  signup: (name: string, email: string, password: string) =>
    api.post<{ user: User; token: string }>("/api/auth/signup", {
      name,
      email,
      password,
    }),
  update: (updates: Partial<Pick<User, "name" | "email" | "picture">>) =>
    api.patch<{ user: User }>("/api/auth/me", updates),
};
