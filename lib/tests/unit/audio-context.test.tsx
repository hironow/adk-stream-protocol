/**
 * Unit tests for AudioContext Provider
 *
 * Tests React Context provider for managing AudioWorklet-based playback,
 * BGM channel mixing, and voice channel PCM streaming.
 *
 * @vitest-environment jsdom
 */

import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import {
  afterAll,
  afterEach,
  beforeEach,
  describe,
  expect,
  it,
  vi,
} from "vitest";
import { AudioProvider, useAudio } from "../../audio-context";
import { server } from "../shared-mocks/server";

// Mock Web Audio API
class MockAudioContext {
  sampleRate = 24000;
  state: "running" | "suspended" | "closed" = "running";
  currentTime = 0;
  destination = {
    connect: vi.fn(),
    disconnect: vi.fn(),
  };

  audioWorklet = {
    addModule: vi.fn().mockResolvedValue(undefined),
  };

  createBufferSource = vi.fn(() => new MockAudioBufferSourceNode());
  createGain = vi.fn(() => new MockGainNode());
  decodeAudioData = vi.fn().mockResolvedValue(new MockAudioBuffer());
  resume = vi.fn().mockResolvedValue(undefined);
  close = vi.fn().mockResolvedValue(undefined);
}

class MockAudioWorkletNode {
  port = {
    onmessage: null as ((event: MessageEvent) => void) | null,
    postMessage: vi.fn(),
  };

  connect = vi.fn();
  disconnect = vi.fn();
}

class MockAudioBufferSourceNode {
  buffer: AudioBuffer | null = null;
  loop = false;

  connect = vi.fn();
  disconnect = vi.fn();
  start = vi.fn();
  stop = vi.fn();
}

class MockGainNode {
  gain = {
    value: 0,
    setTargetAtTime: vi.fn(),
  };

  connect = vi.fn();
  disconnect = vi.fn();
}

class MockAudioBuffer {
  sampleRate = 24000;
  length = 48000;
  duration = 2;
  numberOfChannels = 2;
}

// Setup global mocks
beforeEach(() => {
  // Mock AudioContext
  global.AudioContext = vi.fn(function (this: any, _options: any) {
    return new MockAudioContext();
  }) as any;

  // Mock AudioWorkletNode
  global.AudioWorkletNode = vi.fn(function (
    this: any,
    _context: any,
    _name: string,
  ) {
    return new MockAudioWorkletNode();
  }) as any;

  // Start MSW server for BGM loading
  server.listen({ onUnhandledRequest: "error" });

  // Mock atob for base64 decoding
  global.atob = vi.fn((_str: string) => {
    // Simple mock that returns 4 bytes (2 int16 samples)
    return "\x00\x01\x02\x03";
  });
});

afterEach(() => {
  server.resetHandlers();
  vi.restoreAllMocks();
});

afterAll(() => {
  server.close();
});

describe("AudioProvider", () => {
  describe("Initialization", () => {
    it("should initialize AudioContext with 24kHz sample rate", async () => {
      renderHook(() => useAudio(), {
        wrapper: ({ children }: { children: ReactNode }) => (
          <AudioProvider>{children}</AudioProvider>
        ),
      });

      await waitFor(() => {
        expect(global.AudioContext).toHaveBeenCalledWith({ sampleRate: 24000 });
      });
    });

    it("should load AudioWorklet processor module", async () => {
      renderHook(() => useAudio(), {
        wrapper: ({ children }: { children: ReactNode }) => (
          <AudioProvider>{children}</AudioProvider>
        ),
      });

      await waitFor(() => {
        const mockContext = (global.AudioContext as any).mock.results[0].value;
        expect(mockContext.audioWorklet.addModule).toHaveBeenCalledWith(
          "/pcm-player-processor.js",
        );
      });
    });

    it("should load both BGM tracks", async () => {
      // MSW will handle the fetch requests for /bgm.wav and /bgm2.wav
      // This test verifies that the AudioProvider successfully loads both tracks
      // by checking that isReady becomes true after initialization
      const { result } = renderHook(() => useAudio(), {
        wrapper: ({ children }: { children: ReactNode }) => (
          <AudioProvider>{children}</AudioProvider>
        ),
      });

      // If BGM tracks load successfully, isReady should be true
      await waitFor(() => {
        expect(result.current.isReady).toBe(true);
      });
    });

    it("should set isReady to true after successful initialization", async () => {
      const { result } = renderHook(() => useAudio(), {
        wrapper: ({ children }: { children: ReactNode }) => (
          <AudioProvider>{children}</AudioProvider>
        ),
      });

      await waitFor(() => {
        expect(result.current.isReady).toBe(true);
      });
    });

    it("should handle initialization errors gracefully", async () => {
      // Mock addModule to fail
      const mockContext = new MockAudioContext();
      mockContext.audioWorklet.addModule = vi
        .fn()
        .mockRejectedValue(new Error("Failed to load AudioWorklet module"));

      global.AudioContext = vi.fn(function (this: any, _options: any) {
        return mockContext;
      }) as any;

      const { result } = renderHook(() => useAudio(), {
        wrapper: ({ children }: { children: ReactNode }) => (
          <AudioProvider>{children}</AudioProvider>
        ),
      });

      await waitFor(() => {
        expect(result.current.error).toContain(
          "Failed to load AudioWorklet module",
        );
        expect(result.current.isReady).toBe(false);
        expect(result.current.bgmChannel.state).toBe("failed");
      });
    });
  });

  describe("Unmount during the initialization", () => {
    it.each([
      "addModule",
      "decodeAudioData",
    ])("should add no sound after %s when the page is gone", async (step) => {
      // given: a step that ends only when the test says so
      const audioContext = new MockAudioContext();
      const owner: any =
        step === "addModule" ? audioContext.audioWorklet : audioContext;
      let finishStep = (_: unknown) => {};
      owner[step].mockReturnValue(
        new Promise((resolve) => {
          finishStep = resolve;
        }),
      );
      global.AudioContext = vi.fn(function (this: any) {
        return audioContext;
      }) as any;
      const { unmount } = renderHook(() => useAudio(), {
        wrapper: AudioProvider,
      });
      await waitFor(() => {
        expect(owner[step]).toHaveBeenCalled();
      });
      const voicesBefore = vi.mocked(global.AudioWorkletNode).mock.calls.length;

      // when
      unmount();
      finishStep(new MockAudioBuffer());
      await new Promise((resolve) => setTimeout(resolve));

      // then
      expect(global.AudioWorkletNode).toHaveBeenCalledTimes(voicesBefore);
      expect(audioContext.createBufferSource).not.toHaveBeenCalled();
    });

    it("should not decode the music when the page is gone before the download ends", async () => {
      // given: a download that ends only when the test says so
      const audioContext = new MockAudioContext();
      global.AudioContext = vi.fn(function (this: any) {
        return audioContext;
      }) as any;
      let finishDownload = (_: unknown) => {};
      const download = vi.spyOn(global, "fetch").mockReturnValue(
        new Promise<any>((resolve) => {
          finishDownload = resolve;
        }),
      );
      const { unmount } = renderHook(() => useAudio(), {
        wrapper: AudioProvider,
      });
      await waitFor(() => {
        expect(download).toHaveBeenCalled();
      });

      // when
      unmount();
      finishDownload({ arrayBuffer: async () => new ArrayBuffer(8) });
      await new Promise((resolve) => setTimeout(resolve));

      // then
      expect(audioContext.decodeAudioData).not.toHaveBeenCalled();
    });
  });

  describe("useAudio hook", () => {
    it("should throw error when used outside AudioProvider", () => {
      expect(() => {
        renderHook(() => useAudio());
      }).toThrow("useAudio must be used within AudioProvider");
    });

    it("should return context value when used within AudioProvider", async () => {
      const { result } = renderHook(() => useAudio(), {
        wrapper: ({ children }: { children: ReactNode }) => (
          <AudioProvider>{children}</AudioProvider>
        ),
      });

      await waitFor(() => {
        expect(result.current).toBeDefined();
        expect(result.current.voiceChannel).toBeDefined();
        expect(result.current.bgmChannel).toBeDefined();
      });
    });
  });

  describe("Voice Channel", () => {
    it("should have initial state with isPlaying false and chunkCount 0", async () => {
      const { result } = renderHook(() => useAudio(), {
        wrapper: ({ children }: { children: ReactNode }) => (
          <AudioProvider>{children}</AudioProvider>
        ),
      });

      await waitFor(() => {
        expect(result.current.voiceChannel.isPlaying).toBe(false);
        expect(result.current.voiceChannel.chunkCount).toBe(0);
      });
    });

    it("should send PCM chunk to AudioWorklet", async () => {
      const { result } = renderHook(() => useAudio(), {
        wrapper: ({ children }: { children: ReactNode }) => (
          <AudioProvider>{children}</AudioProvider>
        ),
      });

      await waitFor(() => {
        expect(result.current.isReady).toBe(true);
      });

      // Send a chunk
      result.current.voiceChannel.sendChunk({
        content: "AQIDBA==", // base64-encoded PCM
        sampleRate: 24000,
        channels: 1,
        bitDepth: 16,
      });

      await waitFor(() => {
        expect(result.current.voiceChannel.chunkCount).toBe(1);
      });

      // Verify postMessage was called
      const mockWorkletNode = (global.AudioWorkletNode as any).mock.results[0]
        .value;
      expect(mockWorkletNode.port.postMessage).toHaveBeenCalled();
    });

    describe("before the music has loaded", () => {
      const chunk = {
        content: "AQIDBA==",
        sampleRate: 24000,
        channels: 1,
        bitDepth: 16,
      };
      const sentToPlayer = () =>
        (global.AudioWorkletNode as any).mock.results[0].value.port.postMessage;

      /** Renders the provider while the download of the music goes on. */
      async function renderWhileLoading() {
        const download = vi
          .spyOn(global, "fetch")
          .mockReturnValue(new Promise(() => {}));
        const { result } = renderHook(() => useAudio(), {
          wrapper: AudioProvider,
        });
        await waitFor(() => {
          expect(download).toHaveBeenCalled();
        });
        return result;
      }

      it("plays the voice", async () => {
        // given
        const result = await renderWhileLoading();

        // when
        act(() => result.current.voiceChannel.sendChunk(chunk));

        // then
        expect(sentToPlayer()).toHaveBeenCalledOnce();
        expect(result.current.voiceChannel.chunkCount).toBe(1);
      });

      it("goes on loading the music after a broken chunk", async () => {
        // given
        const result = await renderWhileLoading();
        vi.mocked(global.atob).mockImplementation(() => {
          throw new Error("broken chunk");
        });

        // when
        act(() => result.current.voiceChannel.sendChunk(chunk));

        // then
        expect(result.current.error).toContain("broken chunk");
        expect(result.current.bgmChannel.state).toBe("loading");
      });

      it("plays the voice also when the music cannot load", async () => {
        // given
        vi.spyOn(global, "fetch").mockRejectedValue(new Error("offline"));
        const { result } = renderHook(() => useAudio(), {
          wrapper: AudioProvider,
        });
        await waitFor(() => {
          expect(result.current.bgmChannel.state).toBe("failed");
        });

        // when
        act(() => result.current.voiceChannel.sendChunk(chunk));

        // then
        expect(sentToPlayer()).toHaveBeenCalledOnce();
      });
    });

    it("leaves the music ready after a broken chunk", async () => {
      // given
      const { result } = renderHook(() => useAudio(), {
        wrapper: AudioProvider,
      });
      await waitFor(() => {
        expect(result.current.bgmChannel.state).toBe("ready");
      });
      vi.mocked(global.atob).mockImplementation(() => {
        throw new Error("broken chunk");
      });

      // when
      act(() =>
        result.current.voiceChannel.sendChunk({
          content: "AQIDBA==",
          sampleRate: 24000,
          channels: 1,
          bitDepth: 16,
        }),
      );

      // then
      expect(result.current.error).toContain("broken chunk");
      expect(result.current.bgmChannel.state).toBe("ready");
    });

    it("should increment chunkCount for each chunk sent", async () => {
      const { result } = renderHook(() => useAudio(), {
        wrapper: ({ children }: { children: ReactNode }) => (
          <AudioProvider>{children}</AudioProvider>
        ),
      });

      await waitFor(() => {
        expect(result.current.isReady).toBe(true);
      });

      const chunk = {
        content: "AQIDBA==",
        sampleRate: 24000,
        channels: 1,
        bitDepth: 16,
      };

      // Send 3 chunks
      result.current.voiceChannel.sendChunk(chunk);
      result.current.voiceChannel.sendChunk(chunk);
      result.current.voiceChannel.sendChunk(chunk);

      await waitFor(() => {
        expect(result.current.voiceChannel.chunkCount).toBe(3);
      });
    });

    it("should reset voice channel state", async () => {
      const { result } = renderHook(() => useAudio(), {
        wrapper: ({ children }: { children: ReactNode }) => (
          <AudioProvider>{children}</AudioProvider>
        ),
      });

      await waitFor(() => {
        expect(result.current.isReady).toBe(true);
      });

      // Send chunks
      const chunk = {
        content: "AQIDBA==",
        sampleRate: 24000,
        channels: 1,
        bitDepth: 16,
      };
      result.current.voiceChannel.sendChunk(chunk);

      await waitFor(() => {
        expect(result.current.voiceChannel.chunkCount).toBe(1);
      });

      // Reset
      result.current.voiceChannel.reset();

      await waitFor(() => {
        expect(result.current.voiceChannel.isPlaying).toBe(false);
        expect(result.current.voiceChannel.chunkCount).toBe(0);
      });
    });

    it("should send reset command to AudioWorklet on reset", async () => {
      const { result } = renderHook(() => useAudio(), {
        wrapper: ({ children }: { children: ReactNode }) => (
          <AudioProvider>{children}</AudioProvider>
        ),
      });

      await waitFor(() => {
        expect(result.current.isReady).toBe(true);
      });

      const mockWorkletNode = (global.AudioWorkletNode as any).mock.results[0]
        .value;
      vi.clearAllMocks();

      // Reset
      result.current.voiceChannel.reset();

      expect(mockWorkletNode.port.postMessage).toHaveBeenCalledWith({
        command: "reset",
      });
    });

    it("should handle AudioWorklet playback-started message", async () => {
      const { result } = renderHook(() => useAudio(), {
        wrapper: ({ children }: { children: ReactNode }) => (
          <AudioProvider>{children}</AudioProvider>
        ),
      });

      await waitFor(() => {
        expect(result.current.isReady).toBe(true);
      });

      // Simulate playback-started message from AudioWorklet
      const mockWorkletNode = (global.AudioWorkletNode as any).mock.results[0]
        .value;
      mockWorkletNode.port.onmessage?.(
        new MessageEvent("message", {
          data: { type: "playback-started" },
        }),
      );

      await waitFor(() => {
        expect(result.current.voiceChannel.isPlaying).toBe(true);
      });
    });

    it("should handle AudioWorklet playback-finished message", async () => {
      const { result } = renderHook(() => useAudio(), {
        wrapper: ({ children }: { children: ReactNode }) => (
          <AudioProvider>{children}</AudioProvider>
        ),
      });

      await waitFor(() => {
        expect(result.current.isReady).toBe(true);
      });

      const mockWorkletNode = (global.AudioWorkletNode as any).mock.results[0]
        .value;

      // Start playback
      result.current.voiceChannel.sendChunk({
        content: "AQIDBA==",
        sampleRate: 24000,
        channels: 1,
        bitDepth: 16,
      });
      mockWorkletNode.port.onmessage?.(
        new MessageEvent("message", {
          data: { type: "playback-started" },
        }),
      );

      await waitFor(() => {
        expect(result.current.voiceChannel.isPlaying).toBe(true);
        expect(result.current.voiceChannel.chunkCount).toBe(1);
      });

      // Finish playback
      mockWorkletNode.port.onmessage?.(
        new MessageEvent("message", {
          data: { type: "playback-finished", receivedChunks: 1 },
        }),
      );

      await waitFor(() => {
        expect(result.current.voiceChannel.isPlaying).toBe(false);
        expect(result.current.voiceChannel.chunkCount).toBe(0);
      });
    });

    it("keeps the next voice when the player says late that the last one is over", async () => {
      // given
      const { result } = renderHook(() => useAudio(), {
        wrapper: ({ children }: { children: ReactNode }) => (
          <AudioProvider>{children}</AudioProvider>
        ),
      });
      await waitFor(() => {
        expect(result.current.isReady).toBe(true);
      });
      const player = (global.AudioWorkletNode as any).mock.results[0].value;
      const playerSays = (data: object) =>
        player.port.onmessage(new MessageEvent("message", { data }));
      const { reset, sendChunk } = result.current.voiceChannel;
      const chunk = {
        content: "AQIDBA==",
        sampleRate: 24000,
        channels: 1,
        bitDepth: 16,
      };

      // when: the last voice ends while the first chunk of the next one is on its way
      act(() => {
        sendChunk(chunk);
        reset();
        sendChunk(chunk);
        playerSays({ type: "playback-started" });
        playerSays({ type: "playback-finished", receivedChunks: 1 });
      });

      // then
      expect(result.current.voiceChannel.isPlaying).toBe(false);
      expect(result.current.voiceChannel.chunkCount).toBe(1);

      // when
      act(() => {
        playerSays({ type: "playback-started" });
        playerSays({ type: "playback-finished", receivedChunks: 2 });
      });

      // then
      expect(result.current.voiceChannel.chunkCount).toBe(0);
    });

    it("should handle onComplete callback", async () => {
      const { result } = renderHook(() => useAudio(), {
        wrapper: ({ children }: { children: ReactNode }) => (
          <AudioProvider>{children}</AudioProvider>
        ),
      });

      await waitFor(() => {
        expect(result.current.isReady).toBe(true);
      });

      const metadata = {
        chunks: 10,
        bytes: 4096,
        sampleRate: 24000,
        duration: 1.5,
      };

      result.current.voiceChannel.onComplete(metadata);

      await waitFor(() => {
        expect(result.current.voiceChannel.lastCompletion).toEqual(metadata);
        expect(result.current.voiceChannel.isPlaying).toBe(false);
      });
    });
  });

  describe("BGM Channel", () => {
    it("should start with track 0", async () => {
      const { result } = renderHook(() => useAudio(), {
        wrapper: ({ children }: { children: ReactNode }) => (
          <AudioProvider>{children}</AudioProvider>
        ),
      });

      await waitFor(() => {
        expect(result.current.bgmChannel.currentTrack).toBe(0);
      });
    });

    it("should switch from track 0 to track 1", async () => {
      const { result } = renderHook(() => useAudio(), {
        wrapper: ({ children }: { children: ReactNode }) => (
          <AudioProvider>{children}</AudioProvider>
        ),
      });

      await waitFor(() => {
        expect(result.current.isReady).toBe(true);
      });

      result.current.bgmChannel.switchTrack(1);

      await waitFor(() => {
        expect(result.current.bgmChannel.currentTrack).toBe(1);
      });
    });

    it("should switch from track 1 back to track 0", async () => {
      const { result } = renderHook(() => useAudio(), {
        wrapper: ({ children }: { children: ReactNode }) => (
          <AudioProvider>{children}</AudioProvider>
        ),
      });

      await waitFor(() => {
        expect(result.current.isReady).toBe(true);
      });

      // Switch to track 1
      result.current.bgmChannel.switchTrack(1);

      await waitFor(() => {
        expect(result.current.bgmChannel.currentTrack).toBe(1);
      });

      // Switch back to track 0
      result.current.bgmChannel.switchTrack(0);

      await waitFor(() => {
        expect(result.current.bgmChannel.currentTrack).toBe(0);
      });
    });

    it("should apply crossfade when switching tracks", async () => {
      const { result } = renderHook(() => useAudio(), {
        wrapper: ({ children }: { children: ReactNode }) => (
          <AudioProvider>{children}</AudioProvider>
        ),
      });

      await waitFor(() => {
        expect(result.current.isReady).toBe(true);
      });

      const mockGain1 = (global.AudioContext as any).mock.results[0].value
        .createGain.mock.results[0].value;
      const mockGain2 = (global.AudioContext as any).mock.results[0].value
        .createGain.mock.results[1].value;

      result.current.bgmChannel.switchTrack(1);

      // Verify setTargetAtTime was called for crossfade
      expect(mockGain1.gain.setTargetAtTime).toHaveBeenCalled();
      expect(mockGain2.gain.setTargetAtTime).toHaveBeenCalled();
    });

    it("plays the track of the last call when two calls come at once", async () => {
      // given
      const { result } = renderHook(() => useAudio(), {
        wrapper: AudioProvider,
      });
      await waitFor(() => {
        expect(result.current.isReady).toBe(true);
      });

      // when
      act(() => {
        result.current.bgmChannel.switchTrack(1);
        result.current.bgmChannel.switchTrack(0);
      });

      // then
      expect(result.current.bgmChannel.currentTrack).toBe(0);
      expect(
        (
          global.AudioContext as any
        ).mock.results[0].value.createGain.mock.results.map(
          ({ value }: any) => value.gain.setTargetAtTime.mock.lastCall[0],
        ),
      ).toEqual([0.3, 0]);
    });

    it("starts silent in a hidden tab, and plays when the tab is shown", async () => {
      // given
      const hidden = vi.spyOn(document, "hidden", "get").mockReturnValue(true);

      // when
      const { result } = renderHook(() => useAudio(), {
        wrapper: AudioProvider,
      });
      await waitFor(() => {
        expect(result.current.isReady).toBe(true);
      });

      // then
      const [gain1, gain2] = (
        global.AudioContext as any
      ).mock.results[0].value.createGain.mock.results.map(
        ({ value }: any) => value.gain,
      );
      expect([gain1.value, gain2.value]).toEqual([0, 0]);

      // when
      hidden.mockReturnValue(false);
      document.dispatchEvent(new Event("visibilitychange"));

      // then
      expect(gain1.setTargetAtTime.mock.lastCall[0]).toBe(0.3);
      expect(gain2.setTargetAtTime.mock.lastCall[0]).toBe(0);
    });

    it("starts with the track that was chosen while the music loaded", async () => {
      // given: a download that ends only when the test says so
      let finishDownload = (_: unknown) => {};
      const download = vi.spyOn(global, "fetch").mockReturnValue(
        new Promise<any>((resolve) => {
          finishDownload = resolve;
        }),
      );
      const { result } = renderHook(() => useAudio(), {
        wrapper: AudioProvider,
      });
      await waitFor(() => {
        expect(download).toHaveBeenCalled();
      });
      expect(result.current.bgmChannel.state).toBe("loading");

      // when
      act(() => result.current.bgmChannel.switchTrack(1));

      // then
      expect(result.current.bgmChannel.currentTrack).toBe(1);

      // when
      finishDownload({ arrayBuffer: async () => new ArrayBuffer(8) });
      await waitFor(() => {
        expect(result.current.bgmChannel.state).toBe("ready");
      });

      // then
      expect(
        (
          global.AudioContext as any
        ).mock.results[0].value.createGain.mock.results.map(
          ({ value }: any) => value.gain.value,
        ),
      ).toEqual([0, 0.3]);
      expect(result.current.bgmChannel.currentTrack).toBe(1);
    });

    it("plays only the chosen track during and after a voice answer that follows the switch", async () => {
      const { result } = renderHook(() => useAudio(), {
        wrapper: ({ children }: { children: ReactNode }) => (
          <AudioProvider>{children}</AudioProvider>
        ),
      });
      await waitFor(() => {
        expect(result.current.isReady).toBe(true);
      });
      const audioContext = (global.AudioContext as any).mock.results[0].value;
      const volumes = () =>
        audioContext.createGain.mock.results.map(
          ({ value }: any) => value.gain.setTargetAtTime.mock.lastCall[0],
        );
      const voice = (type: string) =>
        act(() =>
          (global.AudioWorkletNode as any).mock.results[0].value.port.onmessage(
            new MessageEvent("message", { data: { type } }),
          ),
        );

      act(() => result.current.bgmChannel.switchTrack(1));
      expect(volumes()).toEqual([0, 0.3]);

      voice("playback-started");
      expect(volumes()).toEqual([0, 0.1]);

      voice("playback-finished");
      expect(volumes()).toEqual([0, 0.3]);

      voice("playback-started");
      act(() => result.current.voiceChannel.reset()); // The user stops the answer
      expect(volumes()).toEqual([0, 0.3]);
    });
  });

  describe("Cleanup", () => {
    it("should cleanup audio resources on unmount", async () => {
      const { unmount } = renderHook(() => useAudio(), {
        wrapper: ({ children }: { children: ReactNode }) => (
          <AudioProvider>{children}</AudioProvider>
        ),
      });

      await waitFor(() => {
        const mockContext = (global.AudioContext as any).mock.results[0].value;
        expect(mockContext.audioWorklet.addModule).toHaveBeenCalled();
      });

      const mockContext = (global.AudioContext as any).mock.results[0].value;
      const mockWorkletNode = (global.AudioWorkletNode as any).mock.results[0]
        .value;
      const mockSource1 = mockContext.createBufferSource.mock.results[0].value;
      const mockSource2 = mockContext.createBufferSource.mock.results[1].value;

      unmount();

      // Verify cleanup
      expect(mockSource1.stop).toHaveBeenCalled();
      expect(mockSource1.disconnect).toHaveBeenCalled();
      expect(mockSource2.stop).toHaveBeenCalled();
      expect(mockSource2.disconnect).toHaveBeenCalled();
      expect(mockWorkletNode.disconnect).toHaveBeenCalled();
      expect(mockContext.close).toHaveBeenCalled();
    });
  });
});
