/**
 * Incremental parser for a text/event-stream body (the WHATWG EventSource format).
 *
 * Network chunks can end anywhere: inside a line, between "\r" and "\n", or in
 * the middle of a multi-byte character. Feed raw bytes to `pushBytes` (or
 * already-decoded text to `push`) and complete events come out in order.
 */
export interface SseEvent {
  event: string;   // "message" when the event has no `event:` field
  data: string;    // `data:` lines joined with "\n"
  id?: string;
}

export function createSseParser(onEvent: (e: SseEvent) => void) {
  const decoder = new TextDecoder("utf-8");
  let buffer = "";
  let pendingCR = false;          // the previous chunk ended with "\r"
  let eventName = "";
  let data: string[] = [];
  let id: string | undefined;

  const dispatch = () => {
    if (data.length) onEvent({ event: eventName || "message", data: data.join("\n"), id });
    eventName = "";
    data = [];
  };

  const handleLine = (line: string) => {
    if (line === "") return dispatch();
    if (line.startsWith(":")) return;                 // comment / keep-alive
    const colon = line.indexOf(":");
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? "" : line.slice(colon + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "event") eventName = value;
    else if (field === "data") data.push(value);
    else if (field === "id" && !value.includes("\0")) id = value;
    // "retry" and unknown fields are ignored
  };

  const push = (text: string) => {
    if (pendingCR && text.startsWith("\n")) text = text.slice(1);
    pendingCR = false;
    buffer += text;
    let start = 0;
    for (let i = 0; i < buffer.length; i++) {
      const c = buffer[i];
      if (c !== "\n" && c !== "\r") continue;
      handleLine(buffer.slice(start, i));
      if (c === "\r") {
        if (i + 1 === buffer.length) pendingCR = true;
        else if (buffer[i + 1] === "\n") i++;
      }
      start = i + 1;
    }
    buffer = buffer.slice(start);
  };

  return {
    push,
    pushBytes: (bytes: Uint8Array) => push(decoder.decode(bytes, { stream: true })),
    /** End of stream: an unterminated final event is discarded, as the spec requires. */
    end: () => {
      push(decoder.decode());
      buffer = "";
      data = [];
      eventName = "";
    },
  };
}
