import { describe, expect, it } from "vitest";
import {
  classifyError,
  ErrorType,
  getRetryAfter,
  isRateLimitError,
} from "../../../core/error-utils";

describe("isRateLimitError", () => {
  it.each([
    "RESOURCE_EXHAUSTED",
    "Resource exhausted",
    "Quota exceeded for this model",
    "Rate limit reached",
    "HTTP 429",
    "Too Many Requests",
  ])("recognizes %s", (message) => {
    expect(isRateLimitError(new Error(message))).toBe(true);
    expect(isRateLimitError(message)).toBe(true);
  });

  it.each([
    undefined,
    null,
    "",
    new Error("Network down"),
  ])("does not take %s for a rate limit", (error) => {
    expect(isRateLimitError(error)).toBe(false);
  });
});

describe("classifyError", () => {
  it.each([
    ["HTTP 429", ErrorType.RATE_LIMIT],
    ["Network down", ErrorType.NETWORK],
    ["Failed to fetch", ErrorType.NETWORK],
    ["Connection closed", ErrorType.NETWORK],
    ["Validation failed", ErrorType.VALIDATION],
    ["Invalid argument", ErrorType.VALIDATION],
    ["HTTP 422", ErrorType.VALIDATION],
    ["Unauthorized", ErrorType.AUTHENTICATION],
    ["HTTP 401", ErrorType.AUTHENTICATION],
    ["HTTP 403", ErrorType.AUTHENTICATION],
    ["Something else", ErrorType.UNKNOWN],
  ])("puts %s into %s", (message, type) => {
    expect(classifyError(new Error(message))).toBe(type);
    expect(classifyError(message)).toBe(type);
  });

  it("puts a missing error into UNKNOWN", () => {
    expect(classifyError(undefined)).toBe(ErrorType.UNKNOWN);
  });
});

describe("getRetryAfter", () => {
  it.each([
    ["Retry after 30 seconds", 30],
    ["Please retry in 2 minutes", 120],
    ["Retry in 1 hour", 3600],
    ["Retry in 1.5 seconds", 2],
    ["Please retry in 36.452389921s.", 37],
    ["Please retry in 14h23m5.1s.", 51786],
    ["Please retry in 1 minute 10 seconds", 70],
  ])("reads the seconds from %s", (message, seconds) => {
    expect(getRetryAfter(new Error(message))).toBe(seconds);
    expect(getRetryAfter(message)).toBe(seconds);
  });

  it.each([
    undefined,
    "Too many requests",
    "Wait 30 seconds",
    "Retry in 0 seconds",
    "Please retry in 500ms",
  ])("returns null for %s", (error) => {
    expect(getRetryAfter(error)).toBeNull();
  });
});
