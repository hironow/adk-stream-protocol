import { expect, test } from "@playwright/test";
import { navigateToChat, selectBackendMode, sendTextMessage } from "../helpers";

/**
 * ESC stops the answer. The fake models count to 50 in 10 seconds when the user asks them to go
 * slowly (fake/gemini.py and fake/gemini.ts).
 */
test.describe("Stop an answer", () => {
  for (const mode of ["adk-bidi", "adk-sse", "gemini"] as const) {
    test(`should stop at ESC and answer the next question (${mode})`, async ({
      page,
    }) => {
      // Given
      await navigateToChat(page);
      await selectBackendMode(page, mode);
      await sendTextMessage(page, "ゆっくり数えて");
      const input = page.getByLabel("Type your chat message");
      await expect(input).toBeDisabled();
      const count = page.getByText(/^1 2 3 /);
      // The SSE mode gives an answer only as a whole
      if (mode !== "adk-sse") await expect(count).toBeVisible();

      // When
      await page.keyboard.press("Escape");

      // Then
      await expect(page.getByText("Interrupted")).toBeVisible();
      await expect(input).toBeEnabled();
      const counted = await count.allTextContents();
      expect(counted.join()).not.toContain("50");
      await page.waitForTimeout(1000);
      expect(await count.allTextContents()).toEqual(counted);

      // When
      await sendTextMessage(page, "こんにちは");

      // Then
      await expect(
        page.getByText("偽モデルの応答です。", { exact: true }),
      ).toBeVisible();
      await expect(input).toBeEnabled();
      expect(await count.allTextContents()).toEqual(counted);
    });
  }
});
