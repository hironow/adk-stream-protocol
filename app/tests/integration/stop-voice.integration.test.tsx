/**
 * The user stops the voice of an answer (BIDI mode).
 *
 * @vitest-environment jsdom
 */

import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { Chat } from "@/components/chat";
import { useMockWebSocket } from "@/lib/tests/helpers";

const voice = vi.hoisted(() => ({
  isPlaying: false,
  chunkCount: 0,
  sendChunk: vi.fn(),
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

describe("Stop the voice", () => {
  const { setDefaultHandler } = useMockWebSocket();

  beforeEach(() => {
    voice.chunkCount = 0;
    voice.reset.mockClear();
    voice.sendChunk.mockClear();
  });

  function sendMessage() {
    const input = screen.getByLabelText("Type your chat message");
    fireEvent.change(input, { target: { value: "Hi" } });
    fireEvent.submit(screen.getByTestId("chat-form"));
    return input;
  }

  /** A chat whose answer has ended */
  async function renderEndedAnswer() {
    setDefaultHandler((ws) => {
      ws.onClientMessage((data) => {
        if (JSON.parse(data).type !== "message") return;
        ws.sendTextResponse("text-1", "Hello.");
      });
    });
    render(<Chat mode="adk-bidi" />);
    const input = sendMessage();
    await screen.findByText("Hello.");
    await waitFor(() => expect(input).toBeEnabled());
    voice.reset.mockClear();
  }

  it("stops at ESC when the voice of an ended answer is not over", async () => {
    // given: the player has the sound, but has not said yet that it plays
    voice.chunkCount = 1;
    await renderEndedAnswer();

    // when
    fireEvent.keyDown(window, { key: "Escape" });

    // then
    expect(voice.reset).toHaveBeenCalledTimes(1);
    expect(screen.getByText("Interrupted")).toBeInTheDocument();
  });

  it("leaves an ended answer without a voice alone at ESC", async () => {
    // given
    await renderEndedAnswer();

    // when
    fireEvent.keyDown(window, { key: "Escape" });

    // then
    expect(voice.reset).not.toHaveBeenCalled();
    expect(screen.queryByText("Interrupted")).toBeNull();
  });

  it("stops when the chat goes away during an answer, and stays silent", async () => {
    // given
    let sendSound = () => {};
    setDefaultHandler((ws) => {
      sendSound = () =>
        ws.simulateServerMessage({
          type: "data-pcm",
          data: { content: btoa("sound!") },
        });
      ws.onClientMessage((data) => {
        if (JSON.parse(data).type === "message") sendSound();
      });
    });
    const { unmount } = render(<Chat mode="adk-bidi" />);
    sendMessage();
    await waitFor(() => expect(voice.sendChunk).toHaveBeenCalledTimes(1));
    voice.reset.mockClear();

    // when
    unmount();
    sendSound();

    // then
    expect(voice.reset).toHaveBeenCalledTimes(1);
    expect(voice.sendChunk).toHaveBeenCalledTimes(1);
  });
});
