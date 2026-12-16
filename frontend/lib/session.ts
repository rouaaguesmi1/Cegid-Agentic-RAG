/**
 * Session token storage, kept apart from the user profile.
 *
 * lib/api.ts and lib/store.ts both need the token. This module imports neither,
 * so there is no import cycle: the API client announces an expired session with
 * a DOM event and the store listens for it.
 */
export const TOKEN_KEY = "rag_token";
export const USER_KEY = "rag_user";
export const SESSION_EXPIRED_EVENT = "rag:session-expired";

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string | null) {
  if (typeof window === "undefined") return;
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

export function announceSessionExpired() {
  if (typeof window !== "undefined") window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
}
