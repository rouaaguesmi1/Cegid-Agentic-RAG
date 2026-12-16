import { beforeEach, describe, expect, it, vi } from "vitest";
import { AxiosError, type AxiosAdapter } from "axios";
import { SESSION_EXPIRED_EVENT, TOKEN_KEY, USER_KEY, getToken, setToken } from "@/lib/session";

const user = { id: "u1", username: "alice", display_name: "Alice", avatar: null, created_at: "", last_login: null,
  preferences: { language: "en", mode: "auto", theme: "light" } };

/** Fresh modules, so the store reads localStorage as on a page load. */
async function load() {
  vi.resetModules();
  const store = await import("@/lib/store");
  const api = await import("@/lib/api");
  return { useStore: store.useStore, api };
}

const respondWith = (status: number, data: unknown = {}): AxiosAdapter => async (config) => {
  const response = { data, status, statusText: "", headers: {}, config };
  if (status >= 400) throw new AxiosError("fail", String(status), config, null, response as never);
  return response;
};

beforeEach(() => localStorage.clear());

describe("session handling", () => {
  it("treats a stored profile without a token as signed out (old versions)", async () => {
    localStorage.setItem(USER_KEY, JSON.stringify(user));
    const { useStore } = await load();
    expect(useStore.getState().user).toBeNull();
    expect(localStorage.getItem(USER_KEY)).toBeNull();
  });

  it("restores a session that has a token", async () => {
    localStorage.setItem(USER_KEY, JSON.stringify(user));
    localStorage.setItem(TOKEN_KEY, "tok");
    const { useStore } = await load();
    expect(useStore.getState().user?.id).toBe("u1");
  });

  it("sends the token, never the user id, as the bearer", async () => {
    setToken("secret-token");
    const { api } = await load();
    let sent: string | undefined;
    api.apiClient.defaults.adapter = async (config) => {
      sent = String(config.headers.Authorization);
      return { data: [], status: 200, statusText: "", headers: {}, config };
    };
    await api.getNotes();
    expect(sent).toBe("Bearer secret-token");
  });

  it("clears every piece of user data when the server answers 401", async () => {
    localStorage.setItem(USER_KEY, JSON.stringify(user));
    setToken("tok");
    const { useStore, api } = await load();
    useStore.setState({
      chats: [{ id: "c1", title: "t", messages: [], createdAt: 0 }],
      activeChatId: "c1",
      files: [{ filename: "a.pdf" } as never],
      notes: [{ id: "n", title: "x", content: "", createdAt: 0 }],
    });
    const expired = vi.fn();
    window.addEventListener(SESSION_EXPIRED_EVENT, expired);
    api.apiClient.defaults.adapter = respondWith(401, { detail: "Invalid token" });
    await expect(api.getNotes()).rejects.toBeTruthy();
    window.removeEventListener(SESSION_EXPIRED_EVENT, expired);

    expect(expired).toHaveBeenCalledOnce();
    const s = useStore.getState();
    expect(s.user).toBeNull();
    expect(s.chats).toEqual([]);
    expect(s.files).toEqual([]);
    expect(s.notes).toEqual([]);
    expect(getToken()).toBeNull();
  });

  it("does not end the session when a login attempt fails", async () => {
    const { api } = await load();
    const expired = vi.fn();
    window.addEventListener(SESSION_EXPIRED_EVENT, expired);
    api.apiClient.defaults.adapter = respondWith(401, { detail: "Invalid credentials" });
    await expect(api.loginUser("alice", "wrong-password")).rejects.toBeTruthy();
    window.removeEventListener(SESSION_EXPIRED_EVENT, expired);
    expect(expired).not.toHaveBeenCalled();
  });

  it("ignores a late response sent with the previous session's token", async () => {
    setToken("old");
    const { api } = await load();
    api.apiClient.defaults.adapter = async (config) => {
      setToken("new");                      // another user signed in meanwhile
      return { data: [{ id: "x" }], status: 200, statusText: "", headers: {}, config };
    };
    await expect(api.getNotes()).rejects.toThrow("Session changed");
  });
});
