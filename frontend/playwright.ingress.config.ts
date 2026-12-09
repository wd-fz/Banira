import { defineConfig, devices } from '@playwright/test'

const executablePath = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE

export default defineConfig({
  testDir: './tests',
  testMatch: 'ingress.spec.ts',
  timeout: 150_000,
  workers: 1,
  forbidOnly: Boolean(process.env.CI),
  reporter: 'list',
  use: {
    ...devices['Desktop Chrome'],
    baseURL: process.env.BANIRA_TEST_APP_ORIGIN,
    launchOptions: executablePath ? { executablePath } : {},
  },
})
