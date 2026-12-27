/** What the page makes of a tool call that it could not carry out itself. */

import { describe, expect, it } from "vitest";
import { failedOnPage } from "@/lib/core/page-failure";

describe("failedOnPage", () => {
  const failures = new Map([["call-1", "The audio is not ready"]]);
  const part = { type: "tool-change_bgm", toolCallId: "call-1" };

  it("overrules the success that the backend reports", () => {
    expect(failedOnPage(part, failures)).toEqual({
      state: "output-error",
      errorText: "The audio is not ready",
      output: undefined,
    });
  });

  it("leaves a call that the page carried out", () => {
    const other = { ...part, toolCallId: "call-2" };
    expect(failedOnPage(other, failures)).toBeNull();
  });

  it("leaves a part that is no call", () => {
    expect(failedOnPage({ type: "text" }, failures)).toBeNull();
  });
});
