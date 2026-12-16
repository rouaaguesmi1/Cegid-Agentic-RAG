import { describe, expect, it } from "vitest";
import { apiErrorMessage } from "@/lib/api";

const httpError = (status: number, detail: unknown) => ({ response: { status, data: { detail } } });

describe("upload error messages", () => {
  it.each([
    [409, "A document with this name belongs to another user"],
    [413, "File too large (limit 100 MB)"],
    [400, "Only PDF files are accepted"],
  ])("shows the server's message for %i", (status, detail) => {
    expect(apiErrorMessage(httpError(status, detail), "Upload failed")).toBe(detail);
  });

  it("uses the first validation message for 422", () => {
    const err = httpError(422, [{ loc: ["body", "file"], msg: "Field required" }, { msg: "other" }]);
    expect(apiErrorMessage(err, "Upload failed")).toBe("Field required");
  });

  it("falls back when there is no usable detail (network error, empty body, HTML page)", () => {
    expect(apiErrorMessage(new Error("Network Error"), "Upload failed")).toBe("Upload failed");
    expect(apiErrorMessage(httpError(500, ""), "Upload failed")).toBe("Upload failed");
    expect(apiErrorMessage({ response: { status: 502, data: "<html>" } }, "Upload failed")).toBe("Upload failed");
  });
});
