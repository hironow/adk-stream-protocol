/** The user stops an answer in BIDI mode: the AI SDK cancels the stream that the transport gave it. */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { WebSocketChatTransport } from "@/lib/bidi/transport";
import {
  type BidiMockWebSocket,
  useMockWebSocket,
} from "../helpers/mock-websocket";

describe("Cancel of an answer", () => {
  const { getConnections } = useMockWebSocket();
  let transport: WebSocketChatTransport;

  beforeEach(() => {
    vi.useFakeTimers();
    transport = new WebSocketChatTransport({ url: "ws://localhost:8000/live" });
  });

  afterEach(() => {
    transport._close();
    vi.useRealTimers();
  });

  /** Sends a message of the user, and gives the stream of its answer. */
  async function ask() {
    const answer = await transport.sendMessages({
      trigger: "submit-message",
      chatId: "chat-1",
      messageId: undefined,
      messages: [{ id: "msg-1", role: "user", parts: [] }],
      abortSignal: undefined,
    });
    await vi.advanceTimersByTimeAsync(0);
    return answer;
  }

  const sent = (ws: BidiMockWebSocket, type: string) =>
    ws.sentMessages.filter((data) => JSON.parse(data).type === type);

  it("closes the connection, and the next message opens a new one", async () => {
    // given
    const answer = await ask();

    // when
    await answer.cancel();

    // then
    const [stopped] = getConnections();
    expect(stopped.readyState).toBe(WebSocket.CLOSED);

    // when
    await ask();

    // then
    const [, next] = getConnections();
    expect(sent(stopped, "message")).toHaveLength(1);
    expect(sent(next, "message")).toHaveLength(1);
  });

  it("does not let the timeout of an approval end a later answer", async () => {
    // given
    const answer = await ask();
    const [ws] = getConnections();
    ws.sendToolApprovalRequest("approval-1", "call-1");

    // when
    await answer.cancel();
    const next = (await ask()).getReader();
    await vi.advanceTimersByTimeAsync(60_000);

    // then
    getConnections()[1].sendTextStart("text-1");
    await expect(next.read()).resolves.toMatchObject({
      value: { type: "text-start" },
    });
  });

  it("keeps the ping of the new connection when the old one closes late", async () => {
    // given: the network takes its time to close
    const answer = await ask();
    const [stopped] = getConnections();
    vi.spyOn(stopped, "close").mockImplementation(() => {
      stopped.readyState = WebSocket.CLOSING;
    });
    await answer.cancel();
    await ask();

    // when
    stopped.simulateClose();
    await vi.advanceTimersByTimeAsync(10_000);

    // then
    expect(sent(getConnections()[1], "ping").length).toBeGreaterThan(1);
  });
});
