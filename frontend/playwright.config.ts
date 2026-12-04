import { defineConfig, devices } from '@playwright/test'

const port = process.env.BANIRA_TEST_APP_PORT ?? '4361'
const executablePath = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE
const baseURL = `http://localhost:${port}`

export default defineConfig({
  testDir: './tests',
  timeout: 150_000,
  workers: 1,
  forbidOnly: Boolean(process.env.CI),
  reporter: 'list',
  use: {
    ...devices['Desktop Chrome'],
    baseURL,
    serviceWorkers: 'block',
    launchOptions: executablePath ? { executablePath } : {},
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
  },
  webServer: {
    command: 'uv run --directory ../backend python -m tests.browser_server',
    url: `${baseURL}/api/v1/health`,
    timeout: 45_000,
    reuseExistingServer: false,
  },
})
