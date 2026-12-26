# Handover

Updated: 2026-12-26 (JST) by Claude Code

## Current state

The repository uses trunk-based development with `tbd` 0.1.0-rc.5 (issue #52). Pull requests are off, and changes reach `main` only through the commit queue. The queue runs `just ci`: every offline check, then the production build. LiteLLM is gone from the dependencies.

## In progress

- #18: a truthy value such as `"denied"` approved a tool call. The fix is written and reviewed, and it lands after this file.

## Next actions

1. Land #18.
2. Move the type check from mypy to ty. A trial on 2026-12-26 gave 17 findings in the application and 185 in the tests.
3. #9: move to ADK v2. A trial with 2.17.1 left two type errors in `server.py` (`response_modalities`) and two failures in `tests/unit/test_field_coverage.py`.
4. Then #8 (Streamdown), #5 (remote MCP server), #2 (history sharing), #3 (non-Gemini model) and #7 (Vertex AI evaluation).

## Known risks and blockers

- #3: the Ollama support of ADK uses LiteLLM, which is not allowed here. A person decides on another way first.
- #7: Vertex AI evaluation costs money. Ask before running it.
- `just semgrep` reports 16 findings that are older than the queue. The gate does not run it.

## Context the next actor needs

- Tests marked `requires_api` call the paid Gemini API when `GOOGLE_API_KEY` is set. `just verify` empties the key.
- `next build` rewrites `next-env.d.ts`, so only the queue runs it. Restore the file after a local build.
- A person starts the servers and runs the tests that need them (`just test-py-e2e`, `just test-browser`).

## Relevant files and commands

- `just verify`: every offline check at once, without fixing files.
- `bash .tbd/bin/tbd land`: the only way onto `main`.
- `.tbd/config.yaml`: the policy of the queue. A change to it needs a person's approval.
