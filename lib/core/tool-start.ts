/** Decides what the page does as soon as the call of a tool comes, before the user says anything. */

export type ToolStart =
  /** The backend runs the tool, or the user has to approve it first */
  | "leave"
  | "run"
  /** The backend waits for the result */
  | "run-and-answer";

export function decideToolStart({
  mode,
  toolName,
}: {
  mode: string;
  toolName: string;
}): ToolStart {
  // The only tool that runs in the browser and needs no approval
  if (toolName !== "change_bgm") return "leave";
  return mode === "adk-bidi" ? "run-and-answer" : "run";
}
