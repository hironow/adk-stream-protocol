/** Decides which BIDI connection takes a request of the page. */

export type ConnectionChoice = "current" | "new" | "none";

/**
 * The server ends a call with its connection. So the user's verdict on a call goes only over the
 * connection that the call came from, while a new message can open the next one.
 */
export function chooseConnection(request: {
  isConnected: boolean;
  hadConnection: boolean;
  isNewMessage: boolean;
}): ConnectionChoice {
  if (request.isConnected) return "current";
  return request.hadConnection && !request.isNewMessage ? "none" : "new";
}
