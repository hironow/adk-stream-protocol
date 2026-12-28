import { expect, test } from "@playwright/test";
import { navigateToChat, selectBackendMode, sendTextMessage } from "../helpers";

/** The fake live model ends its session after a goodbye, as the Live API does at its time limit. */
test("should answer the next question after the model has ended its session", async ({
  page,
}) => {
  // Given
  await navigateToChat(page);
  await selectBackendMode(page, "adk-bidi");
  await sendTextMessage(page, "さようなら");
  const answers = page.getByText("偽モデルの応答です。", { exact: true });
  await expect(answers).toHaveCount(1);
  const input = page.getByLabel("Type your chat message");
  await expect(input).toBeEnabled();
  await page.waitForTimeout(1000);

  // When
  await sendTextMessage(page, "こんにちは");

  // Then
  await expect(answers).toHaveCount(2);
  await expect(input).toBeEnabled();
  await expect(page.getByTestId("generic-error")).toHaveCount(0);
});
