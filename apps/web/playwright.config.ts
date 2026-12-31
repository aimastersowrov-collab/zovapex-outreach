import { defineConfig, devices } from "@playwright/test";

import { SMTP_PORT } from "./e2e/mailbox";

// Dedicated ports, database and Redis database, so a run never touches development data.
const WEB = "http://localhost:3100";
const DATABASE_SERVER = process.env.E2E_DATABASE_SERVER ?? "localhost:5432";
const backend = {
  UV_SYSTEM_CERTS: "1",
  ZOVAPEX_ENVIRONMENT: "test",
  ZOVAPEX_DATABASE_URL: `postgresql+psycopg://zovapex_app:zovapex_app@${DATABASE_SERVER}/zovapex_e2e`,
  ZOVAPEX_REDIS_URL: process.env.E2E_REDIS_URL ?? "redis://localhost:6379/14",
  ZOVAPEX_WEB_ORIGIN: WEB,
  ZOVAPEX_MAIL_BACKEND: "smtp",
  ZOVAPEX_SMTP_HOST: "localhost",
  ZOVAPEX_SMTP_PORT: String(SMTP_PORT),
  ZOVAPEX_RATE_LIMIT_ENABLED: "false",
};

export default defineConfig({
  testDir: "e2e",
  workers: 1,
  forbidOnly: Boolean(process.env.CI),
  retries: 0,
  reporter: process.env.CI ? [["github"], ["html", { open: "never" }]] : "list",
  use: { baseURL: WEB, trace: "retain-on-failure" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command:
        "uv run python -m tests.support zovapex_e2e && uv run uvicorn zovapex.main:app --port 8100 --no-proxy-headers",
      cwd: "../api",
      env: backend,
      url: "http://localhost:8100/health/ready",
    },
    { command: "uv run celery -A zovapex.worker.app worker -c 1", cwd: "../api", env: backend },
    {
      command: "pnpm start",
      env: { PORT: "3100", HOSTNAME: "localhost", API_INTERNAL_URL: "http://localhost:8100" },
      url: WEB,
    },
  ],
});
