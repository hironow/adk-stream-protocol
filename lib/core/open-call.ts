/**
 * Decides what becomes of a tool call when the page takes the conversation to another chat. The
 * backend of that chat has never made the call, so it can take neither an approval nor a result.
 */

import { isToolPart } from "./tool-name";

export interface CallEnd {
  state: "output-error";
  errorText: string;
  approval: undefined;
}

/** Return the values that end the call, or null when there is nothing to end. */
export function endOfOpenCall(part: {
  type: string;
  state?: string;
}): CallEnd | null {
  if (!isToolPart(part) || part.state?.startsWith("output-")) return null;
  return {
    state: "output-error",
    errorText:
      part.state === "approval-requested"
        ? "The mode was switched before you approved this, so it did not run. Ask again if you still need it."
        : "The mode was switched before a result came. The tool may have run, so check before you ask again.",
    approval: undefined,
  };
}
