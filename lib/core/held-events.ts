/**
 * Decides what the next stream gets of the events that came while no stream was open:
 * a request for approval closes the stream, and the backend goes on (ADR 0011).
 */

export interface HeldEvent {
  /** The type of the chunk, or "[DONE]" */
  type: string;
  toolCallId?: string;
}

export interface NextStream {
  /** The call that the user was asked about last */
  requestedCall: string | undefined;
  /** The user wrote a message, instead of answering the request */
  isNewMessage: boolean;
}

function endsTurn({ type }: HeldEvent): boolean {
  return type === "finish" || type === "[DONE]";
}

export function eventsForNextStream<E extends HeldEvent>(
  held: readonly E[],
  { requestedCall, isNewMessage }: NextStream,
): E[] {
  const callsWithResult = held
    .filter((event) => event.type.startsWith("tool-output-"))
    .map((event) => event.toolCallId);
  // The backend takes no verdict on a call that has its result, so it sends nothing more
  const isAnswered = !isNewMessage && callsWithResult.includes(requestedCall);
  const lastContent = held.findLastIndex((event) => !endsTurn(event));

  return held.filter((event, index) => {
    if (endsTurn(event)) {
      // A model can end its turn right after a tool call: that would end the stream too early
      return isAnswered && index > lastContent;
    }
    // Nobody waits for a verdict on a call that timed out
    if (event.type !== "tool-approval-request") return true;
    return !callsWithResult.includes(event.toolCallId);
  });
}
