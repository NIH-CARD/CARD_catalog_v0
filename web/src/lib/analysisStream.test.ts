import { describe, expect, it } from "vitest";
import { CUT_OFF_MESSAGE, REFUSED_MESSAGE, STOPPED_MESSAGE, TOO_LONG_MESSAGE, readAnalysisStream } from "./analysisStream";

const text = (t: string) => `data: ${JSON.stringify({ type: "content_block_delta", delta: { type: "text_delta", text: t } })}\n\n`;
const stop = (reason: string) =>
  `data: ${JSON.stringify({ type: "message_delta", delta: { stop_reason: reason } })}\n\ndata: {"type":"message_stop"}\n\n`;

/** Split into small byte chunks, so events and multi-byte characters straddle reads. */
function streamOf(s: string, size = 7): ReadableStream<Uint8Array> {
  const bytes = new TextEncoder().encode(s);
  return new ReadableStream({
    start(c) {
      for (let i = 0; i < bytes.length; i += size) c.enqueue(bytes.slice(i, i + size));
      c.close();
    },
  });
}

async function run(s: string) {
  let out = "";
  let error = "";
  await readAnalysisStream(streamOf(s), (t) => (out += t)).catch((e: Error) => (error = e.message));
  return { out, error };
}

describe("readAnalysisStream", () => {
  it("returns the whole text when the message completes", async () => {
    expect(await run(text("Aβ and ") + text("tau") + stop("end_turn"))).toEqual({ out: "Aβ and tau", error: "" });
  });
  it("keeps the partial text but reports a connection closed early", async () => {
    expect(await run(text("relative to the AD"))).toEqual({ out: "relative to the AD", error: CUT_OFF_MESSAGE });
  });
  it("reports a response that hit the output limit", async () => {
    expect((await run(text("a") + stop("max_tokens"))).error).toBe(TOO_LONG_MESSAGE);
  });
  it("reports an error event sent mid-stream", async () => {
    expect((await run(text("a") + 'data: {"type":"error","error":{"message":"Overloaded"}}\n\n')).error).toBe(
      `${STOPPED_MESSAGE} (Overloaded)`,
    );
  });
  it("keeps the partial text but reports a dropped connection", async () => {
    let sent = false;
    const body = new ReadableStream<Uint8Array>({
      pull(c) {
        if (sent) return c.error(new TypeError("network error"));
        sent = true;
        c.enqueue(new TextEncoder().encode(text("partial")));
      },
    });
    let out = "";
    await expect(readAnalysisStream(body, (t) => (out += t))).rejects.toThrow(CUT_OFF_MESSAGE);
    expect(out).toBe("partial");
  });
  it("reports a refusal, with or without partial text", async () => {
    expect(await run(text("a") + stop("refusal"))).toEqual({ out: "a", error: REFUSED_MESSAGE });
    expect(await run(stop("refusal"))).toEqual({ out: "", error: REFUSED_MESSAGE });
  });
  it("reports any other unexpected stop reason", async () => {
    expect((await run(text("a") + stop("pause_turn"))).error).toBe(STOPPED_MESSAGE);
  });
});
