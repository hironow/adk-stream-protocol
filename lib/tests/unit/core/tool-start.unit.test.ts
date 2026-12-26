/** What the page does when the call of a tool comes. */

import { describe, expect, it } from "vitest";
import { decideToolStart } from "@/lib/core/tool-start";

describe("decideToolStart", () => {
  it.each([
    // The backend of BIDI mode waits for the result, the one of SSE mode has answered already
    ["adk-bidi", "change_bgm", "run-and-answer"],
    ["adk-sse", "change_bgm", "run"],
    // Needs the approval of the user first
    ["adk-bidi", "get_location", "leave"],
    ["adk-sse", "get_location", "leave"],
    // Runs in the backend
    ["adk-bidi", "get_weather", "leave"],
    ["adk-sse", "process_payment", "leave"],
  ])("in %s mode, %s: %s", (mode, toolName, expected) => {
    expect(decideToolStart({ mode, toolName })).toBe(expected);
  });
});
