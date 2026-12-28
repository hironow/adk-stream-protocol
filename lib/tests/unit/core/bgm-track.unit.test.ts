/** What a request for a track means for the music that plays. */

import { describe, expect, it } from "vitest";
import { decideBgmState, decideBgmTrack } from "@/lib/core/bgm-track";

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

describe("decideBgmState", () => {
  it.each([
    [{ isReady: false, error: null }, "loading"],
    [{ isReady: true, error: null }, "ready"],
    [{ isReady: false, error: "404" }, "failed"],
    // The voice can fail later, and the music plays on
    [{ isReady: true, error: "broken voice" }, "ready"],
  ])("%o: %s", (audio, expected) => {
    expect(decideBgmState(audio)).toBe(expected);
  });
});
