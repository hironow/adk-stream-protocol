/** The server closes the connection in BIDI mode: the session with the model is over. */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { WebSocketChatTransport } from "@/lib/bidi/transport";
import type { UIMessageFromAISDKv6 } from "@/lib/utils";
import { useMockWebSocket } from "../helpers/mock-websocket";

const QUESTION: UIMessageFromAISDKv6 = { id: "1", role: "user", parts: [] };
const VERDICT: UIMessageFromAISDKv6 = { id: "2", role: "assistant", parts: [] };

describe("Lost connection", () => {
  const { getConnections } = useMockWebSocket();
  const onConnectionLost = vi.fn();
  let transport: WebSocketChatTransport;

  beforeEach(() => {
    onConnectionLost.mockClear();
    transport = new WebSocketChatTransport({ url: "ws://localhost:8000/live" });
    transport.onConnectionLost = onConnectionLost;
  });

  afterEach(() => {
    transport._close();
    vi.useRealTimers();
  });

  async function send(...messages: UIMessageFromAISDKv6[]) {
    const answer = await transport.sendMessages({
      trigger: "submit-message",
      chatId: "chat-1",
      messageId: undefined,
      messages,
      abortSignal: undefined,
    });
    await new Promise((resolve) => setTimeout(resolve));
    return answer;
  }

  it("is reported, also when the connection had more than one answer", async () => {
    // given
    await send(QUESTION);
    const [ws] = getConnections();
    ws.sendTextResponse("text-1", "Hello");
    await send(QUESTION);
    expect(onConnectionLost).not.toHaveBeenCalled();

    // when
    ws.simulateClose();

    // then
    expect(getConnections()).toHaveLength(1);
    expect(onConnectionLost).toHaveBeenCalledTimes(1);
  });

  it("is not reported when the page closes the connection", async () => {
    // given
    const answer = await send(QUESTION);

    // when
    await answer.cancel();

    // then
    expect(getConnections()[0].readyState).toBe(WebSocket.CLOSED);
    expect(onConnectionLost).not.toHaveBeenCalled();
  });

  it("is reported before a new one takes its place, and only once", async () => {
    // given
    await send(QUESTION);
    const [old] = getConnections();
    old.readyState = WebSocket.CLOSING;

    // when
    await send(QUESTION);

    // then
    expect(getConnections()).toHaveLength(2);
    expect(onConnectionLost).toHaveBeenCalledTimes(1);

    // when
    old.simulateClose();

    // then
    expect(onConnectionLost).toHaveBeenCalledTimes(1);
  });

  it("takes the time limit of its approval with it", async () => {
    // given: the connection is lost before the server ends the step
    await send(QUESTION);
    vi.useFakeTimers();
    const [ws] = getConnections();
    ws.sendToolApprovalRequest("approval-1", "call-1");
    ws.simulateClose();
    const sending = send(QUESTION);
    await vi.advanceTimersByTimeAsync(0);
    const answer = (await sending).getReader();

    // when
    await vi.advanceTimersByTimeAsync(60_000);

    // then
    getConnections()[1].sendTextStart("text-1");
    await expect(answer.read()).resolves.toMatchObject({
      value: { type: "text-start" },
    });
  });

  it.each([
    ["is closing", WebSocket.CLOSING],
    ["has closed", WebSocket.CLOSED],
  ])("takes no verdict for its calls to a new one when it %s", async (_, readyState) => {
    // given
    await send(QUESTION);
    getConnections()[0].readyState = readyState;

    // when
    const answer = await send(QUESTION, VERDICT);

    // then
    await expect(answer.getReader().read()).rejects.toThrow(
      "The connection was closed",
    );
    expect(getConnections()).toHaveLength(1);
    expect(getConnections()[0].sentMessages).toHaveLength(1);
  });
});
