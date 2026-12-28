/**
 * Decides what the page shows for a tool call that it could not carry out itself. In SSE mode the
 * backend reports success at once, before the page has done its part.
 */

import { type BgmState, MUSIC_NOT_LOADED } from "./bgm-track";
import { extractToolName, isToolPart } from "./tool-name";

export interface PageFailure {
  state: "output-error";
  errorText: string;
  output: undefined;
}

/** Return the values that mark the call as failed, or null when the page did not fail. */
export function failedOnPage(
  part: { type: string; toolCallId?: string; state?: string },
  failures: ReadonlyMap<string, string>,
  music: BgmState,
): PageFailure | null {
  if (!isToolPart(part)) return null;
  const errorText =
    failures.get(part.toolCallId ?? "") ?? lostMusicChange(part, music);
  if (errorText === undefined) return null;
  return { state: "output-error", errorText, output: undefined };
}

/** The page accepts a change while the music loads. Nothing plays when the music then cannot load. */
function lostMusicChange(
  part: { type: string; state?: string },
  music: BgmState,
): string | undefined {
  if (music !== "failed" || part.state !== "output-available") return undefined;
  return extractToolName(part) === "change_bgm" ? MUSIC_NOT_LOADED : undefined;
}
