# Development tasks for ADK Stream Protocol project

default: help

help:
    @just --list


# Define specific commands
MARKDOWNLINT := "bun x markdownlint-cli2"
PDOC := "uv run pdoc"

# Go checks the downloads of these pinned versions against its checksum database
GATE_VERSION := "v0.0.0-20261226025911-9ea6d526a524"
CORE_SHELL_GATE := "go run github.com/hironow/skills/core-shell-gate/assets/core-shell-gate@" + GATE_VERSION
MUTATION_SWEEP := "go run github.com/hironow/skills/mutation-sweep/assets/mutation-sweep@" + GATE_VERSION


# Install all dependencies (both Python and Node.js)
[group("setup")]
install:
    uv sync
    bun install

# Run Python backend server
[group("development")]
server port="8000" host="0.0.0.0":
    @echo "Starting backend server at http://localhost:{{port}}"
    uv run uvicorn server:app --reload --host {{host}} --port {{port}}

[group("development")]
pdoc port="8888":
    @echo "Starting pdoc documentation server at http://localhost:{{port}}"
    ADK_MODEL_PROVIDER=fake {{PDOC}} --port {{port}} ./adk_stream_protocol

# Run Next.js frontend development server
[group("development")]
frontend:
    @echo "Starting frontend server at http://localhost:3000"
    bun run dev

# Run both frontend and backend in parallel
[group("development")]
dev:
    @echo "Starting backend and frontend servers..."
    @echo "Backend: http://localhost:8000"
    @echo "Frontend: http://localhost:3000"
    @echo "Press Ctrl+C to stop both servers"
    (trap 'kill 0' INT; uv run uvicorn server:app --reload --host 0.0.0.0 --port 8000 & bun run dev & wait)

# ============================================================================
# Code Quality Commands
# ============================================================================

# Format all code (Python + TypeScript)
[group("code")]
format: format-py format-ts
    @echo "Code formatted successfully."

# Run linting for all code (Python + TypeScript)
[group("code")]
lint: lint-py lint-ts
    @echo "Linting completed."

# Run all checks (lint + typecheck + agents)
[group("code")]
check: core-shell-gate check-py check-ts md-lint check-agents
    @echo "All checks passed."

# Run every offline check, without fixing files (no Gemini API call)
[group("code")]
verify: core-shell-gate verify-parallel mutation-sweep
    @echo "Verified."

# Run the commit queue's gate: verify, then the production build (rewrites next-env.d.ts)
[group("code")]
ci: verify
    bun run build

# Check that the core stays pure, and that every decision in its shell has a reason in shell-decisions.txt
[group("code")]
core-shell-gate:
    {{CORE_SHELL_GATE}} -lang python -module . \
        -core adk_stream_protocol/core \
        -shell adk_stream_protocol/transport \
        -shell adk_stream_protocol/tools \
        -shell adk_stream_protocol/adk \
        -shell adk_stream_protocol/ags/_internal \
        -shell adk_stream_protocol/ags/remote_mcp.py \
        -shell adk_stream_protocol/ags/runner.py \
        -shell adk_stream_protocol/protocol/id_mapper.py \
        -shell adk_stream_protocol/utils.py \
        -decisions adk_stream_protocol/shell-decisions.txt
    {{CORE_SHELL_GATE}} -lang ts -module . \
        -core lib/core \
        -shell lib/sse \
        -shell lib/hooks \
        -shell lib/send-automatically-when.ts \
        -shell lib/tool-utils.ts \
        -shell lib/bidi/send-automatically-when.ts \
        -shell lib/bidi/use-chat-options.ts \
        -shell lib/bidi/event_sender.ts \
        -shell lib/chunk_logs/chunk-logging-transport.ts \
        -shell components/rate-limit-error.tsx \
        -shell components/image-display.tsx \
        -shell app/layout.tsx \
        -decisions lib/shell-decisions.txt

# Flip each condition of the core, and fail when no test notices
[group("code")]
mutation-sweep: mutation-sweep-py mutation-sweep-ts

[private]
mutation-sweep-py:
    GOOGLE_API_KEY= PYTEST_ADDOPTS='-n 0' {{MUTATION_SWEEP}} -lang python -uv "$(command -v uv)" -module . \
        -package ./adk_stream_protocol/core -tests ./tests/unit/core \
        -survivors adk_stream_protocol/core/mutation-survivors.txt -workers 4

[private]
mutation-sweep-ts:
    {{MUTATION_SWEEP}} -lang ts -bun "$(command -v bun)" -module . \
        -package ./lib/core -tests ./lib/tests/unit/core \
        -survivors lib/core/mutation-survivors.txt -workers 4

[private]
[parallel]
verify-parallel: verify-ruff verify-mypy verify-pytest verify-biome verify-tsc verify-vitest verify-markdown verify-agents

[private]
verify-ruff:
    uv run --frozen ruff check .

[private]
verify-mypy:
    uv run --frozen mypy .

# The empty values win over .env.local: without a key, the tests that call the paid Gemini API are
# skipped, and without E2E_SERVER, the E2E tests start their own server with the fake Gemini. They go
# first, because one of them waits 30 seconds for an approval.
[private]
verify-pytest:
    GOOGLE_API_KEY= E2E_SERVER= uv run --frozen pytest tests/e2e tests/unit tests/integration tests/test_chunk_player.py -q -n 4

[private]
verify-biome:
    bunx biome check .

[private]
verify-tsc:
    bunx tsc --noEmit

[private]
verify-vitest:
    bunx vitest run --maxWorkers=4

[private]
verify-markdown:
    @{{MARKDOWNLINT}} "docs/**/*.md" "README.md" "experiments/**/*.md" "!node_modules/**" "!agents/**"

[private]
verify-agents:
    GOOGLE_API_KEY= uv run --frozen python scripts/check_adk_agents.py


# ============================================================================
# Python Code Quality (ruff + mypy)
# ============================================================================

# Format Python code
[group("code-py")]
format-py:
    uv run ruff format .

# Lint Python code
[group("code-py")]
lint-py:
    uv run ruff check --fix .

# Type check Python code
[group("code-py")]
typecheck-py:
    uv run mypy .

# Run all Python checks (lint + typecheck + collect tests)
[group("code-py")]
check-py: lint-py typecheck-py
    uv run pytest --collect-only -q


# ============================================================================
# TypeScript Code Quality (biome)
# ============================================================================

# Format TypeScript code
[group("code-ts")]
format-ts:
    bun run format

# Lint TypeScript code
[group("code-ts")]
lint-ts:
    bun run lint

# Run all TypeScript checks (lint + list tests)
[group("code-ts")]
check-ts: lint-ts
    bunx vitest list


# ============================================================================
# Other Quality Checks
# ============================================================================

# Lint Markdown files
[group("docs")]
md-lint:
    @{{MARKDOWNLINT}} --fix "docs/**/*.md" "README.md" "experiments/**/*.md" "!node_modules/**" "!agents/**"

# Check ADK agents can be loaded (simulates adk web)
[group("code")]
check-agents:
    uv run python scripts/check_adk_agents.py

# Run Semgrep for security/static analysis
[group("security")]
semgrep:
    uv run semgrep --config .semgrep/ --error

# Install Playwright browsers
[group("setup")]
install-browsers:
    bunx playwright install chromium

# Tail the latest chunk logs (for development debugging)
[group("development")]
tail-chunk-logs:
    tail -F $(ls -1dt chunk_logs/*/ | head -n 1)*.jsonl | jq --unbuffered -R 'fromjson? // .' -C


# Check coverage (unified command - shows both ADK and AI SDK coverage)
[group("compatibility")]
check-coverage:
    uv run python scripts/check-coverage.py
    @echo ""
    @echo "💡 For detailed report with field locations, run:"
    @echo "   uv run python scripts/check-coverage.py --verbose"

# Validate field_coverage_config.yaml against actual implementation (CI/CD ready)
[group("compatibility")]
check-coverage-validate:
    uv run python scripts/check-coverage.py --validate

# Check coverage with config-based priority grouping
[group("compatibility")]
check-coverage-config:
    uv run python scripts/check-coverage.py --use-config
    @echo ""
    @echo "💡 For detailed report with field locations, run:"
    @echo "   uv run python scripts/check-coverage.py --use-config --verbose"

# Extract all type definitions (both ADK and AI SDK)
[group("compatibility")]
extract-all-types:
    uv run python scripts/check-coverage.py --extract-only all

# Clean up any running servers on ports 3000 and 8000
[group("cleaner")]
clean-port:
    @echo "Stopping any existing servers on ports 3000 and 8000..."
    -lsof -ti:3000 | xargs kill -9 2>/dev/null || true
    -lsof -ti:8000 | xargs kill -9 2>/dev/null || true
    @echo "Ports stopped."

# Clean up generated files
[group("hardercleaner")]
delete-gen:
    @echo "Cleaning up generated files..."
    rm -rf .next
    rm -rf .mypy_cache
    rm -rf .pytest_cache
    rm -rf .ruff_cache
    rm -rf __pycache__
    rm -rf test_chunks
    find . -type d -name "*.egg-info" -exec rm -rf {} +
    find . -type d -name "__pycache__" -exec rm -rf {} +
    @echo "Generated files cleaned."

# Delete installed dependencies
[group("hardercleaner")]
delete-deps:
    @echo "Cleaning up installed dependencies..."
    rm -rf .venv
    rm -rf node_modules
    @echo "Dependencies cleaned."

# Delete lock files
[group("hardercleaner")]
delete-lock:
    @echo "Cleaning up lock files..."
    rm -f bun.lock
    rm -f uv.lock
    @echo "Lock files cleaned."

# Clean up log files
[group("hardercleaner")]
delete-logs:
    @echo "Cleaning up log files..."
    rm -rf logs
    rm -rf chunk_logs
    rm -rf test_chunks
    @echo "Log files cleaned."

# Kill expected ports for a harder clean
[group("hardercleaner")]
kill:
    @echo "Stopping any existing servers on ports 3000, 3001, 3002 and 8000, 8001, 8002..."
    -lsof -ti:3000 | xargs kill -9 2>/dev/null || true
    -lsof -ti:3001 | xargs kill -9 2>/dev/null || true
    -lsof -ti:3002 | xargs kill -9 2>/dev/null || true
    -lsof -ti:8000 | xargs kill -9 2>/dev/null || true
    -lsof -ti:8001 | xargs kill -9 2>/dev/null || true
    -lsof -ti:8002 | xargs kill -9 2>/dev/null || true
    @echo "Servers stopped."

# Run all cleaning tasks
[group("hardercleaner")]
delete-all: delete-gen delete-logs
    @echo "All cleaning tasks completed."


# ============================================================================
# Test Commands
# ============================================================================

# Run fast tests (no server required, no cost) - pytest + vitest unit/integration
[group("test")]
test:
    @echo "Running fast tests (no server required)..."
    uv run pytest tests/unit/ tests/integration/ -n auto
    bunx vitest run lib/tests/unit lib/tests/integration

# Run all tests with the fake models (they start their own servers; test-browser needs ports 3000 and 8000)
[group("test")]
test-all: verify-pytest verify-vitest test-browser
    @echo "All tests completed."


# ============================================================================
# Python Tests (pytest)
# ============================================================================

# Run Python unit + integration tests (no server required, no cost)
[group("test-py")]
test-py:
    @echo "Running Python tests (no server required)..."
    uv run pytest tests/unit/ tests/integration/ -n auto

# Run Python E2E tests against the server on localhost:8000 (costs money when it uses the real Gemini)
[group("test-py")]
test-py-e2e:
    @echo "Running Python E2E tests (requires backend server)..."
    RUN_PAID_TESTS=1 E2E_SERVER=running uv run pytest tests/e2e/requires_server/ -n auto

# Run the Python integration tests that call the real Gemini Live API (costs money, needs GOOGLE_API_KEY)
[group("test-py")]
test-py-paid:
    @echo "Running the paid Python tests against the real Gemini..."
    RUN_PAID_TESTS=1 uv run pytest tests/integration -m requires_api -rs

# Score how well a model on the Ollama server picks the tools (no cost; OLLAMA_MODEL names the model)
[group("test-py")]
eval-tool-calls:
    ADK_MODEL_PROVIDER=ollama MCP_SERVER_URL= LOGURU_LEVEL=WARNING uv run --frozen python -m scripts.eval_tool_calls


# ============================================================================
# TypeScript Tests (vitest)
# ============================================================================

# Run Vitest unit + integration + e2e tests
[group("test-ts")]
test-ts:
    @echo "Running Vitest tests..."
    bunx vitest run

# Run Vitest E2E tests only
[group("test-ts")]
test-ts-e2e:
    @echo "Running Vitest E2E tests..."
    bunx vitest run lib/tests/e2e


# ============================================================================
# Browser Tests (playwright) - UI-specific tests only
# ============================================================================

# Run Playwright UI tests on their own servers with the fake models (ports 3000 and 8000 must be free)
[group("test-browser")]
test-browser:
    @echo "Running Playwright browser tests..."
    bunx playwright test scenarios/

# Update Playwright snapshots
[group("test-browser")]
test-browser-update:
    @echo "Updating Playwright snapshots..."
    bunx playwright test scenarios/ --update-snapshots
