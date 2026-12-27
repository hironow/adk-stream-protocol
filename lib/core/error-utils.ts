/**
 * Error utility functions for handling API errors
 */

/**
 * Error types that can occur in the application
 */
export enum ErrorType {
  RATE_LIMIT = "RATE_LIMIT",
  NETWORK = "NETWORK",
  VALIDATION = "VALIDATION",
  AUTHENTICATION = "AUTHENTICATION",
  UNKNOWN = "UNKNOWN",
}

/**
 * Checks if an error is a rate limit error
 * Rate limit errors can be identified by:
 * - HTTP status code 429
 * - Error message containing "RESOURCE_EXHAUSTED"
 * - Error message containing "quota exceeded" or "rate limit"
 */
export function isRateLimitError(error: Error | unknown): boolean {
  if (!error) return false;

  const errorMessage =
    error instanceof Error
      ? error.message.toLowerCase()
      : String(error).toLowerCase();

  // Check for common rate limit indicators
  const rateLimitIndicators = [
    "resource_exhausted",
    "resource exhausted",
    "quota exceeded",
    "rate limit",
    "429",
    "too many requests",
  ];

  return rateLimitIndicators.some((indicator) =>
    errorMessage.includes(indicator),
  );
}

/**
 * Classify error type
 */
export function classifyError(error: Error | unknown): ErrorType {
  if (!error) return ErrorType.UNKNOWN;

  if (isRateLimitError(error)) {
    return ErrorType.RATE_LIMIT;
  }

  const errorMessage =
    error instanceof Error
      ? error.message.toLowerCase()
      : String(error).toLowerCase();

  if (
    errorMessage.includes("network") ||
    errorMessage.includes("fetch") ||
    errorMessage.includes("connection")
  ) {
    return ErrorType.NETWORK;
  }

  if (
    errorMessage.includes("validation") ||
    errorMessage.includes("invalid") ||
    errorMessage.includes("422")
  ) {
    return ErrorType.VALIDATION;
  }

  if (
    errorMessage.includes("unauthorized") ||
    errorMessage.includes("401") ||
    errorMessage.includes("403")
  ) {
    return ErrorType.AUTHENTICATION;
  }

  return ErrorType.UNKNOWN;
}

const AMOUNT = /(\d+(?:\.\d+)?)\s*(hours?|minutes?|seconds?|[hms])(?![a-z])/gi;
const WAITING_TIME = new RegExp(`retry.*?((?:${AMOUNT.source}\\s*)+)`, "i");

/**
 * Extract the time to wait before a retry, such as "30 seconds" or "1h2m3.5s".
 * Returns whole seconds, rounded up, or null when the error names no time to wait for
 */
export function getRetryAfter(error: Error | unknown): number | null {
  if (!error) return null;

  const errorMessage = error instanceof Error ? error.message : String(error);
  const waitingTime = errorMessage.match(WAITING_TIME)?.[1] ?? "";

  let seconds = 0;
  for (const [, value, unit] of waitingTime.matchAll(AMOUNT)) {
    seconds += Number(value) * secondsPer(unit);
  }
  return Math.ceil(seconds) || null;
}

function secondsPer(unit: string): number {
  switch (unit[0].toLowerCase()) {
    case "h":
      return 3600;
    case "m":
      return 60;
    default:
      return 1;
  }
}
