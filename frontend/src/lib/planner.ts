import { getToken } from "./api";

const PLANNER_URL = (
  import.meta.env.VITE_PLANNER_URL ?? "http://localhost:8501"
).replace(/\/$/, "");

/**
 * Build a URL to the Streamlit planner, optionally prefilling the travel request.
 * The signed-in user's token is passed so the planner can store chats against
 * their account.
 */
export function plannerUrl(prompt?: string): string {
  const params = new URLSearchParams();
  const message = prompt?.trim();
  if (message) params.set("q", message);
  const token = getToken();
  if (token) params.set("token", token);
  const query = params.toString();
  return query ? `${PLANNER_URL}/?${query}` : `${PLANNER_URL}/`;
}
