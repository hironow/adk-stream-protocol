/**
 * The location tool in the page: the user approves it, the browser finds the location,
 * and the answer goes back to the backend (ADR 0005, Frontend Execute).
 *
 * @vitest-environment jsdom
 */

import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { delay, http } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";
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

vi.mock("@/lib/audio-context", () => ({
  useAudio: () => ({
    voiceChannel: { reset: vi.fn(), sendChunk: vi.fn(), lastCompletion: null },
    bgmChannel: { currentTrack: 0, switchTrack: vi.fn() },
    needsUserActivation: false,
  }),
}));

const PLACE = {
  coords: { latitude: 35.68, longitude: 139.69, accuracy: 10 },
  timestamp: 1,
} as GeolocationPosition;
const LOCATION = {
  latitude: 35.68,
  longitude: 139.69,
  accuracy: 10,
  timestamp: 1,
};
const TEXT_REPLY: UIMessageChunkFromAISDKv6[] = [
  { type: "text-start", id: "text-1" },
  { type: "text-delta", id: "text-1", delta: "Thanks, got it." },
  { type: "text-end", id: "text-1" },
  { type: "finish" },
];

const askForApproval = (toolNames: string[]): UIMessageChunkFromAISDKv6[] => [
  { type: "start", messageId: "answer-1" },
  ...toolNames.flatMap((toolName): UIMessageChunkFromAISDKv6[] => [
    { type: "tool-input-start", toolCallId: `call-${toolName}`, toolName },
    {
      type: "tool-input-available",
      toolCallId: `call-${toolName}`,
      toolName,
      input: {},
    },
    {
      type: "tool-approval-request",
      toolCallId: `call-${toolName}`,
      approvalId: `approval-${toolName}`,
    },
  ]),
  { type: "finish" },
];

const approved = (toolName: string) => ({
  id: `approval-${toolName}`,
  approved: true,
  reason: "User approved the tool execution.",
});

const approvedWithOutput = (output: unknown) => ({
  type: "tool-get_location",
  toolCallId: "call-get_location",
  state: "output-available",
  input: {},
  output,
  approval: approved("get_location"),
});

function letTheBrowserAnswer(
  getCurrentPosition: Geolocation["getCurrentPosition"],
) {
  Object.defineProperty(navigator, "geolocation", {
    value: { getCurrentPosition: vi.fn(getCurrentPosition) },
    configurable: true,
  });
}

async function askForTheLocation() {
  fireEvent.change(screen.getByLabelText("Type your chat message"), {
    target: { value: "Where am I?" },
  });
  fireEvent.submit(screen.getByTestId("chat-form"));
  return screen.findAllByTestId("tool-approve-button");
}

const cards = () =>
  screen.getAllByTestId("tool-invocation-header").map((card) =>
    [...card.children]
      .map((child) => child.textContent)
      .join(" ")
      .trim(),
  );

describe("Location tool in the page", () => {
  const { getServer } = useMswServer();
  const { setDefaultHandler } = useMockWebSocket();

  afterEach(() => {
    Reflect.deleteProperty(navigator, "geolocation");
  });

  describe.each(["adk-sse", "adk-bidi"] as const)("%s", (mode) => {
    /** A backend that asks for approvals first. Returns the tool parts of every later request. */
    function startBackend(
      toolNames: string[],
      reply: UIMessageChunkFromAISDKv6[],
    ) {
      const followUps: unknown[] = [];
      const answer = (messages: UIMessageFromAISDKv6[]) => {
        const last = messages.at(-1);
        if (last?.role === "user") return askForApproval(toolNames);
        followUps.push(last?.parts.filter((part) => "toolCallId" in part));
        // An error stops a page that sends for ever, so that the test fails and does not hang
        const chunks: UIMessageChunkFromAISDKv6[] =
          followUps.length > 3
            ? [{ type: "error", errorText: "The page sends for ever" }]
            : reply;
        return [{ type: "start" as const, messageId: last?.id }, ...chunks];
      };
      getServer().use(
        http.post("http://localhost:8000/stream", async ({ request }) => {
          const { messages } = (await request.json()) as {
            messages: UIMessageFromAISDKv6[];
          };
          return createSseStreamResponse(answer(messages));
        }),
      );
      setDefaultHandler((ws) => {
        ws.onClientMessage((data) => {
          const event = JSON.parse(data);
          if (event.type !== "message") return;
          for (const chunk of answer(event.messages)) {
            ws.simulateServerMessage(chunk);
          }
          ws.simulateDone();
        });
      });
      return followUps;
    }

    it("sends the approval and the location together, and shows the answer", async () => {
      // given
      const followUps = startBackend(["get_location"], TEXT_REPLY);
      letTheBrowserAnswer((found) => found(PLACE));
      render(<Chat mode={mode} />);

      // when
      const [approveLocation] = await askForTheLocation();
      fireEvent.click(approveLocation);

      // then
      expect(await screen.findByText("Thanks, got it.")).toBeInTheDocument();
      expect(followUps).toEqual([[approvedWithOutput(LOCATION)]]);
      expect(cards()).toEqual(["get_location Completed"]);
    });

    it("sends the failure when the browser refuses the location", async () => {
      // given
      const followUps = startBackend(["get_location"], TEXT_REPLY);
      letTheBrowserAnswer((_found, failed) =>
        failed?.({ message: "User denied Geolocation" } as never),
      );
      render(<Chat mode={mode} />);

      // when
      const [approveLocation] = await askForTheLocation();
      fireEvent.click(approveLocation);

      // then
      expect(await screen.findByText("Thanks, got it.")).toBeInTheDocument();
      expect(followUps).toEqual([
        [approvedWithOutput({ success: false, error: expect.any(String) })],
      ]);
    });

    it("shows the refused call as failed when the user denies it", async () => {
      // given
      const followUps = startBackend(
        ["get_location"],
        [
          {
            type: "tool-output-error",
            toolCallId: "call-get_location",
            errorText: "This tool call is rejected.",
          },
          ...TEXT_REPLY,
        ],
      );
      render(<Chat mode={mode} />);

      // when
      await askForTheLocation();
      fireEvent.click(screen.getByTestId("tool-deny-button"));

      // then
      expect(await screen.findByText("Thanks, got it.")).toBeInTheDocument();
      expect(followUps).toEqual([
        [
          {
            type: "tool-get_location",
            toolCallId: "call-get_location",
            state: "approval-responded",
            input: {},
            approval: {
              id: "approval-get_location",
              approved: false,
              reason: expect.any(String),
            },
          },
        ],
      ]);
      expect(cards()).toEqual(["get_location Failed"]);
    });

    it("sends the location once, although the backend answers nothing", async () => {
      // given
      const followUps = startBackend(["get_location"], [{ type: "finish" }]);
      letTheBrowserAnswer((found) => found(PLACE));
      render(<Chat mode={mode} />);

      // when
      const [approveLocation] = await askForTheLocation();
      fireEvent.click(approveLocation);

      // then
      await waitFor(() => expect(followUps).not.toHaveLength(0));
      await delay(300); // a page that sends again does so at once
      expect(followUps).toEqual([[approvedWithOutput(LOCATION)]]);
    });

    it("waits with the location until the payment is approved too", async () => {
      // given
      const followUps = startBackend(
        ["get_location", "process_payment"],
        [
          {
            type: "tool-output-available",
            toolCallId: "call-process_payment",
            output: { success: true },
          },
          ...TEXT_REPLY,
        ],
      );
      letTheBrowserAnswer((found) => found(PLACE));
      render(<Chat mode={mode} />);

      // when: the user approves the location only
      const [approveLocation] = await askForTheLocation();
      fireEvent.click(approveLocation);
      await waitFor(() =>
        expect(screen.getAllByTestId("tool-approve-button")).toHaveLength(1),
      );
      await delay(100);

      // then
      expect(followUps).toEqual([]);

      // when: the user approves the payment
      fireEvent.click(screen.getByTestId("tool-approve-button"));

      // then
      expect(await screen.findByText("Thanks, got it.")).toBeInTheDocument();
      expect(followUps).toEqual([
        [
          approvedWithOutput(LOCATION),
          {
            type: "tool-process_payment",
            toolCallId: "call-process_payment",
            state: "approval-responded",
            input: {},
            approval: approved("process_payment"),
          },
        ],
      ]);
      expect(cards()).toEqual([
        "get_location Completed",
        "process_payment Completed",
      ]);
    });
  });
});
