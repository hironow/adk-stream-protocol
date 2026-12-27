/**
 * Decides what the page shows for a tool call that it could not carry out itself. In SSE mode the
 * backend reports success at once, before the page has done its part.
 */

import { isToolPart } from "./tool-name";

export interface PageFailure {
  state: "output-error";
  errorText: string;
  output: undefined;
}

/** Return the values that mark the call as failed, or null when the page did not fail. */
export function failedOnPage(
  part: { type: string; toolCallId?: string },
  failures: ReadonlyMap<string, string>,
): PageFailure | null {
  if (!isToolPart(part)) return null;
  const errorText = failures.get(part.toolCallId ?? "");
  if (errorText === undefined) return null;
  return { state: "output-error", errorText, output: undefined };
}
