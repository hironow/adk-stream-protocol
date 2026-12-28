import { google } from "@ai-sdk/google";
import {
  APICallError,
  convertToModelMessages,
  createUIMessageStreamResponse,
  type LanguageModel,
  streamText,
  tool,
  toUIMessageStream,
} from "ai";
import { z } from "zod";
import { fakeGemini } from "@/fake/gemini";
import type { UIMessageFromAISDKv6 } from "@/lib/utils";

/** Logs a part of a conversation, and only when the setting asks for it. */
function logContent(label: string, content: unknown) {
  if (process.env.LOG_CONVERSATION_CONTENT?.toLowerCase() !== "true") return;
  console.log(`[Gemini Direct] ${label}:`, content);
}

/** Logs an error by its name and status: an API error also holds the request with the messages. */
function logError(error: unknown) {
  const name = error instanceof Error ? error.name : typeof error;
  const status = APICallError.isInstance(error) ? error.statusCode : "";
  console.error(`[Gemini Direct] ${name} ${status}`);
  logContent("Error", error);
}

/**
 * The model that ADK_MODEL_PROVIDER names, as for the ADK backend.
 * There is no default: nothing calls the paid API, or talks to the fake, by accident.
 */
function chooseModel(): LanguageModel | undefined {
  const model = "gemini-3-flash-preview"; // Gemini 3 Flash Preview for generateContent API
  switch (process.env.ADK_MODEL_PROVIDER) {
    case "gemini":
      return google(model);
    case "fake":
    case "ollama": // It is for ADK SSE mode only, and ADK BIDI mode uses the fake then, too
      return fakeGemini(model);
  }
}

export async function POST(req: Request) {
  const model = chooseModel();
  if (!model) {
    const error =
      "Set ADK_MODEL_PROVIDER in .env.local: fake (in memory, no cost) or gemini (calls the paid API)";
    console.error(`[Gemini Direct] ${error}`);
    return Response.json({ error }, { status: 500 });
  }

  const body = await req.json();
  logContent("Received request body", JSON.stringify(body, null, 2));

  const { messages }: { messages: UIMessageFromAISDKv6[] } = body;

  if (!messages || !Array.isArray(messages)) {
    console.error("[Gemini Direct] Invalid messages:", typeof messages);
    return new Response(JSON.stringify({ error: "Invalid messages format" }), {
      status: 400,
      headers: { "Content-Type": "application/json" },
    });
  }

  console.log("[Gemini Direct] Processing", messages.length, "messages");

  // Log messages for debugging
  messages.forEach((msg, idx) => {
    console.log(`[Gemini Direct] Message ${idx}:`, {
      role: msg.role,
      parts: msg.parts?.map((p) => ({
        type: p.type,
        length: "text" in p ? p.text?.length : undefined,
      })),
    });
  });

  const getCurrentTimeTool = tool({
    description: "Get the current time in a specified timezone (default: UTC)",
    inputSchema: z.object({
      timezone: z
        .string()
        .optional()
        .describe(
          "Timezone name (e.g., 'America/New_York', 'Asia/Tokyo', 'UTC'). Defaults to UTC if not specified.",
        ),
    }),
    execute: async ({ timezone }) => {
      const tz = timezone || "UTC";
      const now = new Date();
      const result = {
        datetime: now.toISOString(),
        timezone: tz,
        formatted: now.toLocaleString("en-US", { timeZone: tz }),
      };
      console.log("[Gemini Direct] Tool call: get_current_time");
      logContent("Tool result", result);
      return result;
    },
  });

  // convertToModelMessages handles the parts of a UI message directly.
  // It supports text, file, tool (debug only), and other part types.
  const result = streamText({
    model,
    messages: await convertToModelMessages(messages),
    tools: {
      get_current_time: getCurrentTimeTool,
    },
    abortSignal: req.signal, // The page stops the answer, or goes away
    onError: ({ error }) => logError(error),
    instructions:
      "You are a helpful AI assistant. you can use the get_current_time tool to provide the current time in various timezones.",
  });

  return createUIMessageStreamResponse({
    stream: toUIMessageStream({ stream: result.stream }),
  });
}
