/** Decides what becomes of the voice of an answer when the user goes on. */

export type UserStep =
  | "stops-answer"
  | "sends-message"
  /** On a call that waits for approval: the same answer goes on */
  | "gives-verdict";

export function decideVoice(step: UserStep, isSilent: boolean) {
  if (step === "gives-verdict") return { endsNow: false, isSilent };
  return { endsNow: true, isSilent: step === "stops-answer" };
}
