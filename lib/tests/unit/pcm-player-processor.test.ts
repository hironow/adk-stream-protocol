/**
 * The player of the voice (public/pcm-player-processor.js), run without a browser
 */

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const FRAMES = 128;
const SECOND = 24000;

describe("PCM player", () => {
  let player: any;
  let said: { type: string; receivedChunks?: number }[];

  beforeEach(async () => {
    said = [];
    vi.stubGlobal(
      "AudioWorkletProcessor",
      class {
        port = {
          onmessage: null,
          postMessage: (message: { type: string }) => said.push(message),
        };
      },
    );
    vi.stubGlobal("registerProcessor", (_name: string, Player: any) => {
      player = new Player();
    });
    vi.resetModules();
    // @ts-expect-error -- a script for the browser, without exports
    await import("../../../public/pcm-player-processor.js");
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  const send = (data: unknown) => player.port.onmessage({ data });

  /** Plays for some seconds, and returns how many samples were not silent. */
  function play(seconds: number) {
    let audible = 0;
    for (let frame = 0; frame < seconds * SECOND; frame += FRAMES) {
      const channel = new Float32Array(FRAMES);
      player.process([], [[channel]], {});
      audible += channel.filter((sample) => sample !== 0).length;
    }
    return audible;
  }

  it("plays all of the voice, and says when it starts and when it is over", () => {
    // when
    send(new Int16Array(SECOND).fill(1000).buffer);
    send(new Int16Array(SECOND).fill(1000).buffer);

    // then
    expect(said).toEqual([{ type: "playback-started" }]);
    expect(play(4)).toBe(2 * SECOND);
    expect(said).toEqual([
      { type: "playback-started" },
      { type: "playback-finished", receivedChunks: 2 },
    ]);
  });

  it("says that the voice is over when a reset stops it", () => {
    // given
    send(new Int16Array(2 * SECOND).fill(1000).buffer);

    // when
    send({ command: "reset" });

    // then
    expect(said).toEqual([
      { type: "playback-started" },
      { type: "playback-finished", receivedChunks: 1 },
    ]);
    expect(play(2)).toBe(0);
    expect(said).toHaveLength(2);
  });

  it("says nothing when there is no voice to stop", () => {
    // when
    send({ command: "reset" });

    // then
    expect(said).toEqual([]);
  });
});
