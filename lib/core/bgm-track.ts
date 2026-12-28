/** Decides what a request for a track means for the background music, and whether there is any. */

/** The page loads the music once: "ready" and "failed" stay as they are. */
export type BgmState = "loading" | "ready" | "failed";

export const MUSIC_NOT_LOADED =
  "The music of this page could not load, so no track plays.";

/** The voice sets `error` too, but only after the audio is ready. */
export function decideBgmState(audio: {
  isReady: boolean;
  error: string | null;
}): BgmState {
  if (audio.isReady) return "ready";
  return audio.error === null ? "loading" : "failed";
}

/** `requested` counts from 1, as the user does. `playing` is the index of the track that plays. */
export function decideBgmTrack(
  requested: number | undefined,
  playing: number,
): "switch" | "keep" | "unknown" {
  if (requested !== 1 && requested !== 2) return "unknown";
  return requested - 1 === playing ? "keep" : "switch";
}
