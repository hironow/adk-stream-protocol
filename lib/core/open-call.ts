/**
 * Decides what becomes of the tool calls that still wait, when nothing can go on with them: the page
 * takes the conversation to another chat, the answer is stopped or fails, or the connection is lost.
 */

import { isToolPart } from "./tool-name";

export interface CallEnd {
  state: "output-error";
  errorText: string;
  approval: undefined;
}

/**
 * The mode changes: the backend of the new chat has never made the call, so it can take neither an
 * approval nor a result. Return the values that end the call, or null when there is nothing to end.
 */
export function endOfOpenCall(part: {
  type: string;
  state?: string;
}): CallEnd | null {
  return endAfter("The mode was switched", part);
}

/** The user stops the answer. */
export function endOfStoppedCall(
  part: { type: string; state?: string },
  mode: string,
): CallEnd | null {
  return endWithAnswer("The answer was stopped", part, mode);
}

/** The backend, or the way to it, breaks before the answer is complete. */
export function endOfFailedCall(
  part: { type: string; state?: string },
  mode: string,
): CallEnd | null {
  return endWithAnswer("The answer failed", part, mode);
}

/** The server closes the BIDI connection, and the session that made the call ends with it. */
export function endOfLostCall(part: {
  type: string;
  state?: string;
}): CallEnd | null {
  return endAfter("The connection was closed", part);
}

/** Whether a call still takes a result. One that has ended keeps its end. */
export function isCallOpen(
  messages: {
    parts?: { type: string; toolCallId?: string; state?: string }[];
  }[],
  toolCallId: string,
): boolean {
  return messages.some(({ parts }) =>
    parts?.some((part) => part.toolCallId === toolCallId && isOpen(part)),
  );
}

function isOpen(part: { type: string; state?: string }): boolean {
  return isToolPart(part) && !part.state?.startsWith("output-");
}

/**
 * In BIDI mode the session ends with the connection; the other backends keep the chat, and can
 * still take an approval.
 */
function endWithAnswer(
  event: string,
  part: { type: string; state?: string },
  mode: string,
): CallEnd | null {
  if (part.state === "approval-requested" && mode !== "adk-bidi") return null;
  return endAfter(event, part);
}

function endAfter(
  event: string,
  part: { type: string; state?: string },
): CallEnd | null {
  if (!isOpen(part)) return null;
  return {
    state: "output-error",
    errorText:
      part.state === "approval-requested"
        ? `${event} before you approved this, so it did not run. Ask again if you still need it.`
        : `${event} before a result came. The tool may have run, so check before you ask again.`,
    approval: undefined,
  };
}
