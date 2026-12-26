/** Decides what a request for a track means for the background music. */

/** `requested` counts from 1, as the user does. `playing` is the index of the track that plays. */
export function decideBgmTrack(
  requested: number | undefined,
  playing: number,
): "switch" | "keep" | "unknown" {
  if (requested !== 1 && requested !== 2) return "unknown";
  return requested - 1 === playing ? "keep" : "switch";
}
