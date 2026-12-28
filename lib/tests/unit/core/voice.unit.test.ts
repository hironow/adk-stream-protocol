import { describe, expect, it } from "vitest";
import { decideVoice } from "@/lib/core/voice";

describe("decideVoice", () => {
  it.each([
    ["stops-answer", false, { endsNow: true, isSilent: true }],
    ["stops-answer", true, { endsNow: true, isSilent: true }],
    ["sends-message", false, { endsNow: true, isSilent: false }],
    ["sends-message", true, { endsNow: true, isSilent: false }],
    ["gives-verdict", false, { endsNow: false, isSilent: false }],
    ["gives-verdict", true, { endsNow: false, isSilent: true }],
  ] as const)("when the user %s and the answer is silent: %s", (step, isSilent, expected) => {
    expect(decideVoice(step, isSilent)).toEqual(expected);
  });
});
