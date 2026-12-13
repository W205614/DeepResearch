import { defineConfig, devices } from '@playwright/test'

const baseURL = process.env.E2E_PREVIEW ? 'http://127.0.0.1:4173' : process.env.E2E_BASE_URL || 'http://127.0.0.1:8080'

export default defineConfig({
  webServer: process.env.E2E_PREVIEW ? {
    command: 'npx vite preview --host 127.0.0.1 --port 4173 --strictPort',
    url: 'http://127.0.0.1:4173',
  } : undefined,
  testDir: './e2e',
  testMatch: '**/*.e2e.ts',
  timeout: 45_000,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [['github'], ['html', { open: 'never' }]] : 'list',
  use: {
    baseURL,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: 'retain-on-failure',
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
})
