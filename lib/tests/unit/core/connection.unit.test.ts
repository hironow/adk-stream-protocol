/** Which BIDI connection takes a request of the page. */

import { describe, expect, it } from "vitest";
import { chooseConnection } from "@/lib/core/connection";

const MESSAGE = { isNewMessage: true };
const VERDICT = { isNewMessage: false };
const OPEN = { isConnected: true, hadConnection: true };
const CLOSED = { isConnected: false, hadConnection: true };
const NEVER_OPENED = { isConnected: false, hadConnection: false };

describe("chooseConnection", () => {
  it.each([
    MESSAGE,
    VERDICT,
  ])("takes the open connection (new message: $isNewMessage)", (request) => {
    expect(chooseConnection({ ...request, ...OPEN })).toBe("current");
  });

  it("opens the next connection for a message", () => {
    expect(chooseConnection({ ...MESSAGE, ...CLOSED })).toBe("new");
  });

  it("has none for a verdict when the connection of its call is closed", () => {
    expect(chooseConnection({ ...VERDICT, ...CLOSED })).toBe("none");
  });

  it.each([
    MESSAGE,
    VERDICT,
  ])("opens the first connection (new message: $isNewMessage)", (request) => {
    expect(chooseConnection({ ...request, ...NEVER_OPENED })).toBe("new");
  });
});
