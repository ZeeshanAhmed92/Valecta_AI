import { defineConfig, devices } from '@playwright/test';
import { join } from 'path';
import { existsSync } from 'fs';

/**
 * Playwright configuration for Valecta AI Auditor E2E tests
 * See https://playwright.dev/docs/test-configuration.
 */
export default defineConfig({
  testDir: './tests/e2e',
  /* Run tests in files in parallel */
  fullyParallel: true,
  /* Fail the build on CI if you accidentally left test.only in the source code. */
  forbidOnly: !!process.env.CI,
  /* Retry on CI only */
  retries: process.env.CI ? 2 : 0,
  /* Opt out of parallel tests on CI. */
  workers: process.env.CI ? 1 : undefined,
  /* Reporter to use. See https://playwright.dev/docs/test-reporters */
  reporter: 'html',
  /* Shared settings for all the projects below. See https://playwright.dev/docs/api/class-testoptions. */
  use: {
    /* Base URL to use in actions like `await page.goto('/')`. */
    baseURL: process.env.STREAMLIT_URL || 'http://localhost:8501',
    /* Collect trace when retrying the failed test. See https://playwright.dev/docs/trace-viewer */
    trace: 'on-first-retry',
    /* Screenshot on failure */
    screenshot: 'only-on-failure',
  },

  /* Configure projects for major browsers */
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
    // Uncomment to test in other browsers
    // {
    //   name: 'firefox',
    //   use: { ...devices['Desktop Firefox'] },
    // },
    // {
    //   name: 'webkit',
    //   use: { ...devices['Desktop Safari'] },
    // },
  ],

  /* Run your local dev server before starting the tests */
  webServer: {
    // Use .venv Python if available, otherwise use system python3
    // You can override by setting PYTHON_CMD environment variable
    command: (() => {
      if (process.env.PYTHON_CMD) {
        return `${process.env.PYTHON_CMD} -m streamlit run app.py --server.headless=true`;
      }
      const venvPython = join(__dirname, '.venv', 'bin', 'python');
      if (existsSync(venvPython)) {
        return `${venvPython} -m streamlit run app.py --server.headless=true`;
      }
      return 'python3 -m streamlit run app.py --server.headless=true';
    })(),
    url: 'http://localhost:8501',
    reuseExistingServer: !process.env.CI,
    timeout: 120 * 1000,
    env: {
      ...process.env,
    },
  },
});

