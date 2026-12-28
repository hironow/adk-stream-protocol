/**
 * Integration Test: /api/chat (Gemini Direct mode)
 *
 * Runs the route handler with the real AI SDK, and with the real Google provider or the fake model.
 * MSW answers every request, so nothing leaves this machine.
 */

import { inspect } from "node:util";
import { HttpResponse, http } from "msw";
import { setupServer } from "msw/node";
import {
  afterAll,
  afterEach,
  beforeAll,
  beforeEach,
  describe,
  expect,
  it,
  vi,
} from "vitest";
import { POST } from "../../api/chat/route";

const INTERNAL_FILE = "http://127.0.0.1/internal.png";

let geminiRequests: any[] = [];
let geminiFails = false;
let internalRequests = 0;

const server = setupServer(
  http.post(
    "https://generativelanguage.googleapis.com/*",
    async ({ request }) => {
      geminiRequests.push(await request.json());
      if (geminiFails) {
        return HttpResponse.json(
          { error: { code: 400, message: "bad request", status: "INVALID" } },
          { status: 400 },
        );
      }
      const answer = {
        candidates: [
          {
            content: { role: "model", parts: [{ text: "Hello from Gemini" }] },
            finishReason: "STOP",
          },
        ],
      };
      return new HttpResponse(`data: ${JSON.stringify(answer)}\n\n`, {
        headers: { "Content-Type": "text/event-stream" },
      });
    },
  ),
  http.get(INTERNAL_FILE, () => {
    internalRequests++;
    return new HttpResponse("internal", {
      headers: { "Content-Type": "image/png" },
    });
  }),
);

/** Everything that the route writes to the console of the server from now on. */
function recordConsole(): () => string {
  const lines: unknown[][] = [];
  for (const level of ["log", "warn", "error"] as const) {
    vi.spyOn(console, level).mockImplementation((...line) => {
      lines.push(line);
    });
  }
  return () => inspect(lines, { depth: null, maxStringLength: null });
}

function post(parts: object[], signal?: AbortSignal): Promise<Response> {
  return POST(
    new Request("http://localhost/api/chat", {
      method: "POST",
      signal,
      body: JSON.stringify({ messages: [{ id: "1", role: "user", parts }] }),
    }),
  );
}

async function chat(parts: object[]): Promise<string> {
  return (await post(parts)).text();
}

describe("/api/chat", () => {
  beforeAll(() => {
    vi.stubEnv("GOOGLE_GENERATIVE_AI_API_KEY", "not-a-real-key");
    server.listen({ onUnhandledRequest: "error" });
  });

  beforeEach(() => {
    geminiRequests = [];
    geminiFails = false;
    internalRequests = 0;
    vi.stubEnv("LOG_CONVERSATION_CONTENT", undefined);
    vi.stubEnv("ADK_MODEL_PROVIDER", "gemini");
  });

  afterEach(() => {
    vi.restoreAllMocks();
    server.resetHandlers();
  });

  afterAll(() => {
    server.close();
    vi.unstubAllEnvs();
  });

  it("streams the answer of Gemini", async () => {
    // when
    const stream = await chat([{ type: "text", text: "Hi" }]);

    // then
    expect(stream).toContain("Hello from Gemini");
    expect(geminiRequests).toHaveLength(1);
    expect(geminiRequests[0].systemInstruction.parts[0].text).toContain(
      "get_current_time",
    );
  });

  it("ends the request to Gemini when the page stops the answer", async () => {
    // given: Gemini has begun, and goes on
    const page = new AbortController();
    let toGemini: AbortSignal | undefined;
    server.use(
      http.post("https://generativelanguage.googleapis.com/*", (request) => {
        toGemini = request.request.signal;
        const begun = {
          candidates: [
            { content: { role: "model", parts: [{ text: "One" }] } },
          ],
        };
        const answer = new ReadableStream({
          start: (controller) =>
            controller.enqueue(`data: ${JSON.stringify(begun)}\n\n`),
        }).pipeThrough(new TextEncoderStream());
        return new HttpResponse(answer, {
          headers: { "Content-Type": "text/event-stream" },
        });
      }),
    );
    const response = await post([{ type: "text", text: "Hi" }], page.signal);
    const answer = response
      .body!.pipeThrough(new TextDecoderStream())
      .getReader();
    while (!(await answer.read()).value?.includes("One"));
    expect(toGemini?.aborted).toBe(false);

    // when
    page.abort();

    // then
    await vi.waitFor(() => expect(toGemini?.aborted).toBe(true));
  });

  it.each([
    undefined,
    "",
    "x",
  ])("calls no model when the setting is %j", async (provider) => {
    // given
    vi.stubEnv("ADK_MODEL_PROVIDER", provider);

    // when
    const response = await post([{ type: "text", text: "Hi" }]);

    // then
    expect(response.status).toBe(500);
    expect(await response.text()).toContain("ADK_MODEL_PROVIDER");
    expect(geminiRequests).toHaveLength(0);
  });

  it.each([
    "fake",
    "ollama",
  ])("answers without Gemini when the setting is %s", async (provider) => {
    // given
    vi.stubEnv("ADK_MODEL_PROVIDER", provider);

    // when
    const stream = await chat([{ type: "text", text: "What is 2+2?" }]);

    // then
    expect(stream).toContain('"delta":"偽モデルの応答です。4"');
    expect(stream).toContain('"finishReason":"stop"');
    expect(geminiRequests).toHaveLength(0);
  });

  it.each([
    "1.5+2",
    "2+3.5",
    "-2+3",
    "1+2+3",
    "1 + 2 + 3",
    "1+2  + 3",
    "1+2-3",
    "1,000+2",
  ])("gives no wrong sum for %s", async (question) => {
    // given
    vi.stubEnv("ADK_MODEL_PROVIDER", "fake");

    // when
    const stream = await chat([{ type: "text", text: question }]);

    // then
    expect(stream).toContain('"delta":"偽モデルの応答です。"');
  });

  it("says one word after the other when the user asks the fake model for it", async () => {
    // given
    vi.stubEnv("ADK_MODEL_PROVIDER", "fake");

    // when
    const response = await post([{ type: "text", text: "ゆっくり数えて" }]);
    const reader = response.body!.pipeThrough(new TextDecoderStream());
    let stream = "";
    for await (const text of reader) {
      stream += text;
      if (stream.includes('"delta"')) break;
    }

    // then
    expect(stream).toContain('"delta":"1 "');
    expect(stream).not.toContain('"delta":"2 "');
  });

  it("runs the tool that the fake model calls", async () => {
    // given
    vi.stubEnv("ADK_MODEL_PROVIDER", "fake");

    // when
    const stream = await chat([{ type: "text", text: "What time is it?" }]);

    // then
    expect(stream).toContain('"toolName":"get_current_time"');
    expect(stream).toContain('"output":{"datetime":');
    expect(stream).toContain('"finishReason":"tool-calls"');
  });

  it.each([
    "gemini",
    "fake",
  ])("does not fetch an internal address that a message names (%s)", async (provider) => {
    // given
    vi.stubEnv("ADK_MODEL_PROVIDER", provider);

    // when
    const stream = await chat([
      { type: "text", text: "What is in this picture?" },
      { type: "file", mediaType: "image/png", url: INTERNAL_FILE },
    ]);

    // then
    expect(internalRequests).toBe(0);
    expect(geminiRequests).toHaveLength(0);
    expect(stream).toContain('"type":"error"');
  });

  it.each([
    false,
    true,
  ])("keeps the message out of the log (Gemini fails: %s)", async (fails) => {
    // given
    geminiFails = fails;
    const written = recordConsole();

    // when
    const stream = await chat([{ type: "text", text: "I live in Kyoto" }]);

    // then
    expect(stream).toContain(fails ? '"type":"error"' : "Hello from Gemini");
    expect(JSON.stringify(geminiRequests)).toContain("Kyoto");
    expect(written()).not.toContain("Kyoto");
    expect(written().includes("AI_APICallError 400")).toBe(fails);
  });

  it("keeps a message that it cannot read out of the log", async () => {
    // given
    const written = recordConsole();

    // when
    const response = await POST(
      new Request("http://localhost/api/chat", {
        method: "POST",
        body: JSON.stringify({ messages: "I live in Kyoto" }),
      }),
    );

    // then
    expect(response.status).toBe(400);
    expect(written()).toContain("Invalid messages");
    expect(written()).not.toContain("Kyoto");
  });

  it("logs the message when the setting asks for it", async () => {
    // given
    vi.stubEnv("LOG_CONVERSATION_CONTENT", "true");
    const written = recordConsole();

    // when
    await chat([{ type: "text", text: "I live in Kyoto" }]);

    // then
    expect(written()).toContain("Kyoto");
  });
});
