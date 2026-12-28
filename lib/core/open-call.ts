/**
 * Decides what becomes of the tool calls that still wait, when nothing can go on with them: the page
 * takes the conversation to another chat, or the user stops the answer.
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

/**
 * The user stops the answer. In BIDI mode the session ends with the connection; the other backends
 * keep the chat, and can still take an approval.
 */
export function endOfStoppedCall(
  part: { type: string; state?: string },
  mode: string,
): CallEnd | null {
  if (part.state === "approval-requested" && mode !== "adk-bidi") return null;
  return endAfter("The answer was stopped", part);
}

function endAfter(
  event: string,
  part: { type: string; state?: string },
): CallEnd | null {
  if (!isToolPart(part) || part.state?.startsWith("output-")) return null;
  return {
    state: "output-error",
    errorText:
      part.state === "approval-requested"
        ? `${event} before you approved this, so it did not run. Ask again if you still need it.`
        : `${event} before a result came. The tool may have run, so check before you ask again.`,
    approval: undefined,
  };
}
