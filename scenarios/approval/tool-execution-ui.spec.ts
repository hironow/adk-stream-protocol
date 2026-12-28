import { expect, type Page, test } from "@playwright/test";
import {
  navigateToChat,
  reloadWithMusicHeldBack,
  selectBackendMode,
  sendTextMessage,
} from "../helpers";

/**
 * Tool Execution UI - Core Tests
 *
 * How the page shows a tool: its call, the approval, and its result.
 * The requests are ones that the fake model understands (fake/gemini.py).
 */
test.describe("Tool Execution UI (Core)", () => {
  const toolNames = (page: Page) => page.getByTestId("tool-name");
  const toolStates = (page: Page) => page.getByTestId("tool-state");
  const button = (page: Page, name: string) =>
    page.getByRole("button", { name, exact: true });

  test.beforeEach(async ({ page }) => {
    await navigateToChat(page);
  });

  test("should display tool invocation UI when tool is called", async ({
    page,
  }) => {
    // Given
    await selectBackendMode(page, "adk-sse");

    // When
    await sendTextMessage(page, "What is the weather in Tokyo?");

    // Then
    await expect(toolNames(page)).toHaveText(["get_weather"]);
    await expect(toolStates(page)).toHaveText(["Completed"]);
  });

  test("should show approval buttons for tool requiring confirmation", async ({
    page,
  }) => {
    // Given
    await selectBackendMode(page, "adk-sse");

    // When
    await sendTextMessage(page, "Please send $50 to John");

    // Then
    await expect(toolNames(page)).toHaveText(["process_payment"]);
    await expect(toolStates(page)).toHaveText(["Approval Required"]);
    await expect(button(page, "Approve")).toBeVisible();
    await expect(button(page, "Deny")).toBeVisible();
  });

  test("should handle tool approval and show result", async ({ page }) => {
    // Given: A payment waits for the approval
    await selectBackendMode(page, "adk-sse");
    await sendTextMessage(page, "Please send $50 to John");

    // When
    await button(page, "Approve").click();

    // Then: The payment is done
    await expect(toolStates(page)).toHaveText(["Completed"]);
    await expect(page.locator("pre", { hasText: "transaction_id" })).toHaveText(
      /"recipient": "John"/,
    );
  });

  for (const [verdict, state] of [
    ["Approve", "Completed"],
    ["Deny", "Failed"],
  ] as const) {
    test(`should take "${verdict}" although a later tool has failed`, async ({
      page,
    }) => {
      // Given: A payment waits for the approval, and the page has no track 9
      await selectBackendMode(page, "adk-sse");
      await sendTextMessage(page, "Please send $50 to John and play track 9");
      await expect(toolNames(page)).toHaveText([
        "process_payment",
        "change_bgm",
      ]);
      await expect(toolStates(page)).toHaveText([
        "Approval Required",
        "Failed",
      ]);

      // When
      await button(page, verdict).click();

      // Then
      await expect(toolStates(page)).toHaveText([state, "Failed"]);
    });
  }

  test("should display tool execution result inline", async ({ page }) => {
    // Given
    await selectBackendMode(page, "adk-bidi");

    // When
    await sendTextMessage(page, "What is the weather in Tokyo?");

    // Then
    await expect(toolStates(page)).toHaveText(["Completed"]);
    await expect(page.locator("pre", { hasText: "temperature" })).toBeVisible();
  });

  test("should show multiple tool invocations in sequence", async ({
    page,
  }) => {
    // Given: The first track is loaded
    await selectBackendMode(page, "adk-sse");
    await expect(
      page.getByRole("button", { name: "Background music track 1" }),
    ).toHaveAttribute("aria-busy", "false");

    // When: A request that needs two tools
    await sendTextMessage(
      page,
      "What is the weather in Tokyo? And play track 2",
    );

    // Then
    await expect(toolNames(page)).toHaveText(["get_weather", "change_bgm"]);
    await expect(toolStates(page)).toHaveText(["Completed", "Completed"]);
    await expect(
      page.getByRole("button", { name: "Background music track 2" }),
    ).toBeVisible();
  });

  test("should preserve tool results when switching modes", async ({
    page,
  }) => {
    // Given: A tool has run in one mode
    await selectBackendMode(page, "adk-sse");
    await sendTextMessage(page, "What is the weather in Tokyo?");
    await expect(toolStates(page)).toHaveText(["Completed"]);
    const weather = page.locator("pre", { hasText: "temperature" });
    await expect(weather).toBeVisible();

    // When
    await selectBackendMode(page, "gemini");

    // Then
    await expect(toolNames(page)).toHaveText(["get_weather"]);
    await expect(toolStates(page)).toHaveText(["Completed"]);
    await expect(weather).toBeVisible();
  });

  test("should handle tool execution in each mode", async ({ page }) => {
    // When: The same page uses a tool in one mode after the other
    await selectBackendMode(page, "adk-sse");
    await sendTextMessage(page, "What is the weather in Tokyo?");
    await expect(toolStates(page)).toHaveText(["Completed"]);
    await selectBackendMode(page, "adk-bidi");
    await sendTextMessage(page, "What is the weather in Paris?");

    // Then
    await expect(toolNames(page)).toHaveText(["get_weather", "get_weather"]);
    await expect(toolStates(page)).toHaveText(["Completed", "Completed"]);
  });

  test("should display tool name and arguments clearly", async ({ page }) => {
    // Given
    await selectBackendMode(page, "adk-bidi");

    // When
    await sendTextMessage(page, "What is the weather in Tokyo?");

    // Then
    await expect(toolNames(page)).toHaveText(["get_weather"]);
    await expect(page.locator("pre").first()).toHaveText(/"location": "Tokyo"/);
  });

  for (const mode of ["adk-sse", "adk-bidi"] as const) {
    test(`should change the music without an approval (${mode})`, async ({
      page,
    }) => {
      // Given: The first track is loaded
      await selectBackendMode(page, mode);
      await expect(
        page.getByRole("button", { name: "Background music track 1" }),
      ).toHaveAttribute("aria-busy", "false");

      // When
      await sendTextMessage(page, "Play track 2");

      // Then
      await expect(
        page.getByRole("button", { name: "Background music track 2" }),
      ).toBeVisible();
      await expect(toolNames(page)).toHaveText(["change_bgm"]);
      await expect(toolStates(page)).toHaveText(["Completed"]);
    });
  }

  for (const mode of ["adk-sse", "adk-bidi"] as const) {
    test(`should take a change of the music while it loads (${mode})`, async ({
      page,
    }) => {
      // Given: The music arrives only when the test says so
      const sendMusic = await reloadWithMusicHeldBack(page);
      await selectBackendMode(page, mode);

      // When
      await sendTextMessage(page, "Play track 2");

      // Then: The page has taken the change, and still loads
      const track2 = page.getByRole("button", {
        name: "Background music track 2",
      });
      await expect(track2).toHaveAttribute("aria-busy", "true");
      await expect(toolStates(page)).toHaveText(["Completed"]);

      // When
      sendMusic();

      // Then
      await expect(track2).toHaveAttribute("aria-busy", "false");
      await expect(toolStates(page)).toHaveText(["Completed"]);
    });
  }

  test("should show loading state during tool execution", async ({ page }) => {
    // Given: A payment waits for the approval, and the backend will answer only when the test says so
    await selectBackendMode(page, "adk-sse");
    await sendTextMessage(page, "Please send $50 to John");
    await expect(button(page, "Approve")).toBeVisible();
    let letBackendAnswer = () => {};
    const backendMayAnswer = new Promise<void>((resolve) => {
      letBackendAnswer = resolve;
    });
    await page.route("**/stream", async (route) => {
      await backendMayAnswer;
      await route.continue();
    });

    // When
    await button(page, "Approve").click();

    // Then
    await expect(toolStates(page)).toHaveText(["Processing Approval..."]);
    letBackendAnswer();
    await expect(toolStates(page)).toHaveText(["Completed"]);
  });
});
