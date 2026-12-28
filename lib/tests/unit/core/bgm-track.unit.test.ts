/** What a request for a track means for the music that plays. */

import { describe, expect, it } from "vitest";
import {
  decideBgmState,
  decideBgmTrack,
  MUSIC_NOT_LOADED,
} from "@/lib/core/bgm-track";

describe("decideBgmTrack", () => {
  it.each([
    [1, "ready", 0, "BGM changed to track 1"],
    [2, "ready", 1, "BGM changed to track 2"],
    [1, "loading", 0, "Track 1 plays as soon as the music has loaded"],
    [2, "loading", 1, "Track 2 plays as soon as the music has loaded"],
  ] as const)("takes track %s while the music is %s", (requested, music, index, message) => {
    expect(decideBgmTrack(requested, music)).toEqual({
      accepted: true,
      index,
      message,
    });
  });

  it.each([
    0,
    3,
    undefined,
  ])("refuses track %s, which does not exist", (requested) => {
    expect(decideBgmTrack(requested, "ready")).toEqual({
      accepted: false,
      error: `There is no track ${requested}, only 1 and 2`,
    });
  });

  it("refuses every track when the music could not load", () => {
    expect(decideBgmTrack(2, "failed")).toEqual({
      accepted: false,
      error: MUSIC_NOT_LOADED,
    });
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
