import { describe, expect, it } from "vitest";
import {
  type AutoSendInput,
  type AutoSendPart,
  decideAutoSend,
} from "../../../core/auto-send-decision";

const text: AutoSendPart = { type: "text" };

function tool(
  toolCallId: string,
  state: string,
  extra: Partial<AutoSendPart> = {},
): AutoSendPart {
  return { type: "tool-process_payment", toolCallId, state, ...extra };
}

const requested = (id: string) => tool(id, "approval-requested");
const approved = (id: string, extra: Partial<AutoSendPart> = {}) =>
  tool(id, "approval-responded", { approval: { approved: true }, ...extra });
const denied = (id: string, extra: Partial<AutoSendPart> = {}) =>
  tool(id, "approval-responded", { approval: { approved: false }, ...extra });
const failed = (id: string) => tool(id, "output-error");
const finished = (id: string, extra: Partial<AutoSendPart> = {}) =>
  tool(id, "output-available", { output: { ok: true }, ...extra });

function decide(parts: AutoSendPart[], input: Partial<AutoSendInput> = {}) {
  return decideAutoSend({
    mode: "bidi",
    message: { id: "m1", role: "assistant", parts },
    sentApprovals: [],
    frontendTools: ["get_location"],
    ...input,
  });
}

describe("decideAutoSend", () => {
  it("waits when there is no assistant message", () => {
    expect(decide([], { message: undefined }).reason).toBe("no-message");
    expect(
      decide([], { message: { role: "user", parts: [approved("a")] } }),
    ).toMatchObject({ send: false, reason: "not-assistant" });
  });

  it("waits when the message has no parts", () => {
    expect(decide([], { message: { role: "assistant" } })).toMatchObject({
      send: false,
      reason: "no-approval",
    });
  });

  describe("approvals", () => {
    it("sends once every tool has an answer, and remembers the calls", () => {
      expect(decide([approved("b"), denied("a")])).toEqual({
        send: true,
        reason: "approvals-complete",
        remember: ["bidi:m1:a,b"],
        forget: [],
      });
    });

    it("names a message without an ID unknown", () => {
      const message = { role: "assistant", parts: [approved("a")] };
      expect(decide([], { message }).remember).toEqual(["bidi:unknown:a"]);
    });

    it("waits while one tool still needs an answer", () => {
      expect(decide([approved("a"), requested("b")])).toMatchObject({
        send: false,
        reason: "waiting-for-approval",
      });
    });

    it("waits when no tool was answered", () => {
      expect(decide([requested("a")]).reason).toBe("no-approval");
      expect(decide([tool("a", "input-available")]).reason).toBe("no-approval");
    });

    it("sends an approval although the message has text", () => {
      expect(decide([text, approved("a")]).send).toBe(true);
    });

    it("sends the same approval only once", () => {
      const sentApprovals = ["bidi:m1:a"];
      expect(decide([approved("a")], { sentApprovals })).toMatchObject({
        send: false,
        reason: "already-sent",
        remember: [],
      });
      expect(
        decide([approved("a"), approved("b")], { sentApprovals }).send,
      ).toBe(true);
    });

    it("sends again when a tool result came after the approval", () => {
      const parts = [finished("a"), approved("b")];
      expect(decide(parts, { sentApprovals: ["bidi:m1:b"] })).toMatchObject({
        send: true,
        reason: "approvals-complete",
      });
    });

    it.each([
      ["an older tool failed", [failed("a"), approved("b")]],
      ["an older tool has its result", [finished("a"), approved("b")]],
      ["the model spoke first", [text, finished("a"), approved("b")]],
      ["the model spoke in between", [finished("a"), text, denied("b")]],
    ])("sends the next approval when %s", (_case, parts) => {
      expect(decide(parts, { sentApprovals: ["bidi:m1:a"] })).toEqual({
        send: true,
        reason: "approvals-complete",
        remember: ["bidi:m1:b"],
        forget: [],
      });
    });

    it("does not send an approval again that went out with another one", () => {
      const sentApprovals = ["bidi:m1:a,b"];
      expect(
        decide([failed("a"), approved("b")], { sentApprovals }),
      ).toMatchObject({ send: false, reason: "already-sent" });
    });

    it("sends when one of the approvals has not gone out yet", () => {
      const sentApprovals = ["bidi:m1:a", "sse:m1:b", "bidi:m2:b"];
      expect(
        decide([approved("a"), approved("b")], { sentApprovals }).send,
      ).toBe(true);
    });

    it("recognizes a dynamic tool", () => {
      expect(decide([approved("a", { type: "dynamic-tool" })]).send).toBe(true);
    });

    it("ignores the state of a part that is not a tool", () => {
      expect(decide([approved("a", { type: "data-note" })]).reason).toBe(
        "no-approval",
      );
    });
  });

  describe("tools that run in the browser", () => {
    const type = "tool-get_location";

    it("waits for the output of an approved tool", () => {
      expect(decide([approved("a", { type })])).toMatchObject({
        send: false,
        reason: "waiting-for-frontend-output",
      });
    });

    it("sends once the approved tool has its output", () => {
      expect(decide([approved("a", { type, output: {} })]).send).toBe(true);
    });

    it("does not wait for the output of a denied tool", () => {
      expect(decide([denied("a", { type })]).send).toBe(true);
    });

    it.each([
      "yes",
      1,
      undefined,
    ])("takes the verdict %s as a denial", (verdict) => {
      const part = approved("a", { type, approval: { approved: verdict } });
      expect(decide([part]).reason).toBe("approvals-complete");
    });

    it("sends the output of a tool that needs no approval", () => {
      expect(decide([finished("a")])).toEqual({
        send: true,
        reason: "frontend-output",
        remember: [],
        forget: [],
      });
    });

    it("sends the output of a call that was approved, and remembers nothing", () => {
      const parts = [finished("a"), approved("a"), requested("b")];
      expect(decide(parts)).toMatchObject({
        send: true,
        reason: "frontend-output",
        remember: [],
      });
    });

    it("waits for the other approval when an older call has its output", () => {
      expect(decide([finished("a"), requested("b")]).reason).toBe(
        "no-approval",
      );
    });

    it("does not count a finished tool without output", () => {
      expect(decide([finished("a", { output: undefined })]).reason).toBe(
        "no-approval",
      );
    });
  });

  describe("the end of a turn", () => {
    it("waits after the answer, and forgets the approvals of that message", () => {
      const sentApprovals = ["bidi:m1:a", "sse:m1:a", "bidi:m2:b"];
      expect(decide([finished("a"), text], { sentApprovals })).toEqual({
        send: false,
        reason: "answered",
        remember: [],
        forget: ["bidi:m1:a"],
      });
    });

    it("waits when text follows an output while an approval is open", () => {
      const sentApprovals = ["bidi:m1:a"];
      const parts = [finished("a"), approved("a"), text];
      expect(decide(parts, { sentApprovals })).toEqual({
        send: false,
        reason: "answered",
        remember: [],
        forget: [],
      });
    });

    it.each([
      failed("b"),
      tool("b", "input-available", { error: "x" }),
    ])("waits when a tool failed after the approval", (later) => {
      expect(decide([approved("a"), later])).toMatchObject({
        send: false,
        reason: "tool-failed",
        remember: [],
      });
    });
  });
});
