use `bun` instead of `pnpm`.
use `uv run python` instead of `python` only.

read this @SPEC.md and interview me in detail using the AskUserQuestionTool about literally anything: technical implementation, UI & UX, concerns, tradeoffs, etc. but make sure the questions are not obvious

This repository uses trunk-based development without pull requests: follow the `trunk-based-development` skill and land every change with `bash .tbd/bin/tbd land`.

Run the offline checks yourself with `just verify` (no Gemini API call), and the browser tests with `just test-browser` (no cost: they start their own servers with the fake model, and ports 3000 and 8000 must be free). Do not start the server or run the tests that need a running one (`just test-py-e2e`): give the user instructions instead, and the user will provide the server logs and test results. Ask before running anything that costs money, such as `just test-py-paid` or another test that calls the Gemini API.

One exception: with the fake model (`ADK_MODEL_PROVIDER=fake`, no cost) you may start the server and run the E2E tests against it yourself. Use a free port and a temporary folder, so that `.env.local` is not read, and stop the server afterwards.

Put a business rule into the pure core (`adk_stream_protocol/core/`, `lib/core/`), with its test first. `just core-shell-gate` fails when a shell file it covers makes a decision that `shell-decisions.txt` does not explain. `just mutation-sweep` fails when no test notices a flipped condition in the core.

The logs/ directory contains logs generated during server startup, while the chunk_logs/ directory contains logs related to chunk processing. The folder names are determined based on environment variables. Please refer to them for more information.
