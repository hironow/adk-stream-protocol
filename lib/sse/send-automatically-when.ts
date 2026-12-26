/**
 * SSE Mode - sendAutomaticallyWhen
 *
 * Wrapper for core sendAutomaticallyWhen logic with SSE-specific logging.
 * See lib/send-automatically-when.ts for implementation details.
 */

import {
  type SendAutomaticallyWhenOptions,
  sendAutomaticallyWhenCore,
} from "@/lib/send-automatically-when";

export type { SendAutomaticallyWhenOptions };

/**
 * SSE mode auto-send decision logic.
 * See lib/send-automatically-when.ts for detailed documentation.
 */
export function sendAutomaticallyWhen(
  options: SendAutomaticallyWhenOptions,
): boolean {
  return sendAutomaticallyWhenCore({ ...options, mode: "sse" }, (message) =>
    console.log(`[SSE sendAutomaticallyWhen] ${message}`),
  );
}
