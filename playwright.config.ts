import { defineConfig, devices } from "@playwright/test";

// The tests and their servers use these settings, whatever .env.local says: a variable that is
// set already, even an empty one, wins over it. So no test calls a paid or a real service.
Object.assign(process.env, {
  ADK_MODEL_PROVIDER: "fake",
  GOOGLE_API_KEY: "",
  GOOGLE_GENERATIVE_AI_API_KEY: "",
  MCP_SERVER_URL: "",
  OPENWEATHERMAP_API_KEY: "",
  ADK_SESSION_DB_PATH: "test-results/sessions.db", // Playwright empties this folder for each run
  API_KEY: "dev-key-12345",
  NEXT_PUBLIC_API_KEY: "dev-key-12345",
  NEXT_PUBLIC_ADK_BACKEND_URL: "http://localhost:8000",
  SERVER_URL: "http://localhost:8000",
  CHUNK_LOGGER_ENABLED: "true",
  CHUNK_LOGGER_SESSION_ID: "e2e",
  NEXT_PUBLIC_CHUNK_LOGGER_ENABLED: "true",
  NEXT_PUBLIC_CHUNK_LOGGER_SESSION_ID: "e2e",
});

/**
 * Playwright configuration for E2E tests
 *
 * Test Suites (all in scenarios/):
 * 1. scenarios/*.spec.ts - Event-to-event backend+frontend integration
 * 2. scenarios/app-smoke/ - Tier 1: Fast critical path tests (<5 min)
 * 3. scenarios/app-core/ - Tier 2: Comprehensive functionality tests (<20 min)
 * 4. scenarios/app-advanced/ - Tier 3: Edge cases, visual regression, accessibility (<30 min)
 *
 * Note: vitest-based tests are in lib/tests/, app/tests/integration/, components/tests/
 */
export default defineConfig({
  // Run tests serially to avoid rate limiting and resource conflicts
  fullyParallel: false,

  // Fail the build on CI if you accidentally left test.only in the source code
  forbidOnly: !!process.env.CI,

  // Retry on CI only
  retries: process.env.CI ? 2 : 0,

  // Run tests serially (1 worker)
  workers: 1,

  // Global timeout for entire test run (60 minutes)
  // CRITICAL: Prevents infinite hangs, ensures test failures are caught
  globalTimeout: 60 * 60 * 1000, // 60 minutes

  // Reporter configuration
  reporter: [
    ["html", { outputFolder: "playwright-report" }],
    ["junit", { outputFile: "test-results/junit.xml" }],
    ["list"],
  ],

  // Shared settings for all tests
  use: {
    // Base URL for tests
    baseURL: "http://localhost:3000",

    // Collect trace on first retry only (for debugging)
    trace: "on-first-retry",

    // Screenshots on failure
    screenshot: "only-on-failure",

    // Video on first retry
    video: "retain-on-failure",
  },

  // Test timeout
  timeout: 30000, // 30s per test

  // Expect timeout and snapshot configuration
  expect: {
    timeout: 10000, // 10s per assertion

    // Snapshot configuration - centralize all snapshots in assets/snapshots/
    // Example: assets/snapshots/{projectName}/{arg}-{projectName}-{platform}.png
    toHaveScreenshot: {
      pathTemplate:
        "assets/snapshots/{projectName}/{arg}-{projectName}-{platform}{ext}",
    },
  },

  // Configure projects for different test suites
  projects: [
    // Project 1: scenarios/ - Event-to-event integration tests
    {
      name: "scenarios",
      testDir: "./scenarios",
      use: { ...devices["Desktop Chrome"] },
      // Exclude app-* subdirectories from this project
      testIgnore: ["**/app-*/**"],
      // Per-test timeout: 60 seconds (backend interactions can be slower)
      timeout: 60 * 1000,
    },

    // Project 2: scenarios/app-smoke - Tier 1: Fast smoke tests
    {
      name: "app-e2e-smoke",
      testDir: "./scenarios/app-smoke",
      use: { ...devices["Desktop Chrome"] },
      // Per-test timeout: 30 seconds (smoke tests should be fast)
      timeout: 30 * 1000,
    },

    // Project 3: scenarios/app-core - Tier 2: Core functionality
    {
      name: "app-e2e-core",
      testDir: "./scenarios/app-core",
      use: { ...devices["Desktop Chrome"] },
      // Per-test timeout: 45 seconds (more complex interactions)
      timeout: 45 * 1000,
    },

    // Project 4: scenarios/app-advanced - Tier 3: Advanced tests
    {
      name: "app-e2e-advanced",
      testDir: "./scenarios/app-advanced",
      use: { ...devices["Desktop Chrome"] },
      // Per-test timeout: 60 seconds (visual regression, accessibility scans)
      timeout: 60 * 1000,
    },

    // Uncomment for cross-browser testing
    // {
    //   name: 'firefox',
    //   use: { ...devices['Desktop Firefox'] },
    // },

    // {
    //   name: 'webkit',
    //   use: { ...devices['Desktop Safari'] },
    // },
  ],

  // The tests start their own servers. They never use one that runs already: it can have the
  // real Gemini behind it.
  webServer: [
    {
      command:
        "mkdir -p test-results && uv run --frozen uvicorn server:app --host 0.0.0.0 --port 8000",
      port: 8000,
      reuseExistingServer: false,
      timeout: 120000, // 2 minutes to start server
      stdout: "pipe",
      stderr: "pipe",
    },
    {
      command: "bun run dev",
      port: 3000,
      reuseExistingServer: false,
      timeout: 120000, // 2 minutes to start server
      stdout: "pipe",
      stderr: "pipe",
    },
  ],

  // Global setup/teardown
  // globalSetup: require.resolve('./app/tests/helpers/global-setup.ts'),
  // globalTeardown: require.resolve('./app/tests/helpers/global-teardown.ts'),
});
