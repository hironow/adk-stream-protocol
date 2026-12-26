/**
 * The Gemini of the mode "Gemini Direct", in memory: no network, no cost, and the same answer
 * every time. It streams its parts in the order of the provider @ai-sdk/google.
 * The fake Gemini behind the ADK backend is gemini.py.
 */

import { simulateReadableStream } from "ai";
import { MockLanguageModelV4 } from "ai/test";

type Stream = MockLanguageModelV4["doStream"];
type Prompt = Parameters<Stream>[0]["prompt"];
type Part =
  Awaited<ReturnType<Stream>>["stream"] extends ReadableStream<infer P>
    ? P
    : never;

const GREETING = "偽モデルの応答です。";

/** Stands in for the Gemini model with the ID `modelId`. */
export function fakeGemini(modelId: string) {
  return new MockLanguageModelV4({
    provider: "fake",
    modelId,
    doStream: async ({ prompt }) => ({
      stream: simulateReadableStream({ chunks: answer(prompt) }),
    }),
  });
}

function answer(prompt: Prompt): Part[] {
  const text = newUserText(prompt);
  const asksForTime = /what time|current time|何時|時刻/i.test(text);
  return [
    { type: "stream-start", warnings: [] },
    ...(asksForTime ? callTool("get_current_time") : say(GREETING + sum(text))),
    {
      type: "finish",
      finishReason: {
        unified: asksForTime ? "tool-calls" : "stop",
        raw: "STOP",
      },
      usage: {
        inputTokens: { total: 0, noCache: 0, cacheRead: 0, cacheWrite: 0 },
        outputTokens: { total: 0, text: 0, reasoning: 0 },
      },
    },
  ];
}

/** The text of the last message, or nothing when that message is the result of a tool. */
function newUserText(prompt: Prompt): string {
  const message = prompt.at(-1);
  if (message?.role !== "user") return "";
  return message.content
    .map((part) => (part.type === "text" ? part.text : ""))
    .join("");
}

/** The sum when the text adds two whole numbers: an answer that depends on the question. */
function sum(text: string): string {
  for (const [expression] of text.matchAll(/[\d+\-*/.,() ]+/g)) {
    const addition = expression.match(/^ *(\d+) *\+ *(\d+)[., ]*$/);
    if (addition) return String(Number(addition[1]) + Number(addition[2]));
  }
  return "";
}

function say(text: string): Part[] {
  const id = "0";
  return [
    { type: "text-start", id },
    { type: "text-delta", id, delta: text },
    { type: "text-end", id },
  ];
}

function callTool(toolName: string): Part[] {
  const id = crypto.randomUUID();
  return [
    { type: "tool-input-start", id, toolName },
    { type: "tool-input-delta", id, delta: "{}" },
    { type: "tool-input-end", id },
    { type: "tool-call", toolCallId: id, toolName, input: "{}" },
  ];
}
