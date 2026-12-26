import { isToolUIPart, type UIMessage } from "ai";
import { describe, expect, it } from "vitest";
import { extractToolName, isToolPart } from "../../../core/tool-name";

describe("isToolPart", () => {
  it.each([
    ["tool-get_location", true],
    ["dynamic-tool", true],
    ["text", false],
    ["toolbox", false],
    ["data-tool", false],
  ])("answers for %s like the AI SDK", (type, expected) => {
    const part = { type } as UIMessage["parts"][number];
    expect(isToolPart(part)).toBe(expected);
    expect(isToolUIPart(part)).toBe(expected);
  });
});

describe("extractToolName", () => {
  it("prefers toolName over the type", () => {
    expect(extractToolName({ type: "tool-a", toolName: "b" })).toBe("b");
  });

  it("reads the name from the type", () => {
    expect(extractToolName({ type: "tool-get_location" })).toBe("get_location");
  });

  it("returns the fallback when the part names no tool", () => {
    expect(extractToolName({ type: "text" })).toBe("");
    expect(extractToolName({}, "unknown")).toBe("unknown");
  });
});
