import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/api", () => ({
  BASE: "/api/backend",
  queryAPI: vi.fn(),
}));

import { queryAPI } from "@/lib/api";
import { queryWithStreaming, StreamHttpError, StreamServerError, isAbortError } from "@/lib/stream";
import { SESSION_EXPIRED_EVENT, setToken } from "@/lib/session";

const payload = { query: "q", mode: "classic", session_id: "s1" };
const final = { answer: "Full answer", chunks: [], steps: [], mode: "classic", language: "en",
  latency_ms: 1, request_id: "r1", cached: false };

/** A fetch Response whose body yields `parts` one by one. */
function sseResponse(parts: string[], { status = 200, type = "text/event-stream", failAfter = -1 } = {}) {
  const enc = new TextEncoder();
  let i = 0;
  const body = new ReadableStream<Uint8Array>({
    pull(controller) {
      if (i === failAfter) return controller.error(new TypeError("network error"));
      if (i < parts.length) controller.enqueue(enc.encode(parts[i++]));
      else controller.close();
    },
  });
  return new Response(body, { status, headers: { "content-type": type } });
}
const ev = (name: string, data: unknown) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`;

beforeEach(() => {
  vi.mocked(queryAPI).mockReset();
  setToken("tok-1");
});

describe("queryWithStreaming", () => {
  it("streams tokens, stages and returns the final payload", async () => {
    const fetchImpl = vi.fn(async () => sseResponse([
      ev("meta", { request_id: "r1", mode: "classic" }),
      ev("status", { stage: "retrieving" }),
      'event: token\ndata: {"text":"Full "}\n\nevent: tok',    // event split across chunks
      'en\ndata: {"text":"answer"}\n\n',
      ev("final", final),
    ]));
    const tokens: string[] = [];
    const stages: string[] = [];
    const result = await queryWithStreaming(payload, {
      onToken: (t) => tokens.push(t), onStatus: (s) => stages.push(s.stage),
    }, undefined, fetchImpl);

    expect(result).toEqual(final);
    expect(tokens.join("")).toBe("Full answer");
    expect(stages).toEqual(["retrieving"]);
    const [url, init] = fetchImpl.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/backend/query/stream");
    expect((init.headers as Record<string, string>).Authorization).toBe("Bearer tok-1");
    expect(JSON.parse(init.body as string)).toEqual(payload);
    expect(queryAPI).not.toHaveBeenCalled();
  });

  it.each([404, 405])("falls back to /query when the stream endpoint returns %i", async (status) => {
    vi.mocked(queryAPI).mockResolvedValue(final);
    const onFallback = vi.fn();
    const fetchImpl = vi.fn(async () => new Response("{}", { status }));
    await expect(queryWithStreaming(payload, { onFallback }, undefined, fetchImpl)).resolves.toEqual(final);
    expect(onFallback).toHaveBeenCalledOnce();
    expect(queryAPI).toHaveBeenCalledWith(payload, undefined);
  });

  it("falls back when the connection breaks before the first token", async () => {
    vi.mocked(queryAPI).mockResolvedValue(final);
    const fetchImpl = vi.fn(async () => sseResponse([ev("meta", { request_id: "r1", mode: "x" })], { failAfter: 1 }));
    await expect(queryWithStreaming(payload, {}, undefined, fetchImpl)).resolves.toEqual(final);
  });

  it("falls back when the response is not an event stream (a buffering proxy, an HTML error page)", async () => {
    vi.mocked(queryAPI).mockResolvedValue(final);
    const fetchImpl = vi.fn(async () => new Response("<html>", { status: 200, headers: { "content-type": "text/html" } }));
    await expect(queryWithStreaming(payload, {}, undefined, fetchImpl)).resolves.toEqual(final);
  });

  it("does not fall back once tokens have arrived, so the answer is not generated twice", async () => {
    const fetchImpl = vi.fn(async () => sseResponse([ev("token", { text: "par" })], { failAfter: 1 }));
    await expect(queryWithStreaming(payload, {}, undefined, fetchImpl)).rejects.toThrow("network error");
    expect(queryAPI).not.toHaveBeenCalled();
  });

  it("reports a server error event without retrying", async () => {
    const fetchImpl = vi.fn(async () => sseResponse([ev("error", { detail: "Model unavailable", request_id: "r9" })]));
    const err = await queryWithStreaming(payload, {}, undefined, fetchImpl).catch((e) => e);
    expect(err).toBeInstanceOf(StreamServerError);
    expect(err.message).toBe("Model unavailable");
    expect(err.requestId).toBe("r9");
    expect(queryAPI).not.toHaveBeenCalled();
  });

  it("announces an expired session on 401 and does not fall back", async () => {
    const expired = vi.fn();
    window.addEventListener(SESSION_EXPIRED_EVENT, expired);
    const fetchImpl = vi.fn(async () => new Response(JSON.stringify({ detail: "Invalid token" }), { status: 401 }));
    const err = await queryWithStreaming(payload, {}, undefined, fetchImpl).catch((e) => e);
    window.removeEventListener(SESSION_EXPIRED_EVENT, expired);
    expect(err).toBeInstanceOf(StreamHttpError);
    expect(err.response.status).toBe(401);
    expect(expired).toHaveBeenCalledOnce();
    expect(queryAPI).not.toHaveBeenCalled();
  });

  it("surfaces 403 and similar errors with the server's message", async () => {
    const fetchImpl = vi.fn(async () => new Response(JSON.stringify({ detail: "Access denied" }), { status: 403 }));
    await expect(queryWithStreaming(payload, {}, undefined, fetchImpl)).rejects.toThrow("Access denied");
  });

  it("stops on abort and never falls back", async () => {
    const controller = new AbortController();
    const fetchImpl = vi.fn(async (_url: string, init?: RequestInit) => {
      controller.abort();
      init?.signal?.throwIfAborted();
      return sseResponse([]);
    });
    const err = await queryWithStreaming(payload, {}, controller.signal, fetchImpl as unknown as typeof fetch).catch((e) => e);
    expect(isAbortError(err)).toBe(true);
    expect(queryAPI).not.toHaveBeenCalled();
  });

  it("abandons the stream when the user signs out mid-answer", async () => {
    const fetchImpl = vi.fn(async () => {
      const enc = new TextEncoder();
      let n = 0;
      return new Response(new ReadableStream<Uint8Array>({
        pull(c) {
          if (n++ === 0) { c.enqueue(enc.encode(ev("token", { text: "a" }))); setToken(null); }
          else c.enqueue(enc.encode(ev("token", { text: "b" })));
        },
      }), { headers: { "content-type": "text/event-stream" } });
    });
    const err = await queryWithStreaming(payload, {}, undefined, fetchImpl).catch((e) => e);
    expect(isAbortError(err)).toBe(true);
  });
});
