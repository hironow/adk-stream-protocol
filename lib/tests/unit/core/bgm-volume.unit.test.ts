/** How loud each music track is. */

import { describe, expect, it } from "vitest";
import { decideBgmVolumes } from "@/lib/core/bgm-volume";

describe("decideBgmVolumes", () => {
  it.each([
    { chosen: 0, speaking: false, hidden: false, volumes: [0.3, 0] },
    { chosen: 1, speaking: false, hidden: false, volumes: [0, 0.3] },
    { chosen: 0, speaking: true, hidden: false, volumes: [0.1, 0] },
    { chosen: 1, speaking: true, hidden: false, volumes: [0, 0.1] },
    { chosen: 0, speaking: false, hidden: true, volumes: [0, 0] },
    { chosen: 1, speaking: true, hidden: true, volumes: [0, 0] },
  ])("track index $chosen, speaking $speaking, hidden $hidden: $volumes", ({
    volumes,
    ...state
  }) => {
    expect(decideBgmVolumes(state)).toEqual(volumes);
  });
});
