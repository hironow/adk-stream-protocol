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
  approval?: { approved?: unknown };
}

export interface AutoSendInput {
  mode: string;
  message:
    | { id?: string; role?: string; parts?: readonly AutoSendPart[] }
    | undefined;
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

function send(
  reason: AutoSendReason,
  remember: string[] = [],
): AutoSendDecision {
  return { send: true, reason, remember, forget: [] };
}

export function decideAutoSend({
  mode,
  message,
  sentApprovals,
  frontendTools,
}: AutoSendInput): AutoSendDecision {
  if (!message) return wait("no-message");
  if (message.role !== "assistant") return wait("not-assistant");

  const parts = message.parts || [];
  const tools = parts.filter(isToolPart);
  const responded = tools.filter((tool) => tool.state === "approval-responded");
  const undecided = tools.some((tool) => tool.state === "approval-requested");
  const finished = tools.filter(
    (tool) => tool.state === "output-available" && tool.output !== undefined,
  );
  const answered = parts.some((part) => part.type === "text");
  const approvalActive = responded.length > 0 || undecided;
  /** The last approval and what the backend sent after it; everything when there is none */
  const reaction = parts.slice(
    Math.max(0, parts.lastIndexOf(responded[responded.length - 1])),
  );
  const keyPrefix = `${mode}:${message.id || "unknown"}:`;

  if (answered && !approvalActive) {
    return wait(
      "answered",
      sentApprovals.filter((key) => key.startsWith(keyPrefix)),
    );
  }

  if (finished.length > 0) {
    if (reaction.some((part) => part.type === "text")) return wait("answered");
    if (!approvalActive) return send("frontend-output");

    const respondedIds = responded.map((tool) => tool.toolCallId);
    if (finished.some((tool) => respondedIds.includes(tool.toolCallId))) {
      return send("frontend-output");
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

  const respondedIds = responded.map((tool) => tool.toolCallId).sort();
  const approvalKey = `${keyPrefix}${respondedIds.join(",")}`;
  const sentIds = sentApprovals
    .filter((key) => key.startsWith(keyPrefix))
    .flatMap((key) => key.slice(keyPrefix.length).split(","));
  if (
    finished.length === 0 &&
    respondedIds.every((id) => sentIds.includes(`${id}`))
  ) {
    return wait("already-sent");
  }
  if (reaction.some((part) => part.state === "output-error" || part.error)) {
    return wait("tool-failed");
  }
  return send("approvals-complete", [approvalKey]);
}
