/**
 * Sending a picture: the page reads the file first, and the form stays open meanwhile.
 *
 * @vitest-environment jsdom
 */

import { useChat } from "@ai-sdk/react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { Chat } from "@/components/chat";
import { AudioProvider } from "@/lib/audio-context";

vi.mock("@ai-sdk/react", () => ({ useChat: vi.fn() }));

it("sends a picture once, and leaves none behind, when the user submits twice at once", async () => {
  // given
  const sendMessage = vi.fn();
  vi.mocked(useChat).mockReturnValue({
    messages: [],
    sendMessage,
    status: "ready",
  } as unknown as ReturnType<typeof useChat>);
  render(
    <AudioProvider>
      <Chat mode="adk-sse" />
    </AudioProvider>,
  );
  const picture = new File(["pixels"], "cat.png", { type: "image/png" });
  fireEvent.change(screen.getByLabelText("Upload an image file"), {
    target: { files: [picture] },
  });
  const text = screen.getByLabelText("Type your chat message");
  fireEvent.change(text, { target: { value: "What is this?" } });

  // when
  const button = screen.getByRole("button", { name: "Send message" });
  fireEvent.click(button);
  fireEvent.click(button);

  // then
  await waitFor(() => expect(sendMessage).toHaveBeenCalled());
  await new Promise((resolve) => setTimeout(resolve, 50));
  expect(screen.queryByRole("img")).toBeNull();
  expect(sendMessage).toHaveBeenCalledOnce();
  expect(sendMessage).toHaveBeenCalledWith({
    text: "What is this?",
    files: [
      {
        type: "file",
        filename: "cat.png",
        mediaType: "image/png",
        url: `data:image/png;base64,${btoa("pixels")}`,
      },
    ],
  });
});
