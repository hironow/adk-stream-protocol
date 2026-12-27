import { expect, type Page, test } from "@playwright/test";
import {
  navigateToChat,
  selectBackendMode,
  sendTextMessage,
  waitForAssistantResponse,
} from "../helpers";

/** What the fake model says when it is asked what it remembers: everything that it read. */
async function recall(page: Page): Promise<string> {
  await sendTextMessage(page, "覚えていることは?");
  await waitForAssistantResponse(page);
  const answer = page.getByTestId("message-assistant").last();
  return (await answer.getByTestId("message-text").allTextContents()).join();
}

test("the model knows the conversation on the page, and nothing after Clear History", async ({
  page,
}) => {
  // Given: a conversation in SSE mode
  await navigateToChat(page);
  await selectBackendMode(page, "adk-sse");
  await sendTextMessage(page, "合言葉は林檎です");
  await waitForAssistantResponse(page);

  // Then: the live model knows it
  await selectBackendMode(page, "adk-bidi");
  await sendTextMessage(page, "次の合言葉は蜜柑です");
  await waitForAssistantResponse(page);
  expect(await recall(page)).toContain("林檎");

  // Then: back in SSE mode, the model knows both parts
  await selectBackendMode(page, "adk-sse");
  const both = await recall(page);
  expect(both).toContain("林檎");
  expect(both).toContain("蜜柑");

  // Then: a cleared conversation is gone in both modes
  await page.getByRole("button", { name: "Clear History" }).click();
  expect(await recall(page)).toBe("覚えていることは?");
  await page.getByRole("button", { name: "Clear History" }).click();
  await selectBackendMode(page, "adk-bidi");
  expect(await recall(page)).toContain("覚えていることは?");
  expect(await recall(page)).not.toMatch(/林檎|蜜柑/);
});
