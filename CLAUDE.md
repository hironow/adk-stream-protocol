use `bun` instead of `pnpm`.
use `uv run python` instead of `python` only.

read this @SPEC.md and interview me in detail using the AskUserQuestionTool about literally anything: technical implementation, UI & UX, concerns, tradeoffs, etc. but make sure the questions are not obvious

This repository uses trunk-based development without pull requests: follow the `trunk-based-development` skill and land every change with `bash .tbd/bin/tbd land`.

Run the offline checks yourself with `just verify` (no server, no Gemini API call). Do not start the server or run the tests that need it (`just test-py-e2e`, `just test-browser`): give the user instructions instead, and the user will provide the server logs and test results. Ask before running anything that costs money, such as tests that call the Gemini API.

The logs/ directory contains logs generated during server startup, while the chunk_logs/ directory contains logs related to chunk processing. The folder names are determined based on environment variables. Please refer to them for more information.
