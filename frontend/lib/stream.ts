/**
 * Streaming answers from POST /query/stream (server-sent events over fetch,
 * since EventSource cannot POST or send an Authorization header).
 *
 * Events: meta {request_id, mode} · status {stage, detail?} · token {text}
 *         final {same JSON as /query} · error {detail, request_id}
 *
 * Falls back to the plain /query endpoint when streaming is not available
 * (404/405) or the stream breaks before the first token, so the user still
 * gets an answer.
 */
import { BASE, queryAPI, type QueryPayload, type QueryResponse } from "./api";
import { announceSessionExpired, getToken } from "./session";
import { createSseParser } from "./sse";

export type StreamStage = "retrieving" | "searching" | "generating";

export interface StreamHandlers {
  onMeta?: (meta: { request_id: string; mode: string }) => void;
  onStatus?: (status: { stage: StreamStage | string; detail?: string }) => void;
  onToken?: (text: string) => void;
  /** Called when the answer is fetched from /query instead of the stream. */
  onFallback?: (reason: string) => void;
}

/** Shaped like an axios error so `apiErrorMessage` and 401 handling work unchanged. */
type ErrorBody = { detail?: unknown } & Record<string, unknown>;

export class StreamHttpError extends Error {
  response: { status: number; data: ErrorBody };
  constructor(status: number, data: ErrorBody) {
    super(typeof data?.detail === "string" ? data.detail : `HTTP ${status}`);
    this.name = "StreamHttpError";
    this.response = { status, data };
  }
}

/** The server reported an error inside the stream: no fallback, it already handled the query. */
export class StreamServerError extends Error {
  response: { status: number; data: ErrorBody };
  requestId?: string;
  constructor(detail: string, requestId?: string) {
    super(detail);
    this.name = "StreamServerError";
    this.requestId = requestId;
    this.response = { status: 500, data: { detail } };
  }
}

/** Reasons that justify retrying on /query. Anything else is a real failure. */
class FallbackSignal extends Error {}

export const isAbortError = (err: unknown) => {
  const e = err as { name?: string; code?: string } | null;
  return e?.name === "AbortError" || e?.name === "CanceledError" || e?.code === "ERR_CANCELED";
};

export async function queryWithStreaming(
  payload: QueryPayload,
  handlers: StreamHandlers = {},
  signal?: AbortSignal,
  fetchImpl: typeof fetch = (input, init) => fetch(input, init),
): Promise<QueryResponse> {
  try {
    return await streamQuery(payload, handlers, signal, fetchImpl);
  } catch (err) {
    if (!(err instanceof FallbackSignal) || signal?.aborted) throw err;
    handlers.onFallback?.(err.message);
    return queryAPI(payload, signal);
  }
}

async function streamQuery(
  payload: QueryPayload,
  handlers: StreamHandlers,
  signal: AbortSignal | undefined,
  fetchImpl: typeof fetch,
): Promise<QueryResponse> {
  const token = getToken();
  let res: Response;
  try {
    res = await fetchImpl(`${BASE}/query/stream`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "text/event-stream",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify(payload),
      signal,
      cache: "no-store",
    });
  } catch (err) {
    if (isAbortError(err)) throw err;
    throw new FallbackSignal(`stream request failed: ${(err as Error)?.message ?? err}`);
  }

  const sessionChanged = () => token !== getToken();

  if (!res.ok) {
    if (res.status === 404 || res.status === 405) throw new FallbackSignal(`stream endpoint returned ${res.status}`);
    const data = await res.json().catch(() => ({}));
    if (res.status === 401 && !sessionChanged()) announceSessionExpired();
    throw new StreamHttpError(res.status, data);
  }
  if (!res.body || !(res.headers.get("content-type") ?? "").includes("text/event-stream")) {
    throw new FallbackSignal("response is not an event stream");
  }

  // Assigned inside the parser callback, so kept in an object (no narrowing to null).
  const out: { final: QueryResponse | null; error: StreamServerError | null; gotToken: boolean } =
    { final: null, error: null, gotToken: false };

  const parser = createSseParser(({ event, data }) => {
    if (out.final || out.error) return;
    // eslint-disable-next-line @typescript-eslint/no-explicit-any -- shape depends on the event
    let body: any;
    try { body = JSON.parse(data); } catch { return; }      // ignore malformed events
    switch (event) {
      case "meta":   handlers.onMeta?.(body); break;
      case "status": handlers.onStatus?.(body); break;
      case "token":
        if (typeof body?.text === "string" && body.text) {
          out.gotToken = true;
          handlers.onToken?.(body.text);
        }
        break;
      case "final":  out.final = body as QueryResponse; break;
      case "error":
        out.error = new StreamServerError(
          typeof body?.detail === "string" ? body.detail : "The question could not be answered",
          body?.request_id,
        );
        break;
    }
  });

  const reader = res.body.getReader();
  try {
    while (!out.final && !out.error) {
      if (sessionChanged()) throw new DOMException("Session changed", "AbortError");
      const { done, value } = await reader.read();
      if (done) break;
      parser.pushBytes(value);
    }
    parser.end();
  } catch (err) {
    if (isAbortError(err) || out.gotToken) throw err;
    throw new FallbackSignal(`stream broke before the first token: ${(err as Error)?.message ?? err}`);
  } finally {
    reader.cancel().catch(() => {});
  }

  if (out.error) throw out.error;
  if (out.final) return out.final;
  if (!out.gotToken) throw new FallbackSignal("stream ended without an answer");
  throw new Error("The answer stream ended unexpectedly. Please try again.");
}
