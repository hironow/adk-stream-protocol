/**
 * The music tool in the page: the browser runs it as soon as the call comes, without an approval.
 *
 * @vitest-environment jsdom
 */

import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { http } from "msw";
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

const audio = {
  isReady: true,
  error: null as string | null,
  switchTrack: vi.fn(),
};
vi.mock("@/lib/audio-context", () => ({
  useAudio: () => ({
    voiceChannel: { reset: vi.fn(), sendChunk: vi.fn(), lastCompletion: null },
    bgmChannel: { currentTrack: 0, switchTrack: audio.switchTrack },
    isReady: audio.isReady,
    error: audio.error,
    needsUserActivation: false,
  }),
}));

const call: UIMessageChunkFromAISDKv6[] = [
  { type: "start", messageId: "answer-1" },
  { type: "tool-input-start", toolCallId: "call-1", toolName: "change_bgm" },
  {
    type: "tool-input-available",
    toolCallId: "call-1",
    toolName: "change_bgm",
    input: { track: 2 },
  },
];
const answer = (output: {
  success?: boolean;
  error?: string;
}): UIMessageChunkFromAISDKv6[] => [
  output.success === false
    ? {
        type: "tool-output-error",
        toolCallId: "call-1",
        errorText: String(output.error),
      }
    : { type: "tool-output-available", toolCallId: "call-1", output },
  { type: "text-start", id: "text-1" },
  { type: "text-delta", id: "text-1", delta: "Here is the music." },
  { type: "text-end", id: "text-1" },
  { type: "finish" },
];

const NOT_READY =
  "The audio of this page is not ready, so the music did not change.";

function askForTrack2() {
  fireEvent.change(screen.getByLabelText("Type your chat message"), {
    target: { value: "Play track 2" },
  });
  fireEvent.submit(screen.getByTestId("chat-form"));
}

describe("Music tool in the page", () => {
  const { getServer } = useMswServer();
  const { setDefaultHandler } = useMockWebSocket();

  beforeEach(() => {
    audio.isReady = true;
    audio.error = null;
    audio.switchTrack.mockClear();
  });

  /** A backend that goes on only when the page has sent the result of the tool. */
  function startLiveBackend() {
    const results: unknown[] = [];
    setDefaultHandler((ws) => {
      ws.onClientMessage((data) => {
        const event = JSON.parse(data);
        if (event.type === "message") {
          for (const chunk of call) ws.simulateServerMessage(chunk);
        }
        if (event.type === "tool_result") {
          results.push({ toolCallId: event.toolCallId, result: event.result });
          for (const chunk of answer(event.result)) {
            ws.simulateServerMessage(chunk);
          }
          ws.simulateDone();
        }
      });
    });
    return results;
  }

  it.each([
    { state: "loads", isReady: false, error: null, busy: "true" },
    { state: "is ready", isReady: true, error: null, busy: "false" },
    { state: "cannot load", isReady: false, error: "404", busy: "false" },
  ])("says whether the music still loads: it $state", ({
    isReady,
    error,
    busy,
  }) => {
    // given
    Object.assign(audio, { isReady, error });

    // when
    render(<Chat mode="adk-sse" />);

    // then
    expect(
      screen.getByRole("button", { name: "Background music track 1" }),
    ).toHaveAttribute("aria-busy", busy);
  });

  it("changes the music and tells the backend in BIDI mode", async () => {
    // given
    const results = startLiveBackend();
    render(<Chat mode="adk-bidi" />);

    // when
    askForTrack2();

    // then
    expect(await screen.findByText("Here is the music.")).toBeInTheDocument();
    expect(audio.switchTrack).toHaveBeenCalledOnce();
    expect(results).toEqual([
      {
        toolCallId: "call-1",
        result: { track: 2, message: "BGM changed to track 2" },
      },
    ]);
    expect(screen.getByTestId("tool-state")).toHaveTextContent("Completed");
  });

  it("tells the backend of the failure when the audio is not ready", async () => {
    // given
    audio.isReady = false;
    const results = startLiveBackend();
    render(<Chat mode="adk-bidi" />);

    // when
    askForTrack2();

    // then
    expect(await screen.findByText("Here is the music.")).toBeInTheDocument();
    expect(audio.switchTrack).not.toHaveBeenCalled();
    expect(results).toEqual([
      {
        toolCallId: "call-1",
        result: { success: false, error: NOT_READY },
      },
    ]);
    expect(screen.getByTestId("tool-state")).toHaveTextContent("Failed");
  });

  /** A backend that reports success at once, before it can know what the page did. */
  function startSseBackend() {
    const requests: Request[] = [];
    getServer().use(
      http.post("http://localhost:8000/stream", ({ request }) => {
        requests.push(request);
        return createSseStreamResponse([...call, ...answer({ success: true })]);
      }),
    );
    return requests;
  }

  it("changes the music in SSE mode, where the backend needs no result", async () => {
    // given
    const requests = startSseBackend();
    render(<Chat mode="adk-sse" />);

    // when
    askForTrack2();

    // then
    expect(await screen.findByText("Here is the music.")).toBeInTheDocument();
    expect(audio.switchTrack).toHaveBeenCalledOnce();
    expect(requests).toHaveLength(1);
    expect(screen.getByTestId("tool-state")).toHaveTextContent("Completed");
  });

  it("shows the failure in SSE mode when the audio is not ready, and hands it on", async () => {
    // given
    audio.isReady = false;
    startSseBackend();
    const handOn = vi.fn();
    render(<Chat mode="adk-sse" onMessagesChange={handOn} />);

    // when
    askForTrack2();

    // then
    expect(await screen.findByText("Here is the music.")).toBeInTheDocument();
    expect(audio.switchTrack).not.toHaveBeenCalled();
    expect(screen.getByTestId("tool-state")).toHaveTextContent("Failed");
    expect(screen.getByText(NOT_READY)).toBeInTheDocument();
    expect(handOn.mock.lastCall?.[0].at(-1).parts).toContainEqual(
      expect.objectContaining({
        toolCallId: "call-1",
        state: "output-error",
        errorText: NOT_READY,
      }),
    );
  });

  it.each([
    "adk-sse",
    "adk-bidi",
  ] as const)("leaves the music alone when it shows an older chat (%s)", async (mode) => {
    // given
    const messages = [
      {
        id: "answer-1",
        role: "assistant",
        parts: [
          {
            type: "tool-change_bgm",
            toolCallId: "call-1",
            state: "output-available",
            input: { track: 2 },
            output: { track: 2 },
          },
        ],
      },
    ] as UIMessageFromAISDKv6[];

    // when
    render(<Chat mode={mode} initialMessages={messages} />);

    // then
    await waitFor(() => {
      expect(screen.getByTestId("tool-name")).toHaveTextContent("change_bgm");
    });
    expect(audio.switchTrack).not.toHaveBeenCalled();
  });
});
