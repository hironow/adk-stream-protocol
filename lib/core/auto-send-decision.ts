/**
 * Decides when the chat goes back to the backend without the user pressing send:
 * after the user answered every approval, or after a tool ran in the browser (ADR 0005).
 */

import { extractToolName, isToolPart } from "./tool-name";

export interface AutoSendPart {
  type: string;
  state?: string;
  toolCallId?: string;
  toolName?: string;
  output?: unknown;
  error?: unknown;
  approval?: { id?: string; approved?: unknown };
}

export interface AutoSendInput {
  mode: string;
  messages: readonly {
    id?: string;
    role?: string;
    parts?: readonly AutoSendPart[];
  }[];
  /** The keys that earlier decisions asked to remember */
  sentApprovals: readonly string[];
  /** Names of the tools that run in the browser */
  frontendTools: readonly string[];
}

export type AutoSendReason =
  | "no-message"
  | "not-assistant"
  | "answered"
  | "no-approval"
  | "waiting-for-frontend-output"
  | "waiting-for-approval"
  | "already-sent"
  | "tool-failed"
  | "frontend-output"
  | "approvals-complete";

export interface AutoSendDecision {
  send: boolean;
  reason: AutoSendReason;
  /** Keys to add to and to remove from `sentApprovals` */
  remember: string[];
  forget: string[];
}

function wait(reason: AutoSendReason, forget: string[] = []): AutoSendDecision {
  return { send: false, reason, remember: [], forget };
}

function send(reason: AutoSendReason, remember: string[]): AutoSendDecision {
  return { send: true, reason, remember, forget: [] };
}

/**
 * An approved tool that ran in the browser. The AI SDK keeps one state per call, so the output takes
 * the place of "approval-responded" and only the verdict still tells of the approval.
 */
function hasApprovalAndOutput(
  tool: AutoSendPart,
  frontendTools: readonly string[],
): boolean {
  return (
    tool.state === "output-available" &&
    tool.approval?.approved === true &&
    frontendTools.includes(extractToolName(tool))
  );
}

export function decideAutoSend({
  mode,
  messages,
  sentApprovals,
  frontendTools,
}: AutoSendInput): AutoSendDecision {
  const message = messages.at(-1);
  if (!message) return wait("no-message");
  if (message.role !== "assistant") return wait("not-assistant");

  const parts = message.parts || [];
  const tools = parts.filter(isToolPart);
  /** The turn, not the message: an SSE reply is a new message with a copy of the older parts */
  const turn = messages.filter(({ role }) => role === "user").at(-1)?.id;
  const keyPrefix = `${mode}:${turn || "unknown"}:`;
  /** The backend can ask about the same call again, with a new approval ID */
  const callKey = (tool: AutoSendPart) =>
    [tool.toolCallId, tool.approval?.id].filter(Boolean).join("#");
  const outputKey = (tool: AutoSendPart) =>
    `${keyPrefix}output:${callKey(tool)}`;
  const unsent = tools.filter(
    (tool) => !sentApprovals.includes(outputKey(tool)),
  );
  const located = unsent.filter((tool) =>
    hasApprovalAndOutput(tool, frontendTools),
  );
  const responded = tools.filter(
    (tool) => tool.state === "approval-responded" || located.includes(tool),
  );
  const undecided = tools.some((tool) => tool.state === "approval-requested");
  /** The other tools whose output did not go out yet */
  const finished = unsent.filter(
    (tool) =>
      tool.state === "output-available" &&
      tool.output !== undefined &&
      !located.includes(tool),
  );
  const outputKeys = [...finished, ...located].map(outputKey);
  const answered = parts.some((part) => part.type === "text");
  const approvalActive = responded.length > 0 || undecided;
  const respondedIds = responded.map(callKey).sort();
  const sentIds = sentApprovals
    .filter((key) => key.startsWith(keyPrefix))
    .flatMap((key) => key.slice(keyPrefix.length).split(","));
  const allSent = respondedIds.every((id) => sentIds.includes(id));
  /**
   * The last approval and what the backend sent after it; everything when there is none. A verdict
   * that has not gone out has no reaction yet: what stands after it was there before.
   */
  const reaction = allSent
    ? parts.slice(
        Math.max(0, parts.lastIndexOf(responded[responded.length - 1])),
      )
    : [];

  if (answered && !approvalActive) {
    return wait(
      "answered",
      sentApprovals.filter((key) => key.startsWith(keyPrefix)),
    );
  }

  if (finished.length > 0) {
    if (reaction.some((part) => part.type === "text")) return wait("answered");
    if (!approvalActive) return send("frontend-output", outputKeys);

    const respondedCalls = responded.map((tool) => tool.toolCallId);
    if (finished.some((tool) => respondedCalls.includes(tool.toolCallId))) {
      return send("frontend-output", outputKeys);
    }
  }

  if (responded.length === 0) return wait("no-approval");

  const outputMissing = responded.some(
    (tool) =>
      tool.approval?.approved === true &&
      tool.output === undefined &&
      frontendTools.includes(extractToolName(tool)),
  );
  if (outputMissing) return wait("waiting-for-frontend-output");
  if (undecided) return wait("waiting-for-approval");

  if (allSent && finished.length === 0) return wait("already-sent");
  if (reaction.some((part) => part.state === "output-error" || part.error)) {
    return wait("tool-failed");
  }
  const approvalKey = `${keyPrefix}${respondedIds.join(",")}`;
  return send("approvals-complete", [approvalKey, ...outputKeys]);
}
