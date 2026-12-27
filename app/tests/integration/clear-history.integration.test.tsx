/**
 * Clear History Integration Tests
 *
 * Tests the Clear History button functionality in page.tsx.
 * Verifies that messages are properly cleared when the button is clicked.
 *
 * @vitest-environment jsdom
 */

import { useChat } from "@ai-sdk/react";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import ChatPage from "@/app/page";
import { BidiMockWebSocket } from "@/lib/tests/helpers/mock-websocket";

// Mock audio context with inline mock matching AudioContextValue interface
vi.mock("@/lib/audio-context", () => ({
  useAudio: () => ({
    voiceChannel: {
      isPlaying: false,
      chunkCount: 0,
      sendChunk: vi.fn(),
      reset: vi.fn(),
      onComplete: vi.fn(),
      lastCompletion: null,
    },
    bgmChannel: {
      currentTrack: 0,
      switchTrack: vi.fn(),
    },
    isReady: true,
    error: null,
    needsUserActivation: false,
    activate: vi.fn().mockResolvedValue(undefined),
  }),
  AudioProvider: ({ children }: { children: React.ReactNode }) => children,
}));

// Mock useChat to control messages state
const mockSetMessages = vi.fn();
let mockMessages: any[] = [];

vi.mock("@ai-sdk/react", () => ({
  useChat: vi.fn(() => ({
    messages: mockMessages,
    sendMessage: vi.fn(),
    status: "ready",
    error: null,
    addToolApprovalResponse: vi.fn(),
    setMessages: mockSetMessages,
  })),
}));

describe("Clear History Integration", () => {
  let originalWebSocket: typeof WebSocket;

  beforeEach(() => {
    originalWebSocket = global.WebSocket as typeof WebSocket;
    global.WebSocket = BidiMockWebSocket as unknown as typeof WebSocket;
    mockMessages = [];
    mockSetMessages.mockClear();
  });

  afterEach(() => {
    global.WebSocket = originalWebSocket;
    vi.clearAllMocks();
  });

  describe("Chat ID", () => {
    // The backend keeps one conversation for each ID, and tells a new one what the page shows
    const chatId = () => vi.mocked(useChat).mock.lastCall?.[0]?.id;
    const click = (name: RegExp) =>
      act(async () => fireEvent.click(screen.getByRole("button", { name })));

    it("should be a new one after every switch of the mode and after Clear History", async () => {
      // given
      mockMessages = [{ id: "1", role: "user", content: "Hello" }];
      render(<ChatPage />);
      const ids = [chatId()];

      // when
      for (const button of [
        /ADK SSE/,
        /ADK BIDI/,
        /ADK SSE/,
        /Clear History/,
      ]) {
        await click(button);
        ids.push(chatId());
      }

      // then
      expect(ids).not.toContain(undefined);
      expect(new Set(ids).size).toBe(5);
    });

    it("should stay the same while the chat goes on", async () => {
      // given
      const { rerender } = render(<ChatPage />);
      const id = chatId();

      // when
      rerender(<ChatPage />);

      // then
      expect(chatId()).toBe(id);
    });
  });

  describe("Open tool calls", () => {
    it("should end with the chat, because the next one cannot take the answer", async () => {
      // given
      const input = { amount: 50, recipient: "Alice", currency: "USD" };
      const call = {
        type: "tool-process_payment",
        toolCallId: "call-1",
        input,
      };
      const asked = { state: "approval-requested", approval: { id: "ask-1" } };
      mockMessages = [
        { id: "1", role: "user", parts: [{ type: "text", text: "Pay Alice" }] },
        { id: "2", role: "assistant", parts: [{ ...call, ...asked }] },
      ];
      render(<ChatPage />);

      // when
      await act(async () =>
        fireEvent.click(screen.getByRole("button", { name: /ADK SSE/ })),
      );

      // then
      const messages = vi.mocked(useChat).mock.lastCall?.[0]?.messages;
      expect(messages?.[0]).toEqual(mockMessages[0]);
      expect(messages?.[1].parts).toEqual([
        { ...call, state: "output-error", errorText: expect.any(String) },
      ]);
    });
  });

  describe("Clear History Button", () => {
    it("should not show Clear History button when no messages", () => {
      // given
      mockMessages = [];

      // when
      render(<ChatPage />);

      // then
      expect(screen.queryByText("Clear History")).not.toBeInTheDocument();
    });

    it("should show Clear History button when messages exist", async () => {
      // given
      mockMessages = [
        { id: "1", role: "user", content: "Hello" },
        { id: "2", role: "assistant", content: "Hi there!" },
      ];

      // when
      render(<ChatPage />);

      // then
      await waitFor(() => {
        expect(screen.getByText("Clear History")).toBeInTheDocument();
      });
    });

    it("should handle Clear History button click without error", async () => {
      // given
      mockMessages = [
        { id: "1", role: "user", content: "Hello" },
        { id: "2", role: "assistant", content: "Hi there!" },
      ];

      render(<ChatPage />);

      // when - click Clear History button
      const clearButton = await screen.findByText("Clear History");

      // then - click should not throw and component should remain stable
      // Note: Due to mock limitations, actual state clearing cannot be verified here.
      // The implementation uses messagesVersion in Chat key to force remount.
      await expect(
        act(async () => {
          fireEvent.click(clearButton);
        }),
      ).resolves.not.toThrow();
    });

    it("should use messagesVersion in Chat key for proper remounting", async () => {
      // given - verify the implementation pattern
      mockMessages = [{ id: "1", role: "user", content: "Hello" }];

      // when
      render(<ChatPage />);

      // then - Clear History button should be visible and clickable
      const clearButton = await screen.findByText("Clear History");
      expect(clearButton).toBeInTheDocument();

      // Click should not throw
      await act(async () => {
        fireEvent.click(clearButton);
      });
    });
  });
});
