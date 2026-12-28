import { expect, test } from "@playwright/test";
import {
  navigateToChat,
  reloadWithMusicHeldBack,
  selectBackendMode,
  sendTextMessage,
} from "../helpers";

/**
 * The voice of the model (BIDI mode)
 *
 * The fake model speaks each answer in a few chunks (fake/gemini.py).
 */
test.describe("Voice", () => {
  test("should play the voice while the music still loads", async ({
    page,
  }) => {
    // Given: An answer that does not end, because the page forgets the voice at the end
    await page.routeWebSocket(/\/live$/, (toPage) => {
      const backend = toPage.connectToServer();
      backend.onMessage((message) => {
        if (!message.includes("[DONE]")) toPage.send(message);
      });
    });
    await navigateToChat(page);
    const sendMusic = await reloadWithMusicHeldBack(page);
    await selectBackendMode(page, "adk-bidi");

    // When
    await sendTextMessage(page, "What is 2+2?");

    // Then
    const answer = page.getByTestId("message-assistant");
    await expect(answer).toContainText(/\([1-9]\d* chunks\)/);
    await expect(
      page.getByRole("button", { name: /^Background music track/ }),
    ).toHaveAttribute("aria-busy", "true");

    sendMusic();
  });
});
