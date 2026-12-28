/**
 * An answer fails while a tool of the server runs, in the modes that send one request for each
 * answer. The BIDI mode is in lost-connection.integration.test.tsx.
 *
 * @vitest-environment jsdom
 */

import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { Chat } from "@/components/chat";
import { createSseStreamResponse, useMswServer } from "@/lib/tests/helpers";
import type {
  UIMessageChunkFromAISDKv6,
  UIMessageFromAISDKv6,
} from "@/lib/utils";

vi.mock("@/lib/audio-context", () => ({
  useAudio: () => ({
    voiceChannel: { chunkCount: 0, reset: vi.fn(), lastCompletion: null },
    bgmChannel: { state: "ready", currentTrack: 0, switchTrack: vi.fn() },
    needsUserActivation: false,
  }),
}));

const call = (
  toolCallId: string,
  toolName = "get_weather",
): UIMessageChunkFromAISDKv6[] => [
  { type: "tool-input-start", toolCallId, toolName },
  { type: "tool-input-available", toolCallId, toolName, input: {} },
];
const PAYMENT: UIMessageChunkFromAISDKv6[] = [
  ...call("pay", "process_payment"),
  {
    type: "tool-approval-request",
    approvalId: "approval-1",
    toolCallId: "pay",
  },
];
const NEXT_ANSWER: UIMessageChunkFromAISDKv6[] = [
  { type: "start", messageId: "answer-2" },
  { type: "text-start", id: "text-1" },
  { type: "text-delta", id: "text-1", delta: "Here I am." },
  { type: "text-end", id: "text-1" },
  { type: "finish" },
];

describe("Failed answer", () => {
  const { getServer } = useMswServer();
  /** The messages of each request */
  let requests: UIMessageFromAISDKv6[][];
  /** Ends the answer that streams in */
  let fail: { withError: () => void; byNetwork: () => void };

  /** An answer that stays open after `chunks`, until the test lets it fail. */
  function openAnswer(chunks: UIMessageChunkFromAISDKv6[]) {
    const line = (chunk: object) =>
      new TextEncoder().encode(`data: ${JSON.stringify(chunk)}\n\n`);
    const body = new ReadableStream({
      start: (controller) => {
        for (const chunk of chunks) controller.enqueue(line(chunk));
        fail = {
          withError: () => {
            const errorText = "The model has failed";
            controller.enqueue(line({ type: "error", errorText }));
            controller.close();
          },
          byNetwork: () => controller.error(new TypeError("Failed to fetch")),
        };
      },
    });
    return new HttpResponse(body, {
      headers: { "Content-Type": "text/event-stream" },
    });
  }

  function answerWith(answers: (() => Response)[]) {
    const answer = async ({ request }: { request: Request }) => {
      const { messages } = (await request.json()) as {
        messages: UIMessageFromAISDKv6[];
      };
      requests.push(messages);
      return (answers[requests.length - 1] ?? nextAnswer)();
    };
    getServer().use(
      http.post("*/api/chat", answer),
      http.post("http://localhost:8000/stream", answer),
    );
  }
  const nextAnswer = () => createSseStreamResponse(NEXT_ANSWER);

  function sendMessage(text: string) {
    const input = screen.getByLabelText("Type your chat message");
    fireEvent.change(input, { target: { value: text } });
    fireEvent.submit(screen.getByTestId("chat-form"));
  }

  const showsStates = (...states: string[]) =>
    waitFor(() =>
      expect(
        screen.getAllByTestId("tool-state").map((state) => state.textContent),
      ).toEqual(states),
    );
  const wait = () => new Promise((resolve) => setTimeout(resolve, 100));

  beforeEach(() => {
    requests = [];
  });

  describe.each(["adk-sse", "gemini"] as const)("in %s", (mode) => {
    async function startAnswer() {
      const weather = {
        type: "tool-output-available" as const,
        toolCallId: "call-1",
        output: "Cloudy",
      };
      answerWith([
        () =>
          openAnswer([
            { type: "start", messageId: "answer-1" },
            ...call("call-1"),
            weather,
            ...call("call-2"),
          ]),
      ]);
      render(<Chat mode={mode} />);
      sendMessage("Weather?");
      await showsStates("Completed", "Executing...");
    }

    it.each([
      ["the server sends an error", "withError"],
      ["the connection breaks", "byNetwork"],
    ] as const)("ends the running call when %s", async (_case, how) => {
      // given
      await startAnswer();

      // when
      fail[how]();

      // then
      await showsStates("Completed", "Failed");
      expect(screen.getByText(/^Error: /)).toBeVisible();
      expect(
        screen.getByText(
          "The answer failed before a result came. The tool may have run, so check before you ask again.",
        ),
      ).toBeVisible();
      await wait();
      expect(requests).toHaveLength(1);
    });

    it("answers the next message", async () => {
      // given
      await startAnswer();
      fail.withError();
      await showsStates("Completed", "Failed");

      // when
      sendMessage("Are you there?");

      // then
      expect(await screen.findByText("Here I am.")).toBeVisible();
      expect(requests).toHaveLength(2);
    });
  });

  describe("with a payment in adk-sse", () => {
    const paymentsIn = (messages: UIMessageFromAISDKv6[]) =>
      messages
        .flatMap(({ parts }) => parts)
        .filter((part) => part.type === "tool-process_payment");

    it("keeps the approval usable, and sends the verdict once", async () => {
      // given
      answerWith([
        () =>
          openAnswer([
            { type: "start", messageId: "answer-1" },
            ...PAYMENT,
            ...call("call-2"),
          ]),
      ]);
      render(<Chat mode="adk-sse" />);
      sendMessage("Pay, and the weather?");
      await showsStates("Approval Required", "Executing...");

      // when
      fail.withError();

      // then
      await showsStates("Approval Required", "Failed");

      // when
      fireEvent.click(screen.getByTestId("tool-approve-button"));

      // then
      expect(await screen.findByText("Here I am.")).toBeVisible();
      await wait();
      expect(requests).toHaveLength(2);
      expect(paymentsIn(requests[1])).toEqual([
        expect.objectContaining({
          state: "approval-responded",
          approval: expect.objectContaining({ approved: true }),
        }),
      ]);
    });

    it("ends the payment when the request with the verdict fails", async () => {
      // given
      answerWith([
        () =>
          createSseStreamResponse([
            { type: "start", messageId: "answer-1" },
            ...PAYMENT,
            { type: "finish" },
          ]),
        () => openAnswer([{ type: "start", messageId: "answer-1" }]),
      ]);
      render(<Chat mode="adk-sse" />);
      sendMessage("Pay");
      fireEvent.click(await screen.findByTestId("tool-approve-button"));
      await waitFor(() => expect(requests).toHaveLength(2));
      await showsStates("Processing Approval...");

      // when
      fail.withError();

      // then
      await showsStates("Failed");
      expect(
        screen.getByText(/^The answer failed .* may have run/),
      ).toBeVisible();
      await wait();
      expect(requests).toHaveLength(2);
    });
  });
});
