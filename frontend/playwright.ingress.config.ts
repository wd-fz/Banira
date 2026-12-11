import { defineConfig, devices } from '@playwright/test'

const executablePath = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE

export default defineConfig({
  testDir: './tests',
  testMatch: 'ingress.spec.ts',
  timeout: 150_000,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  forbidOnly: Boolean(process.env.CI),
  reporter: 'list',
  use: {
    ...devices['Desktop Chrome'],
    baseURL: process.env.BANIRA_TEST_APP_ORIGIN,
    actionTimeout: 40_000,
    serviceWorkers: 'block',
    launchOptions: executablePath ? { executablePath } : {},
    trace: 'retain-on-failure',
  },
})
