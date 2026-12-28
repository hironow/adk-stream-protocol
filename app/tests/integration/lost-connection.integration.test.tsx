/**
 * A BIDI connection ends before its calls: the server closes it, because the session with the model
 * is over, or the answer fails.
 *
 * @vitest-environment jsdom
 */

import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { Chat } from "@/components/chat";
import { type BidiMockWebSocket, useMockWebSocket } from "@/lib/tests/helpers";
import type { UIMessageFromAISDKv6 } from "@/lib/utils";

vi.mock("@/lib/audio-context", () => ({
  useAudio: () => ({
    voiceChannel: { chunkCount: 0, reset: vi.fn(), lastCompletion: null },
    bgmChannel: { state: "ready", currentTrack: 0, switchTrack: vi.fn() },
    needsUserActivation: false,
  }),
}));

function sendMessage(text: string) {
  const input = screen.getByLabelText("Type your chat message");
  fireEvent.change(input, { target: { value: text } });
  fireEvent.submit(screen.getByTestId("chat-form"));
}

const wait = () => new Promise((resolve) => setTimeout(resolve, 100));

describe("Lost connection while a call waits for approval", () => {
  const { setDefaultHandler, getConnections } = useMockWebSocket();
  /** The messages of each request */
  let requests: UIMessageFromAISDKv6[][];
  let toolName: string;

  beforeEach(() => {
    requests = [];
    setDefaultHandler((ws) => {
      ws.onClientMessage((data) => {
        const event = JSON.parse(data);
        if (event.type !== "message") return;
        requests.push(event.messages);
        if (requests.length === 1) {
          ws.sendToolWithApproval("call-1", toolName, {}, "approval-1", {
            done: false,
          });
          ws.simulateServerMessage({ type: "finish-step" });
        } else {
          ws.sendTextResponse("text-1", "Here I am.");
        }
      });
    });
  });

  async function askForCall(name: string) {
    toolName = name;
    render(<Chat mode="adk-bidi" />);
    sendMessage("Go");
    const approve = await screen.findByTestId("tool-approve-button");
    const input = screen.getByLabelText("Type your chat message");
    await waitFor(() => expect(input).toBeEnabled());
    return approve;
  }

  it("ends the call, and answers the next message over a new connection", async () => {
    // given
    await askForCall("process_payment");

    // when
    getConnections()[0].simulateClose();

    // then
    expect(
      await screen.findByText(
        "The connection was closed before you approved this, so it did not run. Ask again if you still need it.",
      ),
    ).toBeVisible();
    expect(screen.getByTestId("tool-state")).toHaveTextContent("Failed");
    expect(screen.queryByTestId("tool-approve-button")).toBeNull();
    await wait();
    expect(requests).toHaveLength(1);

    // when
    sendMessage("Are you there?");

    // then
    expect(await screen.findByText("Here I am.")).toBeVisible();
    expect(getConnections()).toHaveLength(2);
    expect(requests[1][1].parts).toContainEqual(
      expect.objectContaining({ toolCallId: "call-1", state: "output-error" }),
    );
  });

  it.each([
    ["has closed", "before"],
    ["is closing", "after"],
  ])("keeps a location from the next connection when the old one %s", async (_, end) => {
    // given: the browser takes its time to find the location
    let find: PositionCallback = () => {};
    vi.stubGlobal("navigator", {
      ...window.navigator,
      geolocation: {
        getCurrentPosition: (found: PositionCallback) => {
          find = found;
        },
      },
    });
    fireEvent.click(await askForCall("get_location"));
    const [ws] = getConnections();
    const closeAndShow = async () => {
      ws.simulateClose();
      await screen.findByText(/^The connection was closed before a result/);
    };
    ws.readyState = WebSocket.CLOSING;
    if (end === "before") await closeAndShow();

    // when
    find({
      coords: { latitude: 35, longitude: 139, accuracy: 1 },
      timestamp: 0,
    } as GeolocationPosition);
    await wait();
    if (end === "after") await closeAndShow();

    // then
    expect(screen.getByTestId("tool-state")).toHaveTextContent("Failed");
    expect(requests).toHaveLength(1);

    // when
    sendMessage("Where am I?");

    // then
    expect(await screen.findByText("Here I am.")).toBeVisible();
    expect(JSON.stringify(requests[1])).not.toContain("latitude");
  });
});

describe("Answer that fails while a tool of the server runs", () => {
  const { setDefaultHandler, getConnections } = useMockWebSocket();
  const runTool = (ws: BidiMockWebSocket, toolCallId: string) => {
    ws.sendToolInputStart(toolCallId, "get_weather");
    ws.sendToolInputAvailable(toolCallId, "get_weather", {});
  };
  const states = () =>
    screen.getAllByTestId("tool-state").map((state) => state.textContent);

  it.each([
    [
      "the server sends an error",
      "Error: The model has failed",
      (ws: BidiMockWebSocket) =>
        ws.simulateServerMessage({
          type: "error",
          errorText: "The model has failed",
        }),
    ],
    [
      "the connection has an error, but stays open",
      "Error: WebSocket error",
      (ws: BidiMockWebSocket) => ws.simulateError(),
    ],
  ])("ends the call and the connection when %s", async (_, error, fail) => {
    // given
    let requests = 0;
    setDefaultHandler((ws) => {
      ws.onClientMessage((data) => {
        if (JSON.parse(data).type !== "message") return;
        requests += 1;
        if (requests > 1) {
          ws.sendTextResponse("text-1", "Here I am.");
          return;
        }
        runTool(ws, "call-1");
        ws.sendToolOutputAvailable("call-1", "get_weather", {});
        runTool(ws, "call-2");
      });
    });
    render(<Chat mode="adk-bidi" />);
    sendMessage("Weather?");
    await waitFor(() =>
      expect(states()).toEqual(["Completed", "Executing..."]),
    );

    // when
    fail(getConnections()[0]);

    // then
    expect(await screen.findByText(error)).toBeVisible();
    await waitFor(() => expect(states()).toEqual(["Completed", "Failed"]));
    expect(
      screen.getByText(/^The connection was closed before a result came/),
    ).toBeVisible();
    expect(getConnections()[0].readyState).toBe(WebSocket.CLOSED);
    await wait();
    expect(requests).toBe(1);

    // when
    sendMessage("Are you there?");

    // then
    expect(await screen.findByText("Here I am.")).toBeVisible();
    expect(getConnections()).toHaveLength(2);
  });
});
