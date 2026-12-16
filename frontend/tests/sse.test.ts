import { describe, expect, it } from "vitest";
import { createSseParser, type SseEvent } from "@/lib/sse";

const collect = () => {
  const events: SseEvent[] = [];
  return { events, parser: createSseParser((e) => events.push(e)) };
};
const bytes = (s: string) => new TextEncoder().encode(s);

describe("SSE parser", () => {
  it("parses named events with JSON data", () => {
    const { events, parser } = collect();
    parser.push('event: meta\ndata: {"request_id":"r1"}\n\nevent: token\ndata: {"text":"Hi"}\n\n');
    expect(events).toEqual([
      { event: "meta", data: '{"request_id":"r1"}', id: undefined },
      { event: "token", data: '{"text":"Hi"}', id: undefined },
    ]);
  });

  it("reassembles events split at every possible chunk boundary", () => {
    const stream = 'event: token\ndata: {"text":"a"}\n\nevent: final\ndata: {"answer":"ok"}\n\n';
    for (let cut = 1; cut < stream.length; cut++) {
      const { events, parser } = collect();
      parser.push(stream.slice(0, cut));
      parser.push(stream.slice(cut));
      expect(events.map((e) => e.event)).toEqual(["token", "final"]);
      expect(events[1].data).toBe('{"answer":"ok"}');
    }
  });

  it("handles CRLF and CR line endings, including CR at the end of a chunk", () => {
    const { events, parser } = collect();
    parser.push("event: a\r\ndata: 1\r");
    parser.push("\n\r\nevent: b\rdata: 2\r\r");
    expect(events.map((e) => [e.event, e.data])).toEqual([["a", "1"], ["b", "2"]]);
  });

  it("joins multi-line data, ignores comments and defaults the event name", () => {
    const { events, parser } = collect();
    parser.push(": keep-alive\ndata: line one\ndata:line two\nid: 7\n\n");
    expect(events).toEqual([{ event: "message", data: "line one\nline two", id: "7" }]);
  });

  it("decodes multi-byte characters split across byte chunks", () => {
    const { events, parser } = collect();
    const raw = bytes('event: token\ndata: {"text":"Résumé 日本 🚀"}\n\n');
    for (let i = 0; i < raw.length; i += 3) parser.pushBytes(raw.slice(i, i + 3));
    expect(JSON.parse(events[0].data).text).toBe("Résumé 日本 🚀");
  });

  it("drops an unterminated final event at the end of the stream", () => {
    const { events, parser } = collect();
    parser.push("event: token\ndata: partial");
    parser.end();
    expect(events).toEqual([]);
  });
});
