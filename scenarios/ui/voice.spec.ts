import { expect, type Page, test } from "@playwright/test";
import {
  navigateToChat,
  reloadWithMusicHeldBack,
  selectBackendMode,
  sendTextMessage,
} from "../helpers";

/** The fake model says each answer in 0.1 seconds (fake/gemini.py): the page gets that sound again and again. */
async function makeVoiceLast(page: Page, seconds: number) {
  await page.routeWebSocket(/\/live$/, (toPage) => {
    const backend = toPage.connectToServer();
    backend.onMessage((message) => {
      const times = message.includes('"data-pcm"') ? seconds * 10 : 1;
      for (let i = 0; i < times; i++) toPage.send(message);
    });
  });
}

/** Asks a question, and waits until the answer has ended. */
async function getAnswer(page: Page) {
  await sendTextMessage(page, "What is 2+2?");
  const answer = page.getByTestId("message-assistant");
  await expect(answer.getByTestId("message-text")).not.toBeEmpty();
  await expect(page.getByLabel("Type your chat message")).toBeEnabled();
  return answer;
}

/**
 * The voice of the model (BIDI mode)
 */
test.describe("Voice", () => {
  test("should play the voice while the music still loads", async ({
    page,
  }) => {
    // Given
    await makeVoiceLast(page, 20);
    await navigateToChat(page);
    const sendMusic = await reloadWithMusicHeldBack(page);
    await selectBackendMode(page, "adk-bidi");

    // When
    const answer = await getAnswer(page);

    // Then
    await expect(answer).toContainText(/\([1-9]\d* chunks\)/);
    await expect(
      page.getByRole("button", { name: /^Background music track/ }),
    ).toHaveAttribute("aria-busy", "true");

    sendMusic();
  });

  test("should play the voice to its end after the answer has ended", async ({
    page,
  }) => {
    // Given
    await makeVoiceLast(page, 3);
    await navigateToChat(page);
    await selectBackendMode(page, "adk-bidi");

    // When
    const answer = await getAnswer(page);

    // Then
    await expect(answer).toContainText(/Playing Audio\s*\(30 chunks\)/);
    await expect(answer).not.toContainText("chunks)");
  });

  test("should stop the voice of an ended answer at ESC", async ({ page }) => {
    // Given
    await makeVoiceLast(page, 60);
    await navigateToChat(page);
    await selectBackendMode(page, "adk-bidi");
    const answer = await getAnswer(page);
    await expect(answer).toContainText("Playing Audio");

    // When
    await page.keyboard.press("Escape");

    // Then
    await expect(page.getByText("Interrupted")).toBeVisible();
    await expect(answer).not.toContainText("chunks)");
  });
});
