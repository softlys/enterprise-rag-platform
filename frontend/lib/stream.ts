import type { Message } from "./types";
// Decode incrementally: UTF-8 code points and SSE lines can span transport packets.
export async function readAnswer(
  stream: ReadableStream<Uint8Array>,
  append: (text: string) => void,
): Promise<Message> {
  const reader = stream.getReader();
  const decoder = new TextDecoder();
  let pending = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      const lines = (pending + decoder.decode(value, { stream: !done })).split(/\r?\n/);
      pending = done ? "" : lines.pop() || "";
      for (const line of lines) {
        if (!line.startsWith("data:")) continue;
        const frame = JSON.parse(line.slice(5)) as {
          delta?: string;
          result?: Message;
          error?: string;
        };
        if (frame.error) throw new Error(frame.error);
        if (frame.delta) append(frame.delta);
        if (frame.result) return frame.result;
      }
      if (done)
        throw new Error("Stream ended before the answer was saved. Check conversation history.");
    }
  } finally {
    await reader.cancel().catch(() => undefined);
  }
}
