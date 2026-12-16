import { create } from "zustand";
import { v4 as uuidv4 } from "uuid";
import { SESSION_EXPIRED_EVENT, TOKEN_KEY, USER_KEY, getToken, setToken } from "./session";

export type Mode = "classic" | "agentic" | "auto" | "fast" | "research" | "analysis" | "cegid";
export type Language = "en" | "fr";

export interface Chunk {
  text: string;
  source: string;
  page: string | number;
  section: string;
  score: number;
}

export interface AgentStep {
  step: number;
  thought: string;
  action: string;
  action_input: string;
  observation: string;
}

export interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  chunks?: Chunk[];
  steps?: AgentStep[];
  mode?: Mode;
  latency_ms?: number;
  request_id?: string;
  language?: Language;
  timestamp: number;
  cached?: boolean;
  output_mode?: string;
  retrieval_latency_ms?: number;
  generation_latency_ms?: number;
  grounding_score?: number | null;
  confidence?: number | null;
  /** True while tokens are still arriving. */
  streaming?: boolean;
  /** Current backend stage while streaming ("retrieving", "searching", "generating"). */
  stage?: string;
  /** The user stopped the answer before it finished. */
  stopped?: boolean;
}

export interface Chat {
  id: string;
  title: string;
  messages: Message[];
  createdAt: number;
  /** Messages stored on the server; the loaded `messages` may still be empty. */
  messageCount?: number;
}

/** A chat nothing was asked in yet: "New Chat" reuses it instead of adding another. */
export const isEmptyChat = (c: Chat) => c.messages.length === 0 && !c.messageCount;

export interface Source {
  name: string;
  chunks: number;
  pages: number;
}

export interface Note {
  id: string;
  title: string;
  content: string;
  chatId?: string;
  userId?: string;
  createdAt: number;
  updatedAt?: number;
}

export interface FileMeta {
  filename: string;
  size_bytes: number;
  chunks: number;
  tables: number;
  pages: number;
  state: string;
  ingested_at: string;
  updated_at: string;
  /** null: shared document, visible to every user. */
  user_id?: string | null;
}

export interface UploadProgress {
  filename: string;
  state: "idle" | "uploading" | "processing" | "indexed" | "ready" | "error";
  progress: number;
  error?: string;
}

export interface UserProfile {
  id: string;
  username: string;
  display_name: string;
  avatar: string | null;
  created_at: string;
  last_login: string | null;
  preferences: {
    language: string;
    mode: string;
    theme: string;
  };
}

interface AppState {
  // User / Auth
  user: UserProfile | null;
  /** Start a session with the profile and token returned by login/register. */
  login: (u: UserProfile, token: string) => void;
  /** Update the signed-in user's profile. */
  setUser: (u: UserProfile) => void;
  logout: () => Promise<void>;
  /** Drop the session and every piece of user data, without calling the server. */
  clearSession: () => void;
  applyUserPreferences: () => void;

  // Chats
  chats: Chat[];
  activeChatId: string | null;
  activeChat: () => Chat | null;
  createChat: () => string;
  setActiveChat: (id: string) => void;
  deleteChat: (id: string) => void;
  setChats: (chats: Chat[]) => void;
  syncChatMessages: (chatId: string) => Promise<void>;
  loadUserChats: () => Promise<void>;
  addMessage: (chatId: string, msg: Omit<Message, "id" | "timestamp">) => string;
  updateMessage: (chatId: string, msgId: string, update: Partial<Message>) => void;

  // Mode & settings
  mode: Mode;
  setMode: (m: Mode) => void;
  language: Language;
  setLanguage: (l: Language) => void;
  autoMode: boolean;
  setAutoMode: (v: boolean) => void;

  // Sources
  sources: Source[];
  setSources: (s: Source[]) => void;
  activeSource: string | null;
  setActiveSource: (s: string | null) => void;

  // Files (document management)
  files: FileMeta[];
  setFiles: (f: FileMeta[]) => void;

  // Upload progress tracking
  uploadProgress: Record<string, UploadProgress>;
  setUploadProgress: (filename: string, state: UploadProgress) => void;
  clearUploadProgress: (filename: string) => void;
  ingestionBlocked: boolean;

  // Notes
  notes: Note[];
  setNotes: (n: Note[]) => void;
  addNote: (n: Omit<Note, "id" | "createdAt">) => void;
  updateNote: (id: string, update: Partial<Note>) => void;
  deleteNote: (id: string) => void;

  // UI
  rightPanelTab: "explainability" | "notes" | "reports";
  setRightPanelTab: (t: "explainability" | "notes" | "reports") => void;
  isUploading: boolean;
  setIsUploading: (v: boolean) => void;
  leftSidebarOpen: boolean;
  setLeftSidebarOpen: (v: boolean) => void;
  rightPanelOpen: boolean;
  setRightPanelOpen: (v: boolean) => void;
  viewingPdfFile: { filename: string; page?: number } | null;
  setViewingPdfFile: (file: { filename: string; page?: number } | null) => void;
  documentPanelOpen: boolean;
  setDocumentPanelOpen: (v: boolean) => void;
}

// Helpers
function loadUser(): UserProfile | null {
  if (typeof window === "undefined") return null;
  // A stored profile without a token (older versions sent the user id) is not a session.
  if (!getToken()) {
    localStorage.removeItem(USER_KEY);
    return null;
  }
  try {
    const raw = localStorage.getItem(USER_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch { return null; }
}

function saveUser(u: UserProfile | null) {
  if (typeof window === "undefined") return;
  if (u) localStorage.setItem(USER_KEY, JSON.stringify(u));
  else localStorage.removeItem(USER_KEY);
}

/** Everything that belongs to one user. Reset on login and logout. */
const emptyUserState = () => ({
  chats: [] as Chat[],
  activeChatId: null,
  mode: "classic" as Mode,
  autoMode: false,
  sources: [] as Source[],
  activeSource: null,
  files: [] as FileMeta[],
  uploadProgress: {} as Record<string, UploadProgress>,
  isUploading: false,
  notes: [] as Note[],
  viewingPdfFile: null,
  documentPanelOpen: false,
});

export const useStore = create<AppState>((set, get) => ({
  // User / Auth
  user: loadUser(),
  login: (u, token) => {
    const { token: _token, ...profile } = u as UserProfile & { token?: string };
    setToken(token);
    saveUser(profile);
    set({ ...emptyUserState(), user: profile });
    get().applyUserPreferences();
  },
  setUser: (u) => {
    saveUser(u);
    set({ user: u });
    get().applyUserPreferences();
  },
  logout: async () => {
    const token = getToken();
    get().clearSession(); // signing out locally must not wait for the server
    if (token) {
      const { logoutUser } = await import("@/lib/api");
      logoutUser(token).catch(() => {});
    }
  },
  clearSession: () => {
    setToken(null);
    saveUser(null);
    set({ ...emptyUserState(), user: null });
  },
  applyUserPreferences: () => {
    const u = get().user;
    if (!u?.preferences) return;
    const prefMode = u.preferences.mode;
    if (prefMode === "auto") {
      set({ autoMode: true });
    } else if (prefMode) {
      set({ mode: prefMode as Mode, autoMode: false });
    }
    if (u.preferences.language === "en" || u.preferences.language === "fr") {
      set({ language: u.preferences.language as Language });
    }
  },

  // Chats
  chats: [],
  activeChatId: null,
  activeChat: () => get().chats.find((c) => c.id === get().activeChatId) ?? null,

  setChats: (chats) => set({ chats }),

  syncChatMessages: async (chatId) => {
    const { getChatMessages } = await import("@/lib/api");
    try {
      const msgs = await getChatMessages(chatId);
      set((s) => ({
        chats: s.chats.map((c) => {
          if (c.id !== chatId) return c;
          return {
            ...c,
            messages: msgs.map((m) => ({
              id: m.id,
              role: m.role,
              content: m.content,
              mode: m.mode as Mode | undefined,
              latency_ms: m.latency_ms,
              request_id: m.request_id,
              language: m.language as Language | undefined,
              cached: m.cached,
              chunks: m.sources?.length ? m.sources : undefined,
              retrieval_latency_ms: m.retrieval_latency_ms,
              generation_latency_ms: m.generation_latency_ms,
              timestamp: new Date(m.timestamp).getTime(),
            })),
          };
        }),
      }));
    } catch { /* chat may not exist on backend yet */ }
  },

  loadUserChats: async () => {
    const { getChats } = await import("@/lib/api");
    const userId = get().user?.id;
    try {
      const backendChats = await getChats();
      if (backendChats.length === 0) {
        get().createChat();
        return;
      }
      const chats: Chat[] = backendChats.map((c) => ({
        id: c.id,
        title: c.title,
        messages: [],
        createdAt: new Date(c.created_at).getTime(),
        messageCount: c.message_count,
      }));
      set({ chats, activeChatId: chats[0]?.id ?? null });
      if (chats[0]?.id) await get().syncChatMessages(chats[0].id);
    } catch {
      if (!userId || get().user?.id !== userId) return; // signed out meanwhile
      if (get().chats.length === 0) get().createChat();
    }
  },

  createChat: () => {
    const empty = get().chats.find(isEmptyChat);
    if (empty) {
      set({ activeChatId: empty.id });
      return empty.id;
    }
    const id = uuidv4();
    const chat: Chat = { id, title: "New chat", messages: [], createdAt: Date.now() };
    set((s) => ({ chats: [chat, ...s.chats], activeChatId: id }));
    import("@/lib/api").then(({ createChatBackend }) => createChatBackend(id).catch(() => {}));
    return id;
  },

  setActiveChat: (id) => {
    set({ activeChatId: id });
    get().syncChatMessages(id);
  },

  deleteChat: (id) => {
    import("@/lib/api").then(({ deleteChatBackend }) => deleteChatBackend(id).catch(() => {}));
    set((s) => {
      const filtered = s.chats.filter(c => c.id !== id);
      return {
        chats: filtered,
        activeChatId: s.activeChatId === id ? (filtered[0]?.id ?? null) : s.activeChatId,
      };
    });
  },

  addMessage: (chatId, msg) => {
    const id = uuidv4();
    const full: Message = { ...msg, id, timestamp: Date.now() } as Message;
    set((s) => ({
      chats: s.chats.map((c) => {
        if (c.id !== chatId) return c;
        const title =
          c.title === "New chat" && msg.role === "user"
            ? msg.content.slice(0, 42) + (msg.content.length > 42 ? "…" : "")
            : c.title;
        return { ...c, title, messages: [...c.messages, full] };
      }),
    }));
    return id;
  },

  updateMessage: (chatId, msgId, update) => {
    set((s) => ({
      chats: s.chats.map((c) => {
        if (c.id !== chatId) return c;
        return {
          ...c,
          messages: c.messages.map((m) =>
            m.id === msgId ? { ...m, ...update } : m
          ),
        };
      }),
    }));
  },

  // Mode
  mode: "classic",
  setMode: (m) => set({ mode: m }),
  language: "en",
  setLanguage: (l) => set({ language: l }),
  autoMode: false,
  setAutoMode: (v) => set({ autoMode: v }),

  // Sources
  sources: [],
  setSources: (s) => set({ sources: s }),
  activeSource: null,
  setActiveSource: (s) => set({ activeSource: s }),

  // Files
  files: [],
  setFiles: (f) => set({ files: f }),

  // Upload progress
  uploadProgress: {},
  setUploadProgress: (filename, state) =>
    set((s) => ({ uploadProgress: { ...s.uploadProgress, [filename]: state } })),
  clearUploadProgress: (filename) =>
    set((s) => {
      const cp = { ...s.uploadProgress };
      delete cp[filename];
      return { uploadProgress: cp };
    }),
  get ingestionBlocked() {
    const states = Object.values(get().uploadProgress);
    return states.some(s => s.state === "uploading" || s.state === "processing");
  },

  // Notes
  notes: [],
  setNotes: (n) => set({ notes: n }),
  addNote: (n) =>
    set((s) => ({
      notes: [{ ...n, id: uuidv4(), createdAt: Date.now() }, ...s.notes],
    })),
  updateNote: (id, update) =>
    set((s) => ({
      notes: s.notes.map((n) => n.id === id ? { ...n, ...update, updatedAt: Date.now() } : n),
    })),
  deleteNote: (id) =>
    set((s) => ({ notes: s.notes.filter((n) => n.id !== id) })),

  // UI
  rightPanelTab: "explainability",
  setRightPanelTab: (t) => set({ rightPanelTab: t }),
  isUploading: false,
  setIsUploading: (v) => set({ isUploading: v }),
  leftSidebarOpen: true,
  setLeftSidebarOpen: (v) => set({ leftSidebarOpen: v }),
  rightPanelOpen: true,
  setRightPanelOpen: (v) => set({ rightPanelOpen: v }),
  viewingPdfFile: null,
  setViewingPdfFile: (file) => set({ viewingPdfFile: file }),
  documentPanelOpen: false,
  setDocumentPanelOpen: (v) => set({ documentPanelOpen: v }),
}));

if (typeof window !== "undefined") {
  window.addEventListener(SESSION_EXPIRED_EVENT, () => useStore.getState().clearSession());
  // Signed in or out in another tab: reload so this tab never mixes two users.
  window.addEventListener("storage", (e) => {
    if (e.key === TOKEN_KEY) window.location.reload();
  });
}
