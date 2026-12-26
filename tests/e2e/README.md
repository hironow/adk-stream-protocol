# E2E Tests

End-to-end tests for the ADK Stream Protocol.

These tests talk to a backend server over the network, and compare its events with the recordings of the real Gemini in `fixtures/frontend/`.

- By default they start their own server with the fake Gemini (`fake/gemini.py`) on a free port. This costs nothing, and `just verify` runs it.
- With `E2E_SERVER=running` they use the server that is already running. `BACKEND_PORT` says on which local port (default: 8000). This costs money when that server uses the real Gemini, so these tests also want `RUN_PAID_TESTS=1`. `just test-py-e2e` sets both.

## Directory Structure

```
tests/e2e/
├── requires_server/  # Tests that talk to a server (BIDI/SSE)
└── README.md
```

## Running E2E Tests

**With the fake Gemini:**

```bash
uv run pytest tests/e2e -n 4
```

**With the real Gemini** (`ADK_MODEL_PROVIDER=gemini` in `.env.local`):

```bash
just server       # in one terminal
just test-py-e2e  # in another one
```

`E2E_REFRESH_FIXTURE=true` replaces the recordings. It works only with the real Gemini.

## Protocol Coverage

| Protocol | Endpoint | Test Files |
|----------|----------|------------|
| BIDI | `/live` | `*_bidi_*.py` |
| SSE | `/stream` | `*_sse_*.py` |

## Note

Tests that don't require an external server (TestClient, fixture validation) are located in `tests/integration/`.
