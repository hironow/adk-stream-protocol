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

export type BgmDecision =
  | { accepted: true; index: number; message: string }
  | { accepted: false; error: string };

/**
 * `requested` counts from 1, as the user does, and `index` from 0. While the music loads, the page
 * takes the request and starts with that track.
 */
export function decideBgmTrack(
  requested: number | undefined,
  music: BgmState,
): BgmDecision {
  if (music === "failed") return { accepted: false, error: MUSIC_NOT_LOADED };
  if (requested !== 1 && requested !== 2) {
    return {
      accepted: false,
      error: `There is no track ${requested}, only 1 and 2`,
    };
  }
  return {
    accepted: true,
    index: requested - 1,
    message:
      music === "loading"
        ? `Track ${requested} plays as soon as the music has loaded`
        : `BGM changed to track ${requested}`,
  };
}
