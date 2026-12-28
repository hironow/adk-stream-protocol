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

const bgmChannel = {
  state: "ready",
  currentTrack: 0,
  switchTrack: vi.fn(),
};
vi.mock("@/lib/audio-context", () => ({
  useAudio: () => ({
    voiceChannel: { reset: vi.fn(), sendChunk: vi.fn(), lastCompletion: null },
    bgmChannel: { ...bgmChannel },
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

const NOT_LOADED = "The music of this page could not load, so no track plays.";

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
    bgmChannel.state = "ready";
    bgmChannel.switchTrack.mockClear();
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
    { state: "loading", busy: "true" },
    { state: "ready", busy: "false" },
    { state: "failed", busy: "false" },
  ])("says whether the music still loads: $state", ({ state, busy }) => {
    // given
    bgmChannel.state = state;

    // when
    render(<Chat mode="adk-sse" />);

    // then
    expect(
      screen.getByRole("button", { name: "Background music track 1" }),
    ).toHaveAttribute("aria-busy", busy);
  });

  it.each([
    { state: "ready", message: "BGM changed to track 2" },
    {
      state: "loading",
      message: "Track 2 plays as soon as the music has loaded",
    },
  ])("changes the music and tells the backend in BIDI mode ($state)", async ({
    state,
    message,
  }) => {
    // given
    bgmChannel.state = state;
    const results = startLiveBackend();
    render(<Chat mode="adk-bidi" />);

    // when
    askForTrack2();

    // then
    expect(await screen.findByText("Here is the music.")).toBeInTheDocument();
    expect(bgmChannel.switchTrack.mock.calls).toEqual([[1]]);
    expect(results).toEqual([
      { toolCallId: "call-1", result: { track: 2, message } },
    ]);
    expect(screen.getByTestId("tool-state")).toHaveTextContent("Completed");
  });

  it("tells the backend of the failure when the music could not load", async () => {
    // given
    bgmChannel.state = "failed";
    const results = startLiveBackend();
    render(<Chat mode="adk-bidi" />);

    // when
    askForTrack2();

    // then
    expect(await screen.findByText("Here is the music.")).toBeInTheDocument();
    expect(bgmChannel.switchTrack).not.toHaveBeenCalled();
    expect(results).toEqual([
      {
        toolCallId: "call-1",
        result: { success: false, error: NOT_LOADED },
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

  it.each([
    "ready",
    "loading",
  ])("changes the music in SSE mode, where the backend needs no result (%s)", async (state) => {
    // given
    bgmChannel.state = state;
    const requests = startSseBackend();
    render(<Chat mode="adk-sse" />);

    // when
    askForTrack2();

    // then
    expect(await screen.findByText("Here is the music.")).toBeInTheDocument();
    expect(bgmChannel.switchTrack.mock.calls).toEqual([[1]]);
    expect(requests).toHaveLength(1);
    expect(screen.getByTestId("tool-state")).toHaveTextContent("Completed");
  });

  it("shows the failure in SSE mode when the music could not load, and hands it on", async () => {
    // given
    bgmChannel.state = "failed";
    startSseBackend();
    const handOn = vi.fn();
    render(<Chat mode="adk-sse" onMessagesChange={handOn} />);

    // when
    askForTrack2();

    // then
    expect(await screen.findByText("Here is the music.")).toBeInTheDocument();
    expect(bgmChannel.switchTrack).not.toHaveBeenCalled();
    expect(screen.getByTestId("tool-state")).toHaveTextContent("Failed");
    expect(screen.getByText(NOT_LOADED)).toBeInTheDocument();
    expect(handOn.mock.lastCall?.[0].at(-1).parts).toContainEqual(
      expect.objectContaining({
        toolCallId: "call-1",
        state: "output-error",
        errorText: NOT_LOADED,
      }),
    );
  });

  it("plays the last track when one answer asks for two", async () => {
    // given
    const back = call.slice(1).map((chunk) => ({
      ...chunk,
      toolCallId: "call-2",
      ...("input" in chunk && { input: { track: 1 } }),
    })) as UIMessageChunkFromAISDKv6[];
    getServer().use(
      http.post("http://localhost:8000/stream", () =>
        createSseStreamResponse([
          ...call,
          ...back,
          { type: "tool-output-available", toolCallId: "call-2", output: {} },
          ...answer({ success: true }),
        ]),
      ),
    );
    render(<Chat mode="adk-sse" />);

    // when
    askForTrack2();

    // then
    expect(await screen.findByText("Here is the music.")).toBeInTheDocument();
    expect(bgmChannel.switchTrack.mock.calls).toEqual([[1], [0]]);
  });

  it("shows the failure when the music cannot load after the change", async () => {
    // given
    bgmChannel.state = "loading";
    startSseBackend();
    const { rerender } = render(<Chat mode="adk-sse" />);
    askForTrack2();
    expect(await screen.findByText("Here is the music.")).toBeInTheDocument();
    expect(screen.getByTestId("tool-state")).toHaveTextContent("Completed");

    // when
    bgmChannel.state = "failed";
    rerender(<Chat mode="adk-sse" />);

    // then
    expect(screen.getByTestId("tool-state")).toHaveTextContent("Failed");
    expect(screen.getByText(NOT_LOADED)).toBeInTheDocument();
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
    expect(bgmChannel.switchTrack).not.toHaveBeenCalled();
  });
});
