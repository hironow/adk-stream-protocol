/**
 * Audio Context Provider
 *
 * 🔴 ADK BIDI Mode Only - Not compatible with SSE modes
 *
 * Manages global AudioWorklet instances for streaming audio playback.
 * Currently supports voice channel (PCM streaming from ADK BIDI mode).
 *
 * Dependencies:
 * - ADK BIDI Protocol (WebSocket PCM streaming)
 * - Web Audio API (AudioWorklet)
 * - /public/pcm-player-processor.js (AudioWorklet processor)
 *
 * Architecture:
 * - AudioWorklet for low-latency PCM streaming
 * - Ring buffer pattern (see /public/pcm-player-processor.js)
 * - Future extensibility: BGM, SFX channels, volume mixing
 *
 * Based on ADK official implementation:
 * https://github.com/google/adk-samples/blob/main/python/agents/bidi-demo/app/static/js/app.js
 */

"use client";

import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import type { BgmState } from "@/lib/core/bgm-track";
import { decideBgmVolumes } from "@/lib/core/bgm-volume";

export interface PCMChunk {
  content: string; // base64-encoded PCM data
  sampleRate: number;
  channels: number;
  bitDepth: number;
}

export interface AudioMetadata {
  chunks: number;
  bytes: number;
  sampleRate: number;
  duration: number;
}

export interface AudioContextValue {
  // Voice channel (PCM streaming)
  voiceChannel: {
    isPlaying: boolean;
    chunkCount: number;
    sendChunk: (chunk: PCMChunk) => void;
    reset: () => void;
    onComplete: (metadata: AudioMetadata) => void;
    lastCompletion: AudioMetadata | null;
  };

  // BGM channel
  bgmChannel: {
    state: BgmState;
    currentTrack: number; // 0: bgm.wav, 1: bgm2.wav. While the music loads: the one it starts with
    switchTrack: (track: number) => void;
  };

  // Future: SFX channel
  // sfxChannel: { ... }

  // Global audio context state
  isReady: boolean;
  error: string | null;
  needsUserActivation: boolean; // True when AudioContext is suspended and needs user gesture
  activate: () => Promise<void>; // Resume AudioContext after user gesture
}

const AudioContext = createContext<AudioContextValue | null>(null);

export function useAudio() {
  const context = useContext(AudioContext);
  if (!context) {
    throw new Error("useAudio must be used within AudioProvider");
  }
  return context;
}

interface AudioProviderProps {
  children: ReactNode;
}

export function AudioProvider({ children }: AudioProviderProps) {
  const [isReady, setIsReady] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isPlaying, setIsPlaying] = useState(false);
  const [chunkCount, setChunkCount] = useState(0);
  const [bgmState, setBgmState] = useState<BgmState>("loading");
  const [currentBgmTrack, setCurrentBgmTrack] = useState(0);
  const [lastCompletion, setLastCompletion] = useState<AudioMetadata | null>(
    null,
  );
  const [needsUserActivation, setNeedsUserActivation] = useState(false);

  // Web Audio API instances
  const audioContextRef = useRef<AudioContext | null>(null);
  const audioWorkletNodeRef = useRef<AudioWorkletNode | null>(null);

  // Dual BGM system for crossfade switching
  const bgmSource1Ref = useRef<AudioBufferSourceNode | null>(null);
  const bgmGain1Ref = useRef<GainNode | null>(null);
  const bgmSource2Ref = useRef<AudioBufferSourceNode | null>(null);
  const bgmGain2Ref = useRef<GainNode | null>(null);
  const bgmBuffer1Ref = useRef<AudioBuffer | null>(null);
  const bgmBuffer2Ref = useRef<AudioBuffer | null>(null);
  const currentBgmTrackRef = useRef(0); // Track current BGM for visibility handler
  const isPlayingRef = useRef(false); // Track playing state for visibility handler
  const sentChunksRef = useRef(0); // All chunks that the player got or will get

  /** The volumes that the two tracks should have now. */
  const bgmVolumes = useCallback(
    () =>
      decideBgmVolumes({
        chosen: currentBgmTrackRef.current,
        speaking: isPlayingRef.current,
        hidden: document.hidden,
      }),
    [],
  );

  /** Moves both tracks to the volume they should have now. A small time constant is a quick fade. */
  const fadeBgm = useCallback(
    (timeConstant: number) => {
      const now = audioContextRef.current?.currentTime ?? 0;
      const [volume1, volume2] = bgmVolumes();
      bgmGain1Ref.current?.gain.setTargetAtTime(volume1, now, timeConstant);
      bgmGain2Ref.current?.gain.setTargetAtTime(volume2, now, timeConstant);
    },
    [bgmVolumes],
  );

  // Initialize AudioWorklet on mount
  useEffect(() => {
    let mounted = true;

    const initAudioWorklet = async () => {
      try {
        // console.log("[AudioContext] Initializing AudioWorklet...");

        // Create AudioContext with 24kHz sample rate (Gemini output format)
        const audioContext = new window.AudioContext({ sampleRate: 24000 });
        audioContextRef.current = audioContext;

        // Load AudioWorklet processor module
        await audioContext.audioWorklet.addModule("/pcm-player-processor.js");
        if (!mounted) return; // The clean-up has closed this AudioContext

        // Create AudioWorklet node for voice channel
        const audioWorkletNode = new AudioWorkletNode(
          audioContext,
          "pcm-player-processor",
        );

        // Listen for playback state messages from AudioWorklet
        audioWorkletNode.port.onmessage = (event) => {
          if (event.data.type === "playback-started") {
            // console.log("[AudioContext] Playback started - ducking BGM");
            if (mounted) {
              setIsPlaying(true);
              isPlayingRef.current = true;
              fadeBgm(0.15);
            }
          } else if (event.data.type === "playback-finished") {
            // console.log("[AudioContext] Playback finished - restoring BGM");
            if (mounted) {
              setIsPlaying(false);
              isPlayingRef.current = false;
              // Otherwise a chunk of the next voice is on its way to the player
              const { receivedChunks } = event.data;
              if (receivedChunks === sentChunksRef.current) setChunkCount(0);
              fadeBgm(0.3);
            }
          }
        };

        // Connect to audio destination (speakers)
        audioWorkletNode.connect(audioContext.destination);

        // The voice does not wait for the music, which is large and can fail to load
        audioWorkletNodeRef.current = audioWorkletNode;

        // Load both BGM tracks
        // console.log("[AudioContext] Loading BGM tracks...");
        const [response1, response2] = await Promise.all([
          fetch("/bgm.wav"),
          fetch("/bgm2.wav"),
        ]);
        const [arrayBuffer1, arrayBuffer2] = await Promise.all([
          response1.arrayBuffer(),
          response2.arrayBuffer(),
        ]);
        if (!mounted) return;
        const [audioBuffer1, audioBuffer2] = await Promise.all([
          audioContext.decodeAudioData(arrayBuffer1),
          audioContext.decodeAudioData(arrayBuffer2),
        ]);
        if (!mounted) return;

        // Store buffers for track switching
        bgmBuffer1Ref.current = audioBuffer1;
        bgmBuffer2Ref.current = audioBuffer2;

        // Both tracks run all the time, and only their volumes change
        const [volume1, volume2] = bgmVolumes();

        // Create BGM Track 1
        const bgmSource1 = audioContext.createBufferSource();
        bgmSource1.buffer = audioBuffer1;
        bgmSource1.loop = true;

        const bgmGain1 = audioContext.createGain();
        bgmGain1.gain.value = volume1;

        // Connect: BGM1 -> Gain1 -> Destination
        bgmSource1.connect(bgmGain1);
        bgmGain1.connect(audioContext.destination);

        // Start BGM Track 1
        bgmSource1.start(0);

        // Create BGM Track 2
        const bgmSource2 = audioContext.createBufferSource();
        bgmSource2.buffer = audioBuffer2;
        bgmSource2.loop = true;

        const bgmGain2 = audioContext.createGain();
        bgmGain2.gain.value = volume2;

        // Connect: BGM2 -> Gain2 -> Destination
        bgmSource2.connect(bgmGain2);
        bgmGain2.connect(audioContext.destination);

        // Start BGM Track 2
        bgmSource2.start(0);

        if (mounted) {
          bgmSource1Ref.current = bgmSource1;
          bgmGain1Ref.current = bgmGain1;
          bgmSource2Ref.current = bgmSource2;
          bgmGain2Ref.current = bgmGain2;
          setIsReady(true);
          setBgmState("ready");

          // Check if AudioContext is suspended (browser autoplay policy)
          if (audioContext.state === "suspended") {
            console.log(
              "[AudioContext] AudioContext is suspended - user activation required",
            );
            setNeedsUserActivation(true);
          }
        }
      } catch (err) {
        console.error("[AudioContext] Failed to initialize AudioWorklet:", err);
        if (mounted) {
          setBgmState("failed");
          setError(
            `Failed to initialize audio: ${err instanceof Error ? err.message : String(err)}`,
          );
        }
      }
    };

    initAudioWorklet();

    // Add visibility change handler for BGM
    const handleVisibilityChange = () => {
      fadeBgm(document.hidden ? 0.1 : 0.3);
    };

    // Add event listener
    document.addEventListener("visibilitychange", handleVisibilityChange);

    // Cleanup on unmount
    return () => {
      mounted = false;
      document.removeEventListener("visibilitychange", handleVisibilityChange);
      if (bgmSource1Ref.current) {
        bgmSource1Ref.current.stop();
        bgmSource1Ref.current.disconnect();
        bgmSource1Ref.current = null;
      }
      if (bgmGain1Ref.current) {
        bgmGain1Ref.current.disconnect();
        bgmGain1Ref.current = null;
      }
      if (bgmSource2Ref.current) {
        bgmSource2Ref.current.stop();
        bgmSource2Ref.current.disconnect();
        bgmSource2Ref.current = null;
      }
      if (bgmGain2Ref.current) {
        bgmGain2Ref.current.disconnect();
        bgmGain2Ref.current = null;
      }
      if (audioWorkletNodeRef.current) {
        audioWorkletNodeRef.current.disconnect();
        audioWorkletNodeRef.current = null;
      }
      if (audioContextRef.current) {
        audioContextRef.current.close();
        audioContextRef.current = null;
      }
    };
  }, [bgmVolumes, fadeBgm]);

  // Voice channel methods
  const sendChunk = useCallback((chunk: PCMChunk) => {
    const audioWorkletNode = audioWorkletNodeRef.current;
    const audioContext = audioContextRef.current;

    if (!audioWorkletNode || !audioContext) {
      console.warn("[AudioContext] AudioWorklet not ready, skipping chunk");
      return;
    }

    try {
      // Resume audio context if suspended (browser autoplay policy)
      if (audioContext.state === "suspended") {
        audioContext.resume().then(() => {
          console.log("[AudioContext] AudioContext resumed");
        });
      }

      // Decode base64 PCM data
      const binaryString = atob(chunk.content);
      const bytes = new Uint8Array(binaryString.length);
      for (let i = 0; i < binaryString.length; i++) {
        bytes[i] = binaryString.charCodeAt(i);
      }

      // Convert to Int16Array (16-bit PCM)
      const int16Array = new Int16Array(bytes.buffer);

      // Send to AudioWorklet ring buffer via MessagePort
      audioWorkletNode.port.postMessage(int16Array.buffer, [int16Array.buffer]);

      sentChunksRef.current++;

      // Update chunk count (isPlaying is managed by AudioWorklet notifications)
      setChunkCount((prev) => prev + 1);
    } catch (err) {
      console.error("[AudioContext] Error sending chunk:", err);
      setError(
        `Error processing audio: ${err instanceof Error ? err.message : String(err)}`,
      );
    }
  }, []);

  const reset = useCallback(() => {
    // console.log("[AudioContext] Resetting voice channel");

    // Reset state first
    setIsPlaying(false);
    isPlayingRef.current = false;
    setChunkCount(0);

    // Then reset AudioWorklet buffer
    if (audioWorkletNodeRef.current) {
      audioWorkletNodeRef.current.port.postMessage({ command: "reset" });
    }
    fadeBgm(0.3);
  }, [fadeBgm]);

  const handleAudioComplete = useCallback((metadata: AudioMetadata) => {
    setLastCompletion(metadata);
    setIsPlaying(false);
    isPlayingRef.current = false;
  }, []); // Empty deps - uses only setState and refs

  // Audio activation method (for browser autoplay policy)
  const activate = useCallback(async () => {
    const audioContext = audioContextRef.current;
    if (!audioContext) {
      console.warn(
        "[AudioContext] Cannot activate - AudioContext not initialized",
      );
      return;
    }

    if (audioContext.state === "suspended") {
      console.log("[AudioContext] Activating AudioContext after user gesture");
      await audioContext.resume();
      setNeedsUserActivation(false);
      console.log("[AudioContext] AudioContext activated successfully");
    }
  }, []); // Empty deps - uses only ref and setState

  // BGM channel methods
  const switchTrack = useCallback(
    (track: number) => {
      setCurrentBgmTrack(track);
      currentBgmTrackRef.current = track;
      fadeBgm(0.6);
    },
    [fadeBgm],
  );

  const value: AudioContextValue = useMemo(
    () => ({
      voiceChannel: {
        isPlaying,
        chunkCount,
        sendChunk,
        reset,
        onComplete: handleAudioComplete,
        lastCompletion,
      },
      bgmChannel: {
        state: bgmState,
        currentTrack: currentBgmTrack,
        switchTrack,
      },
      isReady,
      error,
      needsUserActivation,
      activate,
    }),
    [
      isPlaying,
      chunkCount,
      sendChunk,
      reset,
      handleAudioComplete,
      lastCompletion,
      bgmState,
      currentBgmTrack,
      switchTrack,
      isReady,
      error,
      needsUserActivation,
      activate,
    ],
  );

  return (
    <AudioContext.Provider value={value}>{children}</AudioContext.Provider>
  );
}
