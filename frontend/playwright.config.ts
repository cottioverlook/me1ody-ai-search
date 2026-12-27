import { defineConfig } from '@playwright/test'

const python = process.env.ME1ODY_TEST_PYTHON || 'python'
const backendPort = process.env.ME1ODY_TEST_BACKEND_PORT || '18127'
const frontendPort = process.env.ME1ODY_TEST_FRONTEND_PORT || '15127'
const backend = 'http://127.0.0.1:' + backendPort
const frontend = 'http://127.0.0.1:' + frontendPort

export default defineConfig({
  testDir: './tests',
  workers: 1,
  timeout: 45_000,
  use: {
    baseURL: frontend,
    channel: process.env.PLAYWRIGHT_CHANNEL || (process.platform === 'win32' ? 'msedge' : undefined),
    headless: true,
  },
  webServer: [
    {
      command: '"' + python + '" -m uvicorn app.main:app --host 127.0.0.1 --port ' + backendPort,
      cwd: '../backend',
      env: {
        DEMO_MODE: 'true',
        EMBEDDING_BACKEND: 'hash',
        RERANK_ENABLED: 'false',
        TAVILY_API_KEY: '',
        DEEPSEEK_API_KEY: '',
        PUBLIC_TEST_TOKEN: '',
        APP_ENV: 'local',
        DATABASE_URL: 'sqlite+aiosqlite:///./.me1ody-e2e-' + process.pid + '.db',
        CORS_ORIGINS: JSON.stringify([frontend]),
        SESSION_SECRET: 'synthetic-e2e-secret-not-for-production',
        RATE_LIMIT_PER_MINUTE: '0',
        RATE_LIMIT_PER_DAY: '0',
      },
      url: backend + '/api/ready',
      timeout: 90_000,
      reuseExistingServer: false,
    },
    {
      command: 'npm run dev -- --host 127.0.0.1 --port ' + frontendPort + ' --strictPort',
      cwd: '.',
      env: { VITE_API_BASE_URL: backend },
      url: frontend,
      timeout: 90_000,
      reuseExistingServer: false,
    },
  ],
})
