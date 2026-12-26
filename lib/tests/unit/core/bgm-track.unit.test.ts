/** What a request for a track means for the music that plays. */

import { describe, expect, it } from "vitest";
import { decideBgmTrack } from "@/lib/core/bgm-track";

describe("decideBgmTrack", () => {
  it.each([
    [1, 0, "keep"],
    [2, 0, "switch"],
    [1, 1, "switch"],
    [2, 1, "keep"],
    [0, 0, "unknown"],
    [0, 1, "unknown"],
    [3, 0, "unknown"],
    [3, 1, "unknown"],
    [undefined, 1, "unknown"],
  ])("track %s while the music with index %i plays: %s", (requested, playing, expected) => {
    expect(decideBgmTrack(requested, playing)).toBe(expected);
  });
});
