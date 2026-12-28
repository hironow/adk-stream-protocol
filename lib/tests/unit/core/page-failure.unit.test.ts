/** What the page makes of a tool call that it could not carry out itself. */

import { describe, expect, it } from "vitest";
import { MUSIC_NOT_LOADED } from "@/lib/core/bgm-track";
import { failedOnPage } from "@/lib/core/page-failure";

describe("failedOnPage", () => {
  const failures = new Map([["call-1", "There is no track 3"]]);
  const part = {
    type: "tool-change_bgm",
    toolCallId: "call-1",
    state: "output-available",
  };

  it("overrules the success that the backend reports", () => {
    expect(failedOnPage(part, failures, "ready")).toEqual({
      state: "output-error",
      errorText: "There is no track 3",
      output: undefined,
    });
  });

  it.each([
    "ready",
    "loading",
  ] as const)("leaves a call that the page carried out (%s)", (music) => {
    const other = { ...part, toolCallId: "call-2" };
    expect(failedOnPage(other, failures, music)).toBeNull();
  });

  it("leaves a part that is no call", () => {
    expect(failedOnPage({ type: "text" }, failures, "failed")).toBeNull();
  });

  describe("after the music could not load", () => {
    const accepted = { ...part, toolCallId: "call-2" };

    it("overrules a change of the music that the page had accepted", () => {
      expect(failedOnPage(accepted, failures, "failed")).toEqual({
        state: "output-error",
        errorText: MUSIC_NOT_LOADED,
        output: undefined,
      });
    });

    it("keeps the reason of a call that had failed before", () => {
      expect(failedOnPage(part, failures, "failed")?.errorText).toBe(
        "There is no track 3",
      );
    });

    it("leaves a change that is not finished", () => {
      const open = { ...accepted, state: "input-available" };
      expect(failedOnPage(open, failures, "failed")).toBeNull();
    });

    it("leaves another tool", () => {
      const weather = { ...accepted, type: "tool-get_weather" };
      expect(failedOnPage(weather, failures, "failed")).toBeNull();
    });
  });
});
