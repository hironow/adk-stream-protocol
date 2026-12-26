import { useToolExecutors } from "@/lib/hooks/use-tool-executors";
import { extractToolName } from "@/lib/tool-utils";

/**
 * Tool invocation state for UI display.
 * Uses AI SDK v6's DynamicToolUIPart type which handles all tool states:
 * - input-streaming, input-available, output-available, output-error
 * - approval-requested, approval-responded
 */
interface ToolInvocationProps {
  // biome-ignore lint/suspicious/noExplicitAny: Testing type issue
  toolInvocation: any;
  addToolApprovalResponse?: (response: {
    id: string;
    approved: boolean;
    reason?: string;
  }) => void;
  // addToolOutput: Used for both SSE and BIDI modes
  // - SSE mode: Triggers HTTP request to backend
  // - BIDI mode: Transport layer converts to WebSocket message
  // Transport internals handle mode-specific behavior via sendAutomaticallyWhen
  addToolOutput?: (response: {
    tool: string;
    toolCallId: string;
    output: unknown;
  }) => void;
}

export function ToolInvocationComponent({
  toolInvocation,
  addToolApprovalResponse,
  addToolOutput,
}: ToolInvocationProps) {
  // Tool executors for Frontend Execute pattern (ADR 0005)
  const { execute, isExecutorAvailable } = useToolExecutors();

  // Extract toolName from type (e.g., "tool-change_bgm" -> "change_bgm")
  const toolName = extractToolName(toolInvocation, "unknown");

  // ADK RequestConfirmation is handled by state === "approval-requested" (ADR 0002)
  // The adk_request_confirmation tool is never sent to frontend (only tool-approval-request events)

  const { state } = toolInvocation;

  // Tool call states: input-streaming, input-available, output-available, output-error, approval-requested, approval-responded
  const getStateColor = () => {
    switch (state) {
      case "approval-requested":
        return "#a855f7"; // purple
      case "approval-responded":
        return "#6366f1"; // indigo
      case "input-streaming":
        return "#3b82f6"; // blue
      case "input-available":
        return "#f59e0b"; // amber
      case "output-available":
        return "#10b981"; // green
      case "output-error":
        return "#ef4444"; // red
      default:
        return "#6b7280"; // gray
    }
  };

  const getStateLabel = () => {
    switch (state) {
      case "approval-requested":
        return "Approval Required";
      case "approval-responded":
        return "Processing Approval...";
      case "input-streaming":
        return "Preparing...";
      case "input-available":
        return "Executing...";
      case "output-available":
        return "Completed";
      case "output-error":
        return "Failed";
      default:
        return "Unknown";
    }
  };

  return (
    <div
      style={{
        margin: "0.75rem 0",
        padding: "0.75rem",
        borderRadius: "6px",
        border: `1px solid ${getStateColor()}`,
        background: "#0a0a0a",
      }}
    >
      {/* Header */}
      <div
        style={{
          display: "flex",
          alignItems: "center",
          gap: "0.5rem",
          marginBottom: "0.5rem",
        }}
        data-testid="tool-invocation-header"
      >
        <div
          style={{
            width: "8px",
            height: "8px",
            borderRadius: "50%",
            background: getStateColor(),
          }}
        />
        <span
          style={{ fontWeight: 600, color: getStateColor() }}
          data-testid="tool-name"
        >
          {toolName}
        </span>
        <span
          style={{ fontSize: "0.875rem", color: "#999" }}
          data-testid="tool-state"
        >
          {getStateLabel()}
        </span>
      </div>

      {/* Approval UI (ADR 0002 - Server Execute Pattern) */}
      {state === "approval-requested" &&
        "approval" in toolInvocation &&
        toolInvocation.approval && (
          <div style={{ marginBottom: "0.5rem" }}>
            <div
              style={{
                fontSize: "0.875rem",
                color: "#d1d5db",
                marginBottom: "0.5rem",
              }}
            >
              This tool requires your approval to execute:
            </div>
            <div
              style={{
                display: "flex",
                gap: "0.5rem",
                marginTop: "0.75rem",
              }}
            >
              <button
                type="button"
                data-testid="tool-approve-button"
                onClick={async () => {
                  // CRITICAL: Always send approval response first
                  // AI SDK v6's sendAutomaticallyWhen requires BOTH:
                  // 1. Approval response (addToolApprovalResponse)
                  // 2. Tool output (addToolOutput)
                  // Without approval response, sendAutomaticallyWhen won't trigger
                  console.info(
                    `[ToolInvocationComponent] Sending approval response for tool ${toolName}`,
                  );
                  addToolApprovalResponse?.({
                    id: toolInvocation.approval.id,
                    approved: true,
                    reason: "User approved the tool execution.",
                  });

                  // Frontend Execute: Execute registered tool and send result
                  // SSE Mode Pattern A (1-request): Both approval + result sent together
                  if (isExecutorAvailable(toolName)) {
                    const result = await execute(
                      toolName,
                      toolInvocation.input || {},
                    );

                    addToolOutput?.({
                      tool: toolName,
                      toolCallId: toolInvocation.toolCallId,
                      output: result.success
                        ? result.output
                        : { success: false, error: result.error },
                    });
                  }
                }}
                style={{
                  padding: "0.5rem 1rem",
                  borderRadius: "4px",
                  background: "#10b981",
                  color: "white",
                  border: "none",
                  cursor: "pointer",
                  fontSize: "0.875rem",
                  fontWeight: 500,
                }}
              >
                Approve
              </button>
              <button
                type="button"
                data-testid="tool-deny-button"
                onClick={() => {
                  addToolApprovalResponse?.({
                    id: toolInvocation.approval.id,
                    approved: false,
                    reason: "User denied the tool execution.",
                  });
                }}
                style={{
                  padding: "0.5rem 1rem",
                  borderRadius: "4px",
                  background: "#ef4444",
                  color: "white",
                  border: "none",
                  cursor: "pointer",
                  fontSize: "0.875rem",
                  fontWeight: 500,
                }}
              >
                Deny
              </button>
            </div>
          </div>
        )}

      {/* Tool Input */}
      {"input" in toolInvocation && toolInvocation.input && (
        <div style={{ marginBottom: "0.5rem" }}>
          <div
            style={{
              fontSize: "0.75rem",
              color: "#999",
              marginBottom: "0.25rem",
              textTransform: "uppercase",
              letterSpacing: "0.05em",
            }}
          >
            Input
          </div>
          <pre
            style={{
              margin: 0,
              padding: "0.5rem",
              borderRadius: "4px",
              background: "#1a1a1a",
              fontSize: "0.875rem",
              overflow: "auto",
              color: "#d1d5db",
            }}
          >
            {JSON.stringify(
              toolInvocation.input as Record<string, unknown>,
              null,
              2,
            )}
          </pre>
        </div>
      )}

      {/* Tool Output */}
      {state === "output-available" && "output" in toolInvocation && (
        <div>
          <div
            style={{
              fontSize: "0.75rem",
              color: "#999",
              marginBottom: "0.25rem",
              textTransform: "uppercase",
              letterSpacing: "0.05em",
            }}
          >
            Result
          </div>
          <pre
            style={{
              margin: 0,
              padding: "0.5rem",
              borderRadius: "4px",
              background: "#1a1a1a",
              fontSize: "0.875rem",
              overflow: "auto",
              color: "#d1d5db",
            }}
          >
            {JSON.stringify(
              toolInvocation.output as Record<string, unknown>,
              null,
              2,
            )}
          </pre>
        </div>
      )}

      {/* Tool Error */}
      {state === "output-error" && "errorText" in toolInvocation && (
        <div>
          <div
            style={{
              fontSize: "0.75rem",
              color: "#ef4444",
              marginBottom: "0.25rem",
              textTransform: "uppercase",
              letterSpacing: "0.05em",
            }}
          >
            Error
          </div>
          <div
            style={{
              padding: "0.5rem",
              borderRadius: "4px",
              background: "#1a0a0a",
              color: "#fca5a5",
              fontSize: "0.875rem",
            }}
          >
            {String(toolInvocation.errorText)}
          </div>
        </div>
      )}
    </div>
  );
}
