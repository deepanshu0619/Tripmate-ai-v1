import axios, { AxiosError } from "axios";

import type {
  ChatWidget,
  Conversation,
  ToolActivity,
  Trip,
  User,
} from "../types";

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

export const tripsApi = {
  list: () => api.get<Trip[]>("/api/trips"),
  get: (id: string) => api.get<Trip>(`/api/trips/${id}`),
  create: (payload: Partial<Trip>) => api.post<Trip>("/api/trips", payload),
  update: (id: string, payload: Partial<Trip>) =>
    api.patch<Trip>(`/api/trips/${id}`, payload),
  remove: (id: string) => api.delete(`/api/trips/${id}`),
};

export interface ApiMessage {
  kind: "user" | "assistant";
  id: string;
  text: string;
  widgets?: ChatWidget[];
  toolActivities?: ToolActivity[];
  error?: boolean;
}

export interface SendMessageResponse {
  conversationId: string;
  message: ApiMessage;
}

export interface MessagesResponse {
  messages: ApiMessage[];
  message: ApiMessage | null;
}

export const chatsApi = {
  list: () => api.get<Conversation[]>("/api/chats"),
  get: (id: string) => api.get<Conversation>(`/api/chats/${id}`),
  send: (id: string, text: string) =>
    api.post<SendMessageResponse>(`/api/chats/${id}/messages`, { text }),
  approve: (id: string, approved: boolean, feedback = "") =>
    api.post<SendMessageResponse>(`/api/chats/${id}/messages`, {
      text: approved
        ? "Approve the itinerary."
        : feedback
          ? `Revise: ${feedback}`
          : "Revise the itinerary.",
      approval: { approved, feedback },
    }),
  messages: (id: string, cursor?: string) =>
    api.get<MessagesResponse>(`/api/chats/${id}/messages`, {
      params: cursor ? { cursor } : undefined,
    }),
};

export interface PlannerConversation {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface PlannerMessage {
  role: "user" | "assistant";
  content: string;
  metadata: Record<string, unknown>;
  created_at: string;
}

export type AccommodationBookingStatus =
  | "booked"
  | "not_booked"
  | "not_needed"
  | "unspecified"
  | "partial"
  | "ambiguous";

export type AccommodationPriceStatus =
  | "unknown"
  | "user_reported_unverified"
  | "source_verified";

export interface AccommodationSummary {
  bookingStatus: AccommodationBookingStatus;
  priceStatus: AccommodationPriceStatus;
  priceInr: number | null;
  reportedPrice: string | null;
}

export interface PlannerResult {
  conversationId: string;
  stage: "confirmation" | "draft" | "clarification" | "final";
  text: string;
  plan: Record<string, unknown> | null;
  awaitingApproval: boolean;
  budgetMode: PlannerBudgetMode;
  accommodation?: AccommodationSummary;
  budgetStatus?: "within_budget" | "over_budget" | "incomplete" | "no_budget" | null;
}

export type PlannerBudgetMode = "legacy" | "modular";

export interface LegacyTravelResponse extends PlannerResult {
  thread_id: string;
  answer: string;
  flight_results: string;
  hotel_results: string;
  itinerary: string;
  llm_calls: number;
}

export const travelApi = {
  create: (query: string, budgetMode: PlannerBudgetMode = "legacy") =>
    api.post<LegacyTravelResponse>("/api/travel", {
      query,
      budget_mode: budgetMode,
    }),
};

export interface PlannerConversationDetail extends PlannerResult {
  conversation: PlannerConversation;
  messages: PlannerMessage[];
}

export interface PlannerMapStop {
  day: number;
  name: string;
}

export interface PlannerMapLocation extends PlannerMapStop {
  latitude: number;
  longitude: number;
}

export interface PlannerMapResponse {
  locations: PlannerMapLocation[];
  notFound: string[];
  lookupErrors: string[];
}

export const plannerApi = {
  list: () => api.get<PlannerConversation[]>("/api/planner/conversations"),
  createPlan: (query: string, budgetMode: PlannerBudgetMode) =>
    api.post<PlannerResult>("/api/planner/plan", {
      query,
      budget_mode: budgetMode,
    }),
  mapLocations: (destination: string, places: PlannerMapStop[]) =>
    api.post<PlannerMapResponse>("/api/planner/map-locations", {
      destination,
      places,
    }),
  get: (id: string) =>
    api.get<PlannerConversationDetail>(`/api/planner/conversations/${encodeURIComponent(id)}`),
  remove: (id: string) =>
    api.delete<void>(`/api/planner/conversations/${encodeURIComponent(id)}`),
  approval: (id: string, approved: boolean, feedback = "") =>
    api.post<PlannerResult>(
      `/api/planner/conversations/${encodeURIComponent(id)}/approval`,
      { approved, feedback },
    ),
  pdf: (id: string) =>
    api.get<Blob>(
      `/api/planner/conversations/${encodeURIComponent(id)}/pdf`,
      { responseType: "blob" },
    ),
};
