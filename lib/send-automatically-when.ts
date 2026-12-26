/**
 * Runs the auto-send rule (lib/core/auto-send-decision.ts) for BIDI and SSE.
 * Keeps which approvals were sent, logs the answer, and never throws.
 */

import { decideAutoSend } from "./core/auto-send-decision";
import { getFrontendExecuteToolNames } from "./tool-utils";
import type { UIMessageFromAISDKv6 } from "./utils";

export interface SendAutomaticallyWhenOptions {
  messages: UIMessageFromAISDKv6[];
  mode?: "bidi" | "sse" | "unknown"; // Optional mode for state separation
}

// Infinite loop prevention: the approvals that were already sent
const sentApprovalStates = new Set<string>();

/**
 * Clear sent approval states when switching modes.
 * Prevents stale state from causing issues after mode transition.
 */
export function clearSentApprovalStates(): void {
  sentApprovalStates.clear();
}

/**
 * Whether the chat should call sendMessages() now.
 *
 * @param options - Messages to analyze
 * @param log - Logging function for mode-specific prefixes
 */
export function sendAutomaticallyWhenCore(
  { messages, mode = "unknown" }: SendAutomaticallyWhenOptions,
  log: (message: string) => void,
): boolean {
  try {
    const decision = decideAutoSend({
      mode,
      message: messages[messages.length - 1],
      sentApprovals: [...sentApprovalStates],
      frontendTools: getFrontendExecuteToolNames(),
    });
    log(`send=${decision.send}, reason=${decision.reason}`);
    for (const key of decision.forget) {
      sentApprovalStates.delete(key);
    }
    for (const key of decision.remember) {
      sentApprovalStates.add(key);
    }
    return decision.send;
  } catch (error) {
    // Error safety: Return false to prevent infinite loops
    console.error("Error in sendAutomaticallyWhen:", error);
    return false;
  }
}
