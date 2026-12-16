import axios from "axios";
import { announceSessionExpired, getToken } from "./session";

export const BASE = process.env.NEXT_PUBLIC_API_URL
  ? `${process.env.NEXT_PUBLIC_API_URL}/api/v1`
  : "/api/backend";

const MINUTE = 60_000;
// Ingestion runs OCR, table extraction and embeddings; multi-step modes make
// several LLM calls. Both can take minutes.
const UPLOAD_TIMEOUT = 30 * MINUTE;
const QUERY_TIMEOUT = 10 * MINUTE;
const EXPLAIN_TIMEOUT = 5 * MINUTE;

const api = axios.create({ baseURL: BASE, timeout: 2 * MINUTE });
/** The shared client, exported for tests. */
export { api as apiClient };

api.interceptors.request.use((config) => {
  const token = getToken();
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

/** True when the request was sent by a session that has since ended or changed. */
const isFromOldSession = (config?: { headers?: any }) => {
  const sent = config?.headers?.Authorization;
  return Boolean(sent) && sent !== `Bearer ${getToken()}`;
};

api.interceptors.response.use(
  (response) => {
    // Never let a late response fill the store with the previous user's data.
    if (isFromOldSession(response.config)) return Promise.reject(new Error("Session changed"));
    return response;
  },
  (error) => {
    const isLogin = String(error?.config?.url ?? "").startsWith("/auth/login");
    if (error?.response?.status === 401 && !isLogin && !isFromOldSession(error.config)) {
      announceSessionExpired();
    }
    return Promise.reject(error);
  },
);

/** Server-provided message when there is one (FastAPI: string, or a list for 422). */
export function apiErrorMessage(err: any, fallback: string): string {
  const detail = err?.response?.data?.detail;
  if (typeof detail === "string" && detail) return detail;
  if (Array.isArray(detail) && detail[0]?.msg) return String(detail[0].msg);
  return fallback;
}

// ── Types ────────────────────────────────────────────────────────

export interface QueryPayload {
  query: string;
  mode: string;
  session_id: string;
  source_filter?: string;
  output_mode?: string; // "answer" | "summary" | "report"
}

export interface QueryResponse {
  answer: string;
  chunks: Chunk[];
  steps: AgentStep[];
  mode: string;
  language: string;
  latency_ms: number;
  request_id: string;
  cached: boolean;
  retrieval_latency_ms?: number;
  generation_latency_ms?: number;
  output_mode?: string;
  grounding_score?: number | null;
  confidence?: number | null;
}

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

export interface Source {
  name: string;
  chunks: number;
  pages: number;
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

export interface ImageMeta {
  image_id: string;
  page: number;
  width: number;
  height: number;
}

export interface UploadState {
  filename: string;
  state: string;
  progress: number;
  error?: string;
  chunks_stored?: number;
  embedding_status?: string;
}

export interface NoteData {
  id: string;
  user_id: string;
  chat_id?: string;
  title: string;
  content: string;
  created_at: string;
  updated_at: string;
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

export interface AuthResponse extends UserProfile {
  token: string;
}

/** Offline evaluation against questions with known correct sources. */
export interface EvaluationSummary {
  run_at: string;
  n_questions: number;
  hit_rate: number;
  precision_at_k: number;
  recall_at_k: number;
  mrr: number;
  k: number;
}

/** Live averages. Precision and recall need ground truth, so only `evaluation` has them. */
export interface MetricsAggregate {
  total_queries: number;
  avg_similarity: number | null;
  avg_top_similarity: number | null;
  avg_grounding: number | null;
  not_found_rate: number | null;
  avg_retrieval_ms: number | null;
  avg_generation_ms: number | null;
  avg_total_ms: number | null;
  avg_tokens_total: number | null;
  feedback: { up: number; down: number; none: number };
  feedback_ratio: number | null;
  evaluation: EvaluationSummary | null;
}

export interface SourceTraceEntry {
  source: string;
  score: number | null;
  snippet: string;
}

export interface LimeExplanation {
  type: string;
  attributions: { word: string; weight: number }[];
}

export interface HelpTicket {
  id: string;
  user_id: string;
  subject: string;
  message: string;
  category: string;
  status: string;
  created_at: string;
}

// ── Query ────────────────────────────────────────────────────────

export const queryAPI = (payload: QueryPayload, signal?: AbortSignal) =>
  api.post<QueryResponse>("/query", payload, { timeout: QUERY_TIMEOUT, signal }).then((r) => r.data);

// ── Upload & Ingestion ───────────────────────────────────────────

export const uploadPDF = (file: File, onProgress?: (pct: number) => void) => {
  const fd = new FormData();
  fd.append("file", file);
  return api.post<{ source: string; chunks_stored: number; tables: number; state: string }>(
    "/upload", fd, {
      headers: { "Content-Type": "multipart/form-data" },
      timeout: UPLOAD_TIMEOUT,
      onUploadProgress: (e) => {
        if (onProgress && e.total) onProgress(Math.round((e.loaded / e.total) * 100));
      },
    }
  ).then((r) => r.data);
};

export const getUploadStatus = (filename: string) =>
  api.get<UploadState>(`/upload/status/${encodeURIComponent(filename)}`).then((r) => r.data);

export const getAllUploadStates = () =>
  api.get<UploadState[]>("/upload/all").then((r) => r.data);

// ── Files ────────────────────────────────────────────────────────

export const getFiles = () =>
  api.get<FileMeta[]>("/files").then((r) => r.data);

export const deleteFile = (filename: string) =>
  api.delete(`/files/${encodeURIComponent(filename)}`).then((r) => r.data);

export const fetchPdfBlobUrl = async (filename: string): Promise<string> => {
  const res = await api.get(`/files/${encodeURIComponent(filename)}/download`, {
    responseType: "blob",
  });
  return URL.createObjectURL(res.data);
};

export const downloadAuthenticatedPdf = async (path: string, downloadName: string) => {
  const res = await api.get(path, { responseType: "blob" });
  const url = URL.createObjectURL(res.data);
  const a = document.createElement("a");
  a.href = url;
  a.download = downloadName;
  a.click();
  URL.revokeObjectURL(url);
};

// ── PDF Images ───────────────────────────────────────────────────

export const getPdfImages = (filename: string, pages?: number[]) =>
  api.get<ImageMeta[]>(
    `/files/${encodeURIComponent(filename)}/images${
      pages && pages.length ? `?pages=${pages.join(",")}` : ""
    }`
  ).then((r) => r.data);

/** Images need the auth header, so <img src> cannot load them. Revoke the URL after use. */
export const fetchImageBlobUrl = async (imageId: string): Promise<string> => {
  const res = await api.get(`/images/${encodeURIComponent(imageId)}`, { responseType: "blob" });
  return URL.createObjectURL(res.data);
};

// ── Sources ──────────────────────────────────────────────────────

export const getSources = () =>
  api.get<Source[]>("/sources").then((r) => r.data);

export const deleteSource = (name: string) =>
  api.delete(`/sources/${encodeURIComponent(name)}`).then((r) => r.data);

// ── Feedback ─────────────────────────────────────────────────────

export const submitFeedback = (payload: {
  request_id: string;
  query: string;
  response: string;
  rating: "up" | "down";
  chunks: Chunk[];
}) => api.post("/feedback", payload).then((r) => r.data);

// ── Notes ────────────────────────────────────────────────────────

export const getNotes = () =>
  api.get<NoteData[]>("/notes").then((r) => r.data);

export const createNote = (title: string, content: string, chatId?: string) =>
  api.post<NoteData>("/notes", { title, content, chat_id: chatId }).then((r) => r.data);

export const updateNote = (noteId: string, title?: string, content?: string) =>
  api.put<NoteData>(`/notes/${noteId}`, { title, content }).then((r) => r.data);

export const deleteNoteAPI = (noteId: string) =>
  api.delete(`/notes/${noteId}`).then((r) => r.data);

// ── Auth ─────────────────────────────────────────────────────────

export const registerUser = (username: string, password: string, displayName: string = "") =>
  api.post<AuthResponse>("/auth/register", { username, password, display_name: displayName }).then((r) => r.data);

export const loginUser = (username: string, password: string) =>
  api.post<AuthResponse>("/auth/login", { username, password }).then((r) => r.data);

/** The token is passed in because the caller clears the session without waiting. */
export const logoutUser = (token: string) =>
  api.post("/auth/logout", null, { headers: { Authorization: `Bearer ${token}` } });

export const getProfile = (username: string) =>
  api.get<UserProfile>(`/auth/profile/${encodeURIComponent(username)}`).then((r) => r.data);

export const updateProfile = (username: string, displayName?: string, avatar?: string, preferences?: Record<string, any>) =>
  api.put<UserProfile>("/auth/profile", { username, display_name: displayName, avatar, preferences }).then((r) => r.data);

export const changePassword = (username: string, oldPassword: string, newPassword: string) =>
  api.post<{ status: string; token?: string }>("/auth/change-password", { username, old_password: oldPassword, new_password: newPassword }).then((r) => r.data);

// ── Voice ────────────────────────────────────────────────────────

export const speechToText = async (audioBlob: Blob, filename: string = "audio.webm") => {
  const fd = new FormData();
  fd.append("file", audioBlob, filename);
  return api.post<{ text: string; language: string }>("/voice/stt", fd, {
    headers: { "Content-Type": "multipart/form-data" },
  }).then((r) => r.data);
};

export const textToSpeech = async (text: string, voice?: string) => {
  const res = await api.post("/voice/tts", { text, voice }, { responseType: "blob" });
  return res.data as Blob;
};

// ── Translation ──────────────────────────────────────────────────

export const translateText = (text: string, target: "en" | "fr") =>
  api.post<{ translated: string; target: string; source: string }>("/translate", { text, target }).then((r) => r.data);

// ── Suggestions ──────────────────────────────────────────────────

export const getSuggestions = (payload: { query: string; answer: string; language: string }) =>
  api.post<{ questions: string[] }>("/suggest", payload).then((r) => r.data);

// ── Session ──────────────────────────────────────────────────────

export const clearSession = (session_id: string) =>
  api.post("/session/clear", { session_id }).then((r) => r.data);

export const createChatBackend = (chatId: string, title: string = "New chat") =>
  api.post<{ id: string; title: string }>("/chats", { chat_id: chatId, title }).then((r) => r.data);

export const deleteChatBackend = (chatId: string) =>
  api.delete(`/chats/${encodeURIComponent(chatId)}`).then((r) => r.data);

// ── Stats & Metrics ──────────────────────────────────────────────

export const getStats = () =>
  api.get("/stats").then((r) => r.data);

export const getMetrics = () =>
  api.get<MetricsAggregate>("/metrics").then((r) => r.data);

export const explainWithLime = (requestId: string, query: string, document: string) =>
  api.get<LimeExplanation>(`/explain/${encodeURIComponent(requestId)}`, {
    params: { type: "lime", query, document },
    timeout: EXPLAIN_TIMEOUT,
  }).then((r) => r.data);

export const getMetricsHistory = (limit: number = 50) =>
  api.get<any[]>(`/metrics/history?limit=${limit}`).then((r) => r.data);

export interface SessionMetrics {
  session_id: string;
  created_at: string;
  queries: any[];
  total_queries: number;
  avg_latency_ms: number | null;
  avg_grounding: number | null;
}

export const getSessionsHistory = () =>
  api.get<SessionMetrics[]>("/metrics/sessions").then((r) => r.data);

export interface RedisLogsResponse {
  path: string;
  lines: string[];
  message?: string;
}

export const getRedisLogs = (lines: number = 200) =>
  api.get<RedisLogsResponse>(`/monitoring/redis-logs?lines=${lines}`).then((r) => r.data);

export interface SystemHealth {
  status: string;
  uptime_seconds: number;
  memory_usage_mb: number | null;
  cpu_percent: number | null;
  total_chunks: number;
  total_sessions: number;
  total_messages: number;
  total_feedback: number;
  cache_size: number;
  redis?: {
    connected: boolean;
    host?: string;
    port?: number;
    keys?: number;
    used_memory_human?: string;
    connected_clients?: number;
    uptime_in_seconds?: number;
    error?: string;
  };
  mlflow?: {
    available: boolean;
    tracking_uri?: string;
    experiment?: string;
    experiment_id?: string | null;
    run_count?: number;
    latest_run_start_time?: string;
    error?: string;
  };
  active_model: string;
  provider: string;
}

export const getSystemHealth = () =>
  api.get<SystemHealth>("/system/health").then((r) => r.data);

// ── Reports ───────────────────────────────────────────────────────

export interface ReportData {
  id: string;
  user_id: string;
  chat_id: string | null;
  type: "summary" | "report";
  title: string;
  content: string;
  version: number;
  created_at: string;
}

export const getReports = (chatId?: string) =>
  api.get<ReportData[]>(`/reports${chatId ? `?chat_id=${encodeURIComponent(chatId)}` : ""}`).then((r) => r.data);

export interface ChatSummary {
  id: string;
  user_id: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count: number;
}

export interface ChatMessageFromBackend {
  id: string;
  role: "user" | "assistant";
  content: string;
  request_id?: string;
  mode?: string;
  language?: string;
  latency_ms?: number;
  retrieval_latency_ms?: number;
  generation_latency_ms?: number;
  cached?: boolean;
  timestamp: string;
  /** Passages the answer used, saved with it. */
  sources?: Chunk[];
}

export const getChats = () =>
  api.get<ChatSummary[]>("/chats").then((r) => r.data);

export const getChatMessages = (chatId: string) =>
  api.get<ChatMessageFromBackend[]>(`/chats/${encodeURIComponent(chatId)}/messages`).then((r) => r.data);

// ── Help & Support ───────────────────────────────────────────────

export const getHelpOverview = () =>
  api.get("/help/overview").then((r) => r.data);

export const submitTicket = (userId: string, subject: string, message: string, category: string = "general") =>
  api.post<{ ticket_id: string; status: string }>("/help/ticket", { user_id: userId, subject, message, category }).then((r) => r.data);

export const getTickets = (userId: string) =>
  api.get<HelpTicket[]>(`/help/tickets/${encodeURIComponent(userId)}`).then((r) => r.data);
