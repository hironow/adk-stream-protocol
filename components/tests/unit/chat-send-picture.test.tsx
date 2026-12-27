/**
 * Sending a picture: the page reads the file first, and the form stays open meanwhile.
 *
 * @vitest-environment jsdom
 */

import { useChat } from "@ai-sdk/react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Chat } from "@/components/chat";
import { AudioProvider } from "@/lib/audio-context";

vi.mock("@ai-sdk/react", () => ({ useChat: vi.fn() }));
afterEach(() => vi.restoreAllMocks());

function openChat() {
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
  return sendMessage;
}

function choose(file: File) {
  fireEvent.change(screen.getByLabelText("Upload an image file"), {
    target: { files: [file] },
  });
}

function type(text: string) {
  fireEvent.change(screen.getByLabelText("Type your chat message"), {
    target: { value: text },
  });
}

const picture = new File(["pixels"], "cat.png", { type: "image/png" });
const text = new File(["words"], "notes.txt", { type: "text/plain" });

it("sends a picture once, and leaves none behind, when the user submits twice at once", async () => {
  // given
  const sendMessage = openChat();
  choose(picture);
  type("What is this?");

  // when
  const button = screen.getByRole("button", { name: "Send message" });
  fireEvent.click(button);
  fireEvent.click(button);

  // then
  await waitFor(() => expect(sendMessage).toHaveBeenCalled());
  await filesAreRead();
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

it("says why it refuses a file, and sends the message without it", async () => {
  // given
  const sendMessage = openChat();
  choose(picture);
  await screen.findByRole("img");

  // when
  choose(text);

  // then
  expect(screen.getByRole("alert").textContent).toContain("PNG");
  expect(screen.queryByRole("img")).toBeNull();

  // when
  type("Hello");
  fireEvent.click(screen.getByRole("button", { name: "Send message" }));

  // then
  expect(sendMessage).toHaveBeenCalledExactlyOnceWith({ text: "Hello" });
  expect(screen.queryByRole("alert")).toBeNull();
});

const filesAreRead = () => new Promise((resolve) => setTimeout(resolve, 50));

it("shows no preview of a picture that a refused file replaced at once", async () => {
  // given
  openChat();
  choose(picture);

  // when
  choose(text);
  await filesAreRead();

  // then
  expect(screen.queryByRole("img")).toBeNull();
  expect(screen.getByRole("alert")).toBeTruthy();
});

it("keeps the preview of a picture that the user chose right after a submit", async () => {
  // given: the first picture takes longer to read than the next one
  const read = FileReader.prototype.readAsDataURL;
  vi.spyOn(FileReader.prototype, "readAsDataURL").mockImplementation(function (
    this: FileReader,
    file,
  ) {
    setTimeout(() => read.call(this, file), file === picture ? 30 : 0);
  });
  const sendMessage = openChat();
  choose(picture);
  fireEvent.click(screen.getByRole("button", { name: "Send message" }));

  // when
  choose(new File(["other"], "dog.png", { type: "image/png" }));
  await waitFor(() => expect(sendMessage).toHaveBeenCalledOnce());
  await filesAreRead();

  // then
  expect(screen.getByRole("img").getAttribute("src")).toContain(btoa("other"));
});

it("takes a picture after it refused a file", async () => {
  // given
  openChat();
  choose(text);

  // when
  choose(picture);

  // then
  await screen.findByRole("img");
  expect(screen.queryByRole("alert")).toBeNull();
});

it("lets the user choose the same file again", () => {
  // given
  openChat();
  const input = screen.getByLabelText<HTMLInputElement>("Upload an image file");
  const forgets = vi.spyOn(input, "value", "set");

  // when
  choose(text);

  // then: a browser reports no change while the input still holds the same file
  expect(forgets).toHaveBeenCalledWith("");
});
