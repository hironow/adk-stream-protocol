/** What becomes of a tool call when the page takes the conversation to another chat. */

import { describe, expect, it } from "vitest";
import { endOfOpenCall } from "@/lib/core/open-call";

describe("endOfOpenCall", () => {
  const ended = (errorText: string) => ({
    state: "output-error",
    errorText: expect.stringContaining(errorText),
    approval: undefined,
  });

  it("ends a call that waits for approval, which cannot have run", () => {
    const call = { type: "tool-process_payment", state: "approval-requested" };
    expect(endOfOpenCall(call)).toEqual(ended("did not run"));
  });

  it.each([
    "input-streaming",
    "input-available",
    "approval-responded",
  ])("ends a call in %s, but does not claim that it had no effect", (state) => {
    const call = { type: "tool-process_payment", state };
    expect(endOfOpenCall(call)).toEqual(ended("may have run"));
  });

  it("ends the call of a dynamic tool", () => {
    const call = { type: "dynamic-tool", state: "approval-requested" };
    expect(endOfOpenCall(call)).not.toBeNull();
  });

  it.each([
    "output-available",
    "output-error",
    "output-denied",
  ])("leaves a call in %s as it is", (state) => {
    expect(endOfOpenCall({ type: "tool-get_weather", state })).toBeNull();
  });

  it.each([
    { type: "text", state: "done" },
    { type: "step-start" },
    { type: "file" },
  ])("leaves a part that is no call as it is: $type", (part) => {
    expect(endOfOpenCall(part)).toBeNull();
  });
});
