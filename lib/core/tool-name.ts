/** Whether a message part is a tool call: the same rule as `isToolUIPart` of the AI SDK. */
export function isToolPart(part: { type: string }): boolean {
  return part.type.startsWith("tool-") || part.type === "dynamic-tool";
}

/** The tool's name, from `toolName` or from a type such as "tool-get_location". */
export function extractToolName(
  part: { type?: string; toolName?: string },
  fallback = "",
): string {
  if (part.toolName) {
    return part.toolName;
  }
  if (part.type?.startsWith("tool-")) {
    return part.type.slice(5);
  }
  return fallback;
}
