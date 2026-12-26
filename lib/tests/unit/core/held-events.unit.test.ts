import { describe, expect, it } from "vitest";
import { eventsForNextStream } from "../../../core/held-events";

/** "result a" is what the backend sends as `tool-output-error` for the call "a" */
const TYPES: Record<string, string> = {
  request: "tool-approval-request",
  result: "tool-output-error",
};

function held(...events: string[]) {
  return events.map((name) => {
    const [kind, toolCallId] = name.split(" ");
    return { name, type: TYPES[kind] ?? kind, toolCallId };
  });
}

function next(
  events: string[],
  { requestedCall = "a", isNewMessage = false } = {},
) {
  return eventsForNextStream(held(...events), {
    requestedCall,
    isNewMessage,
  }).map((event) => event.name);
}

describe("eventsForNextStream", () => {
  it("ends the stream when the requested call has its result and the turn is over", () => {
    const events = ["result a", "text-delta", "finish", "[DONE]"];
    expect(next(events)).toEqual(events);
  });

  it("leaves the end open when only a part of it is there", () => {
    expect(next(["result a", "finish"])).toEqual(["result a", "finish"]);
  });

  it("drops the end of a turn that the model ended before the result", () => {
    expect(next(["finish", "[DONE]"])).toEqual([]);
  });

  it("drops the end when only another call has its result", () => {
    const events = ["result b", "finish", "[DONE]"];
    expect(next(events)).toEqual(["result b"]);
  });

  it("drops an end that the model went on after", () => {
    const events = ["finish", "[DONE]", "result a", "finish", "text-delta"];
    expect(next(events)).toEqual(["result a", "text-delta"]);
  });

  it("drops the end before the answer to a new message", () => {
    const events = ["result a", "text-delta", "finish", "[DONE]"];
    expect(next(events, { isNewMessage: true })).toEqual([
      "result a",
      "text-delta",
    ]);
  });

  it("asks only for calls that still wait", () => {
    const events = ["request b", "request c", "result b"];
    expect(next(events)).toEqual(["request c", "result b"]);
  });

  it("has nothing to give when nothing came", () => {
    expect(next([])).toEqual([]);
  });
});
