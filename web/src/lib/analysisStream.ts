/** Shown when the connection closes before the model signals it has finished. */
export const CUT_OFF_MESSAGE = "The connection closed before the analysis finished, so it is incomplete. Please run it again.";
/** Shown when the model stops at its output limit. */
export const TOO_LONG_MESSAGE = "The analysis reached its length limit, so it is incomplete. Try a narrower selection.";
/** Shown when the model declines to answer, or to continue. */
export const REFUSED_MESSAGE = "The AI model declined to complete this analysis, so it is incomplete. Try a different selection.";
/** Shown when the model stops for any other unexpected reason. */
export const STOPPED_MESSAGE = "The analysis stopped unexpectedly, so it is incomplete. Please run it again.";

/**
 * Read an Anthropic SSE stream, passing each piece of text to onText.
 * Throws if the stream reports an error or ends before the message is complete,
 * so a partial analysis is never presented as a finished one.
 */
export async function readAnalysisStream(
  body: ReadableStream<Uint8Array>,
  onText: (text: string) => void,
): Promise<void> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let stopReason: string | null = null;
  let finished = false;

  const handleLine = (line: string) => {
    if (!line.startsWith("data: ")) return;
    let event;
    try {
      event = JSON.parse(line.slice(6));
    } catch {
      return; // a line cut mid-JSON also lacks message_stop, reported below
    }
    if (event.type === "content_block_delta" && event.delta?.type === "text_delta") onText(event.delta.text);
    else if (event.type === "message_delta") stopReason = event.delta?.stop_reason ?? stopReason;
    else if (event.type === "message_stop") finished = true;
    else if (event.type === "error") throw new Error(`${STOPPED_MESSAGE} (${event.error?.message ?? "unknown error"})`);
  };

  while (true) {
    // A dropped connection rejects here with a bare browser message ("network error").
    const { done, value } = await reader.read().catch(() => {
      throw new Error(CUT_OFF_MESSAGE);
    });
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";
    lines.forEach(handleLine);
  }
  handleLine(buffer);

  if (!finished) throw new Error(CUT_OFF_MESSAGE);
  if (stopReason === "max_tokens") throw new Error(TOO_LONG_MESSAGE);
  if (stopReason === "refusal") throw new Error(REFUSED_MESSAGE);
  if (stopReason !== "end_turn" && stopReason !== "stop_sequence") throw new Error(STOPPED_MESSAGE);
}
