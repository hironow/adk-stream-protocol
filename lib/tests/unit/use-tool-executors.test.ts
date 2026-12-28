/**
 * Tool Executors Unit Tests
 *
 * Tests for tool executor functions and registry.
 * Hook integration is tested via E2E tests.
 *
 * @vitest-environment jsdom
 */

import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  executeChangeBgm,
  executeGetLocation,
  getToolExecutor,
  hasToolExecutor,
  registerToolExecutor,
  resetToolExecutors,
  type ToolExecutorDependencies,
  type ToolExecutorResult,
} from "../../hooks/use-tool-executors";

describe("use-tool-executors", () => {
  describe("Executor Registry", () => {
    beforeEach(() => {
      resetToolExecutors();
    });

    describe("hasToolExecutor", () => {
      it("returns true for built-in executors", () => {
        expect(hasToolExecutor("get_location")).toBe(true);
        expect(hasToolExecutor("change_bgm")).toBe(true);
      });

      it("returns false for unregistered executors", () => {
        expect(hasToolExecutor("unknown_tool")).toBe(false);
        expect(hasToolExecutor("process_payment")).toBe(false);
      });
    });

    describe("getToolExecutor", () => {
      it("returns executor for registered tools", () => {
        const executor = getToolExecutor("get_location");
        expect(executor).toBeDefined();
        expect(typeof executor).toBe("function");
      });

      it("returns undefined for unregistered tools", () => {
        const executor = getToolExecutor("unknown_tool");
        expect(executor).toBeUndefined();
      });
    });

    describe("registerToolExecutor", () => {
      it("registers a new executor", () => {
        const customExecutor = async () => ({
          success: true,
          output: { custom: "data" },
        });

        registerToolExecutor("custom_tool", customExecutor);

        expect(hasToolExecutor("custom_tool")).toBe(true);
        expect(getToolExecutor("custom_tool")).toBe(customExecutor);
      });

      it("overwrites existing executor", () => {
        const newExecutor = async () => ({
          success: true,
          output: { replaced: true },
        });

        registerToolExecutor("get_location", newExecutor);

        expect(getToolExecutor("get_location")).toBe(newExecutor);
      });
    });

    describe("resetToolExecutors", () => {
      it("clears custom executors and restores defaults", () => {
        // Register custom executor
        registerToolExecutor("custom_tool", async () => ({
          success: true,
          output: {},
        }));
        expect(hasToolExecutor("custom_tool")).toBe(true);

        // Reset
        resetToolExecutors();

        // Custom should be gone
        expect(hasToolExecutor("custom_tool")).toBe(false);

        // Defaults should remain
        expect(hasToolExecutor("get_location")).toBe(true);
        expect(hasToolExecutor("change_bgm")).toBe(true);
      });
    });
  });

  describe("executeGetLocation", () => {
    it("returns location data on success", async () => {
      // Mock navigator.geolocation
      const mockPosition = {
        coords: {
          latitude: 35.6762,
          longitude: 139.6503,
          accuracy: 20,
        },
        timestamp: Date.now(),
      };

      const getCurrentPositionMock = vi.fn((success) => {
        success(mockPosition);
      });

      vi.stubGlobal("navigator", {
        geolocation: {
          getCurrentPosition: getCurrentPositionMock,
        },
      });

      const result = await executeGetLocation();

      expect(result.success).toBe(true);
      expect(result.output).toEqual({
        latitude: 35.6762,
        longitude: 139.6503,
        accuracy: 20,
        timestamp: mockPosition.timestamp,
      });

      vi.unstubAllGlobals();
    });

    it("returns error on geolocation failure", async () => {
      const getCurrentPositionMock = vi.fn((_success, error) => {
        error(new Error("User denied geolocation"));
      });

      vi.stubGlobal("navigator", {
        geolocation: {
          getCurrentPosition: getCurrentPositionMock,
        },
      });

      const result = await executeGetLocation();

      expect(result.success).toBe(false);
      expect(result.error).toBe("User denied geolocation");

      vi.unstubAllGlobals();
    });

    it("handles non-Error rejection", async () => {
      const getCurrentPositionMock = vi.fn((_success, error) => {
        error("String error");
      });

      vi.stubGlobal("navigator", {
        geolocation: {
          getCurrentPosition: getCurrentPositionMock,
        },
      });

      const result = await executeGetLocation();

      expect(result.success).toBe(false);
      expect(result.error).toBe("Geolocation failed");

      vi.unstubAllGlobals();
    });
  });

  describe("executeChangeBgm", () => {
    it.each([
      { track: 1, state: "ready", index: 0 },
      { track: 2, state: "ready", index: 1 },
      { track: 2, state: "loading", index: 1 },
    ] as const)("chooses track $track while the music is $state", async ({
      track,
      state,
      index,
    }) => {
      const bgmChannel = { state, currentTrack: 0, switchTrack: vi.fn() };

      const result = await executeChangeBgm({ track }, { bgmChannel });

      expect(result).toEqual({
        success: true,
        output: { track, message: expect.stringContaining(`rack ${track}`) },
      });
      expect(bgmChannel.switchTrack.mock.calls).toEqual([[index]]);
    });

    it.each([
      { track: 3, state: "ready" },
      { track: 2, state: "failed" },
    ] as const)("leaves the music alone for track $track while it is $state", async ({
      track,
      state,
    }) => {
      const bgmChannel = { state, currentTrack: 0, switchTrack: vi.fn() };

      const result = await executeChangeBgm({ track }, { bgmChannel });

      expect(result).toEqual({ success: false, error: expect.any(String) });
      expect(bgmChannel.switchTrack).not.toHaveBeenCalled();
    });
  });

  describe("Custom Executor Integration", () => {
    beforeEach(() => {
      resetToolExecutors();
    });

    it("custom executor receives input and deps correctly", async () => {
      const customExecutor = vi.fn(
        async (
          input: Record<string, unknown>,
          deps: ToolExecutorDependencies,
        ): Promise<ToolExecutorResult> => {
          return {
            success: true,
            output: {
              receivedInput: input,
              hasBgmChannel: !!deps.bgmChannel,
            },
          };
        },
      );

      registerToolExecutor("test_tool", customExecutor);

      const executor = getToolExecutor("test_tool");
      expect(executor).toBeDefined();

      const deps: ToolExecutorDependencies = {
        bgmChannel: { currentTrack: 0, switchTrack: vi.fn() },
      };

      const result = await executor!({ foo: "bar" }, deps);

      expect(customExecutor).toHaveBeenCalledWith({ foo: "bar" }, deps);
      expect(result.success).toBe(true);
      expect(result.output).toEqual({
        receivedInput: { foo: "bar" },
        hasBgmChannel: true,
      });
    });

    it("custom executor can return error", async () => {
      const failingExecutor = async (): Promise<ToolExecutorResult> => {
        return {
          success: false,
          error: "Custom error message",
        };
      };

      registerToolExecutor("failing_tool", failingExecutor);

      const executor = getToolExecutor("failing_tool");
      const result = await executor!({}, {});

      expect(result.success).toBe(false);
      expect(result.error).toBe("Custom error message");
    });
  });
});
