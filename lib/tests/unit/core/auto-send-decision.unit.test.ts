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

const user = (id: string) => ({ id, role: "user" });

function decide(parts: AutoSendPart[], input: Partial<AutoSendInput> = {}) {
  return decideAutoSend({
    mode: "bidi",
    messages: [user("u1"), { id: "m1", role: "assistant", parts }],
    sentApprovals: [],
    frontendTools: ["get_location"],
    ...input,
  });
}

/** The AI SDK copies the older parts into the message with the ID of the reply. */
const decideReply = (
  id: string,
  parts: AutoSendPart[],
  input: Partial<AutoSendInput>,
) =>
  decide([], {
    messages: [
      user("u1"),
      { id: "m1", role: "assistant", parts: [] },
      { id, role: "assistant", parts },
    ],
    ...input,
  });

describe("decideAutoSend", () => {
  it("waits when there is no assistant message", () => {
    expect(decide([], { messages: [] }).reason).toBe("no-message");
    expect(
      decide([], { messages: [{ role: "user", parts: [approved("a")] }] }),
    ).toMatchObject({ send: false, reason: "not-assistant" });
  });

  it("waits when the message has no parts", () => {
    expect(decide([], { messages: [{ role: "assistant" }] })).toMatchObject({
      send: false,
      reason: "no-approval",
    });
  });

  describe("approvals", () => {
    it("sends once every tool has an answer, and remembers the calls", () => {
      expect(decide([approved("b"), denied("a")])).toEqual({
        send: true,
        reason: "approvals-complete",
        remember: ["bidi:u1:a,b"],
        forget: [],
      });
    });

    it("names a turn without a message of the user unknown", () => {
      const messages = [{ role: "assistant", parts: [approved("a")] }];
      expect(decide([], { messages }).remember).toEqual(["bidi:unknown:a"]);
    });

    it("does not send again when the reply without a result is a new message", () => {
      const parts = [
        finished("a", {
          type: "tool-get_location",
          approval: { approved: true },
        }),
        approved("b"),
      ];
      const { remember } = decide(parts);
      expect(
        decideReply("m2", [...parts, text], { sentApprovals: remember }),
      ).toMatchObject({ send: false, reason: "already-sent" });
    });

    it("sends again when the backend asks about the same call a second time", () => {
      const answer = (id: string) =>
        approved("a", { approval: { id, approved: true } });
      const { remember } = decide([answer("approval-1")]);
      expect(remember).toEqual(["bidi:u1:a#approval-1"]);
      expect(
        decide([answer("approval-2")], { sentApprovals: remember }).send,
      ).toBe(true);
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
      const sentApprovals = ["bidi:u1:a"];
      expect(decide([approved("a")], { sentApprovals })).toMatchObject({
        send: false,
        reason: "already-sent",
        remember: [],
      });
      expect(
        decide([approved("a"), approved("b")], { sentApprovals }).send,
      ).toBe(true);
    });

    it.each([
      ["nothing", []],
      ["a failed tool", [failed("c")]],
      ["a text", [text]],
    ])("sends again for a new tool result, with %s before the approval", (_case, older) => {
      const parts = [...older, finished("a"), approved("b")];
      expect(decide(parts, { sentApprovals: ["bidi:u1:b"] })).toMatchObject({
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
      const decision = decide(parts, { sentApprovals: ["bidi:u1:a"] });
      expect(decision).toMatchObject({
        send: true,
        reason: "approvals-complete",
      });
      expect(decision.remember).toContain("bidi:u1:b");
    });

    it.each([
      ["a later tool failed", approved("a"), [failed("b")]],
      ["a later tool failed, and it is denied", denied("a"), [failed("b")]],
      [
        "a later tool has its result, and the model spoke",
        approved("a"),
        [finished("b"), text],
      ],
    ])("sends a verdict once when %s", (_case, verdict, later) => {
      const parts = [verdict, ...later];
      const { send, reason, remember } = decide(parts);
      expect({ send, reason }).toEqual({
        send: true,
        reason: "approvals-complete",
      });
      expect(remember).toContain("bidi:u1:a");
      expect(decide(parts, { sentApprovals: remember }).send).toBe(false);
    });

    it("sends the second verdict when a tool failed after the first went out", () => {
      const parts = [approved("a"), approved("b"), failed("c")];
      expect(decide(parts, { sentApprovals: ["bidi:u1:a"] })).toMatchObject({
        send: true,
        remember: ["bidi:u1:a,b"],
      });
    });

    it("waits for the other approval although a later tool has failed", () => {
      const parts = [approved("a"), requested("b"), failed("c")];
      expect(decide(parts).reason).toBe("waiting-for-approval");
    });

    it("does not send an approval again that went out with another one", () => {
      const sentApprovals = ["bidi:u1:a,b"];
      expect(
        decide([failed("a"), approved("b")], { sentApprovals }),
      ).toMatchObject({ send: false, reason: "already-sent" });
    });

    it("sends when one of the approvals has not gone out yet", () => {
      const sentApprovals = ["bidi:u1:a", "sse:u1:b", "bidi:u2:b"];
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

    describe("whose output took the place of the approval", () => {
      const located = (id: string, extra: Partial<AutoSendPart> = {}) =>
        finished(id, { type, approval: { approved: true }, ...extra });

      it("sends the approval and the output once", () => {
        expect(decide([located("a")])).toEqual({
          send: true,
          reason: "approvals-complete",
          remember: ["bidi:u1:a", "bidi:u1:output:a"],
          forget: [],
        });
      });

      it.each([
        ["an answer", [text], "answered"],
        ["nothing", [], "no-approval"],
      ])("does not send again when the backend answers %s in a new message", (_case, reply, reason) => {
        const { remember } = decide([located("a")]);
        expect(
          decideReply("m2", [located("a"), ...reply], {
            sentApprovals: remember,
          }),
        ).toMatchObject({
          send: false,
          reason,
        });
      });

      it("does not wait for an approval that was already sent with it", () => {
        const parts = [located("a"), denied("b")];
        const { remember } = decide(parts);
        expect(decide(parts, { sentApprovals: remember })).toMatchObject({
          send: false,
          reason: "already-sent",
        });
      });

      it("sends although the model spoke before the call", () => {
        expect(decide([text, located("a")]).send).toBe(true);
      });

      it("waits until the other tools have an answer", () => {
        expect(decide([located("a"), requested("b")])).toMatchObject({
          send: false,
          reason: "waiting-for-approval",
        });
        expect(decide([located("a"), denied("b")])).toMatchObject({
          send: true,
          remember: ["bidi:u1:a,b", "bidi:u1:output:a"],
        });
      });

      it("sends after a tool that the backend ran", () => {
        const parts = [text, finished("a"), located("b")];
        expect(decide(parts)).toMatchObject({
          send: true,
          remember: ["bidi:u1:b", "bidi:u1:output:a", "bidi:u1:output:b"],
        });
      });

      it("waits for an output that is missing", () => {
        expect(decide([located("a", { output: undefined })]).reason).toBe(
          "waiting-for-frontend-output",
        );
      });

      it.each([
        ["the backend ran it", { type: "tool-process_payment" }],
        ["nobody approved it", { approval: undefined }],
      ])("is only a finished tool when %s", (_case, extra) => {
        expect(decide([text, located("a", extra)]).reason).toBe("answered");
      });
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
        remember: ["bidi:u1:output:a"],
        forget: [],
      });
    });

    it("sends the output of a call that was approved", () => {
      const parts = [finished("a"), approved("a"), requested("b")];
      expect(decide(parts)).toMatchObject({
        send: true,
        reason: "frontend-output",
        remember: ["bidi:u1:output:a"],
      });
    });

    it.each([
      ["an output", [finished("a")]],
      ["an output before an approval", [finished("a"), approved("b")]],
      [
        "a payment before a location",
        [finished("a"), finished("b", { type, approval: { approved: true } })],
      ],
    ])("sends %s once, although the backend answers nothing", (_case, parts) => {
      const first = decide(parts);
      expect(first.send).toBe(true);
      expect(decide(parts, { sentApprovals: first.remember }).send).toBe(false);
    });

    it("sends an output once, although every empty reply is a new message", () => {
      const { remember } = decide([finished("a")]);
      expect(
        decideReply("m2", [finished("a")], { sentApprovals: remember }).send,
      ).toBe(false);
    });

    it("sends the output of a later turn, although the call has an old ID", () => {
      const { remember } = decide([finished("a")]);
      const messages = [
        user("u1"),
        user("u2"),
        { id: "m2", role: "assistant", parts: [finished("a")] },
      ];
      expect(decide([], { messages, sentApprovals: remember }).send).toBe(true);
    });

    it("sends a second output of the same message", () => {
      const sentApprovals = ["bidi:u1:output:a"];
      expect(
        decide([finished("a"), finished("b")], { sentApprovals }),
      ).toMatchObject({ send: true, remember: ["bidi:u1:output:b"] });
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
      const sentApprovals = [
        "bidi:u1:a",
        "bidi:u1:output:a",
        "sse:u1:a",
        "sse:u1:output:a",
        "bidi:u2:b",
        "bidi:u2:output:b",
      ];
      expect(decide([finished("a"), text], { sentApprovals })).toEqual({
        send: false,
        reason: "answered",
        remember: [],
        forget: ["bidi:u1:a", "bidi:u1:output:a"],
      });
    });

    it("waits when text follows an output while an approval is open", () => {
      const sentApprovals = ["bidi:u1:a"];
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
    ])("waits when a tool failed after the verdict went out", (later) => {
      const parts = [approved("a"), finished("c"), later];
      expect(decide(parts, { sentApprovals: ["bidi:u1:a"] })).toEqual({
        send: false,
        reason: "tool-failed",
        remember: [],
        forget: [],
      });
    });
  });
});
