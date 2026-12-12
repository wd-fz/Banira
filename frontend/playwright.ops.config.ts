import { defineConfig, devices } from '@playwright/test'

const port = Number(process.env.BANIRA_OPS_TEST_PORT ?? 18472)
const baseURL = `https://localhost:${port}`
const browser = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE
export default defineConfig({
  testDir: './tests',
  testMatch: 'ops.spec.ts',
  use: {
    ...devices['Desktop Chrome'], baseURL, ignoreHTTPSErrors: true,
    launchOptions: browser ? { executablePath: browser } : {},
    trace: 'retain-on-failure',
  },
  webServer: {
    command: `${process.env.BANIRA_TEST_UV ?? 'uv'} run --locked --directory ../backend --python 3.12 python -m tests.ops_browser_server --port ${port}`,
    url: baseURL + '/api/v1/ops/health',
    ignoreHTTPSErrors: true,
    env: { BANIRA_OPS_TEST_PORT: String(port) },
    timeout: 60_000,
  },
})
