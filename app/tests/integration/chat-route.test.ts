/**
 * Integration Test: /api/chat (Gemini Direct mode)
 *
 * Runs the route handler with the real AI SDK and the real Google provider.
 * MSW answers every request, so nothing leaves this machine.
 */

import { HttpResponse, http } from "msw";
import { setupServer } from "msw/node";
import {
  afterAll,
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
let internalRequests = 0;

const server = setupServer(
  http.post(
    "https://generativelanguage.googleapis.com/*",
    async ({ request }) => {
      geminiRequests.push(await request.json());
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

async function chat(parts: object[]): Promise<string> {
  const response = await POST(
    new Request("http://localhost/api/chat", {
      method: "POST",
      body: JSON.stringify({ messages: [{ id: "1", role: "user", parts }] }),
    }),
  );
  return response.text();
}

describe("/api/chat", () => {
  beforeAll(() => {
    vi.stubEnv("GOOGLE_GENERATIVE_AI_API_KEY", "not-a-real-key");
    server.listen({ onUnhandledRequest: "error" });
  });

  beforeEach(() => {
    geminiRequests = [];
    internalRequests = 0;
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

  it("does not fetch an internal address that a message names", async () => {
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
});
