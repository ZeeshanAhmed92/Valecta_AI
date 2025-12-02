# Playwright E2E Tests

End-to-end tests for Valecta AI Auditor using Playwright.

## Setup

1. **Activate your Python virtual environment** (if using one):
```bash
source .venv/bin/activate  # or your venv path
```

2. Install dependencies:
```bash
npm install
npx playwright install
```

Or if using yarn:
```bash
yarn install
yarn playwright install
```

3. **Option A: Let Playwright start the server automatically** (recommended)
   - The config will automatically start Streamlit before tests
   - Make sure your virtual environment is activated or set `VIRTUAL_ENV` env var

4. **Option B: Start Streamlit manually**
   - Run `streamlit run app.py` in a separate terminal
   - Set `STREAMLIT_URL` environment variable:
   ```bash
   export STREAMLIT_URL=http://localhost:8501
   ```
   - Update `playwright.config.ts` to set `reuseExistingServer: true`

## Running Tests

Run all tests:
```bash
npx playwright test
```

Run a specific test file:
```bash
npx playwright test tests/e2e/project-dashboard.spec.ts
```

Run tests in headed mode (see browser):
```bash
npx playwright test --headed
```

Run tests in debug mode:
```bash
npx playwright test --debug
```

## Test Structure

- `project-dashboard.spec.ts` - Tests for project dashboard functionality
- More test files will be added as features are tested

## Configuration

The Playwright configuration is in `playwright.config.ts`. It:
- Automatically starts the Streamlit server before tests
- Uses Chromium by default (can be extended to Firefox/WebKit)
- Takes screenshots on failure
- Collects traces for failed tests

## CI/CD

For CI environments, set the `CI` environment variable:
```bash
CI=true npx playwright test
```

This will:
- Retry failed tests twice
- Run tests serially (not in parallel)
- Not reuse existing servers

