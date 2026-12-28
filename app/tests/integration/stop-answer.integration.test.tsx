/**
 * The user stops an answer with ESC.
 *
 * @vitest-environment jsdom
 */

import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { Chat } from "@/components/chat";
import {
  createSseStreamResponse,
  useMockWebSocket,
  useMswServer,
} from "@/lib/tests/helpers";
import type {
  UIMessageChunkFromAISDKv6,
  UIMessageFromAISDKv6,
} from "@/lib/utils";

const voice = vi.hoisted(() => ({
  chunkCount: 0,
  reset: vi.fn(),
  lastCompletion: null,
}));

vi.mock("@/lib/audio-context", () => ({
  useAudio: () => ({
    voiceChannel: voice,
    bgmChannel: { state: "ready", currentTrack: 0, switchTrack: vi.fn() },
    needsUserActivation: false,
  }),
}));

const call = (toolCallId: string): UIMessageChunkFromAISDKv6[] => [
  { type: "tool-input-start", toolCallId, toolName: "get_weather" },
  {
    type: "tool-input-available",
    toolCallId,
    toolName: "get_weather",
    input: {},
  },
];
/** After its end the page would send the first result by itself: no text follows it */
const BEGUN_ANSWER: UIMessageChunkFromAISDKv6[] = [
  { type: "start", messageId: "answer-1" },
  ...call("call-1"),
  { type: "tool-output-available", toolCallId: "call-1", output: "Cloudy" },
  ...call("call-2"),
];
const NEXT_ANSWER: UIMessageChunkFromAISDKv6[] = [
  { type: "start", messageId: "answer-2" },
  { type: "text-start", id: "text-1" },
  { type: "text-delta", id: "text-1", delta: "Here I am." },
  { type: "text-end", id: "text-1" },
  { type: "finish" },
];

function sendMessage(text: string) {
  const input = screen.getByLabelText("Type your chat message");
  fireEvent.change(input, { target: { value: text } });
  fireEvent.submit(screen.getByTestId("chat-form"));
}

const pressEscape = () => fireEvent.keyDown(window, { key: "Escape" });

const callStates = () =>
  screen.getAllByTestId("tool-state").map((state) => state.textContent);

describe.each([
  "adk-bidi",
  "adk-sse",
  "gemini",
] as const)("Stop an answer in %s", (mode) => {
  const { getServer } = useMswServer();
  const { setDefaultHandler, getConnections } = useMockWebSocket();
  /** The messages of each request */
  let requests: UIMessageFromAISDKv6[][];
  /** Whether the page has ended the request of the first answer */
  let isStopped: () => boolean;

  beforeEach(() => {
    voice.chunkCount = 0;
    voice.reset.mockClear();
    requests = [];
    setDefaultHandler((ws) => {
      ws.onClientMessage((data) => {
        const event = JSON.parse(data);
        if (event.type !== "message") return;
        requests.push(event.messages);
        const isFirst = requests.length === 1;
        const chunks = isFirst ? BEGUN_ANSWER : NEXT_ANSWER;
        for (const chunk of chunks) ws.simulateServerMessage(chunk);
        if (!isFirst) ws.simulateDone();
      });
      isStopped = () => getConnections()[0].readyState === WebSocket.CLOSED;
    });
    getServer().use(
      http.post(
        mode === "gemini" ? "*/api/chat" : "http://localhost:8000/stream",
        async ({ request }) => {
          const body = (await request.json()) as {
            messages: UIMessageFromAISDKv6[];
          };
          requests.push(body.messages);
          if (requests.length > 1) return createSseStreamResponse(NEXT_ANSWER);
          isStopped = () => request.signal.aborted;
          const begun = BEGUN_ANSWER.map(
            (chunk) => `data: ${JSON.stringify(chunk)}\n\n`,
          ).join("");
          const answer = new ReadableStream({
            start: (controller) => controller.enqueue(begun),
          });
          return new HttpResponse(answer.pipeThrough(new TextEncoderStream()), {
            headers: { "Content-Type": "text/event-stream" },
          });
        },
      ),
    );
  });

  async function startAnswer() {
    const onStreamingChange = vi.fn();
    render(<Chat mode={mode} onStreamingChange={onStreamingChange} />);
    sendMessage("Weather?");
    await waitFor(() =>
      expect(callStates()).toEqual(["Completed", "Executing..."]),
    );
    // The page draws the calls a moment before it listens for ESC
    await waitFor(() =>
      expect(onStreamingChange).toHaveBeenLastCalledWith(true),
    );
    voice.reset.mockClear();
  }

  it("ends the request and the open call, and sends nothing by itself", async () => {
    // given
    await startAnswer();
    expect(isStopped()).toBe(false);

    // when
    pressEscape();

    // then
    expect(screen.getByText("Interrupted")).toBeInTheDocument();
    await waitFor(() => expect(isStopped()).toBe(true));
    await waitFor(() => expect(callStates()).toEqual(["Completed", "Failed"]));
    expect(screen.getByText(/^The answer was stopped before/)).toBeVisible();
    expect(screen.getByLabelText("Type your chat message")).toBeEnabled();
    await new Promise((resolve) => setTimeout(resolve, 100));
    expect(requests).toHaveLength(1);
  });

  it("answers the next message, and tells what became of the call", async () => {
    // given
    await startAnswer();
    pressEscape();
    await waitFor(() => expect(callStates()).toEqual(["Completed", "Failed"]));

    // when
    sendMessage("Are you there?");

    // then
    expect(await screen.findByText("Here I am.")).toBeVisible();
    const [, stopped] = requests[1];
    expect(stopped.parts).toContainEqual(
      expect.objectContaining({
        toolCallId: "call-2",
        state: "output-error",
        errorText: expect.stringContaining("may have run"),
      }),
    );
  });
});

describe("ESC after the end of an answer", () => {
  const { setDefaultHandler, getConnections } = useMockWebSocket();

  it("ends the voice, but keeps a call that waits for approval", async () => {
    // given
    voice.chunkCount = 0;
    setDefaultHandler((ws) => {
      ws.onClientMessage((data) => {
        if (JSON.parse(data).type !== "message") return;
        ws.sendToolWithApproval("call-1", "process_payment", {}, "approval-1", {
          done: false,
        });
        ws.simulateServerMessage({ type: "finish-step" });
      });
    });
    const { rerender } = render(<Chat mode="adk-bidi" />);
    sendMessage("Pay");
    await screen.findByTestId("tool-approve-button");
    const input = screen.getByLabelText("Type your chat message");
    await waitFor(() => expect(input).toBeEnabled());
    voice.chunkCount = 1;
    rerender(<Chat mode="adk-bidi" />);
    voice.reset.mockClear();

    // when
    pressEscape();
    await new Promise((resolve) => setTimeout(resolve, 100));

    // then
    expect(voice.reset).toHaveBeenCalledTimes(1);
    expect(getConnections()[0].readyState).toBe(WebSocket.OPEN);
    expect(screen.getByTestId("tool-approve-button")).toBeVisible();
  });
});
