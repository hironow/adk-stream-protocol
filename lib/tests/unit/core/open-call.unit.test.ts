/** What becomes of a tool call when the page takes the conversation to another chat. */

import { describe, expect, it } from "vitest";
import {
  endOfFailedCall,
  endOfLostCall,
  endOfOpenCall,
  endOfStoppedCall,
  isCallOpen,
} from "@/lib/core/open-call";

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

describe("endOfLostCall", () => {
  it.each([
    ["approval-requested", "you approved this, so it did not run"],
    ["approval-responded", "a result came. The tool may have run"],
  ])("ends a call in %s, and names the lost connection", (state, reason) => {
    const call = { type: "tool-process_payment", state };
    expect(endOfLostCall(call)).toEqual({
      state: "output-error",
      errorText: expect.stringContaining(
        `The connection was closed before ${reason}`,
      ),
      approval: undefined,
    });
  });

  it("leaves a call with a result as it is", () => {
    const result = { type: "tool-get_weather", state: "output-available" };
    expect(endOfLostCall(result)).toBeNull();
  });
});

describe("isCallOpen", () => {
  const conversation = (state: string) => [
    { parts: [{ type: "text", state: "done" }] },
    {
      parts: [
        {
          type: "tool-get_weather",
          toolCallId: "a",
          state: "output-available",
        },
        { type: "tool-get_location", toolCallId: "b", state },
      ],
    },
  ];

  it("finds a call that waits for its result", () => {
    expect(isCallOpen(conversation("approval-responded"), "b")).toBe(true);
  });

  it.each([
    ["has ended", "output-error", "b"],
    ["has a result, although another waits", "approval-responded", "a"],
    ["is not there", "approval-responded", "c"],
  ])("finds none when the call %s", (_, state, toolCallId) => {
    expect(isCallOpen(conversation(state), toolCallId)).toBe(false);
  });
});

describe.each([
  ["endOfStoppedCall", endOfStoppedCall, "The answer was stopped"],
  ["endOfFailedCall", endOfFailedCall, "The answer failed"],
])("%s", (_name, endOfCall, event) => {
  const PAYMENT = "tool-process_payment";

  it("ends a call that waits for approval when its session is gone (BIDI)", () => {
    const call = { type: PAYMENT, state: "approval-requested" };
    expect(endOfCall(call, "adk-bidi")).toEqual({
      state: "output-error",
      errorText: `${event} before you approved this, so it did not run. Ask again if you still need it.`,
      approval: undefined,
    });
  });

  it.each([
    "adk-sse",
    "gemini",
  ])("keeps a call that waits for approval in %s", (mode) => {
    const call = { type: PAYMENT, state: "approval-requested" };
    expect(endOfCall(call, mode)).toBeNull();
  });

  it.each([
    ["adk-bidi", "input-available"],
    ["adk-sse", "input-available"],
    ["gemini", "input-available"],
    ["adk-sse", "approval-responded"],
  ])("ends a call without a result in %s (%s), but does not claim that it had no effect", (mode, state) => {
    expect(endOfCall({ type: PAYMENT, state }, mode)).toEqual({
      state: "output-error",
      errorText: `${event} before a result came. The tool may have run, so check before you ask again.`,
      approval: undefined,
    });
  });

  it("leaves a call with a result, and a text, as they are", () => {
    const result = { type: PAYMENT, state: "output-available" };
    expect(endOfCall(result, "adk-bidi")).toBeNull();
    const text = { type: "text", state: "streaming" };
    expect(endOfCall(text, "adk-bidi")).toBeNull();
  });
});
