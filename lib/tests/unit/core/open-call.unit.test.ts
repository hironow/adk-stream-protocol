/** What becomes of a tool call when the page takes the conversation to another chat. */

import { describe, expect, it } from "vitest";
import { endOfOpenCall, endOfStoppedCall } from "@/lib/core/open-call";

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

describe("endOfStoppedCall", () => {
  const PAYMENT = "tool-process_payment";

  it("ends a call that waits for approval when its session is gone (BIDI)", () => {
    const call = { type: PAYMENT, state: "approval-requested" };
    expect(endOfStoppedCall(call, "adk-bidi")).toEqual({
      state: "output-error",
      errorText:
        "The answer was stopped before you approved this, so it did not run. Ask again if you still need it.",
      approval: undefined,
    });
  });

  it.each([
    "adk-sse",
    "gemini",
  ])("keeps a call that waits for approval in %s", (mode) => {
    const call = { type: PAYMENT, state: "approval-requested" };
    expect(endOfStoppedCall(call, mode)).toBeNull();
  });

  it.each([
    "adk-bidi",
    "adk-sse",
    "gemini",
  ])("ends a call without a result in %s, but does not claim that it had no effect", (mode) => {
    const call = { type: PAYMENT, state: "input-available" };
    expect(endOfStoppedCall(call, mode)).toEqual({
      state: "output-error",
      errorText:
        "The answer was stopped before a result came. The tool may have run, so check before you ask again.",
      approval: undefined,
    });
  });

  it("leaves a call with a result, and a text, as they are", () => {
    const result = { type: PAYMENT, state: "output-available" };
    expect(endOfStoppedCall(result, "adk-bidi")).toBeNull();
    const text = { type: "text", state: "streaming" };
    expect(endOfStoppedCall(text, "adk-bidi")).toBeNull();
  });
});
