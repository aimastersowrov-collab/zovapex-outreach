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
  ZOVAPEX_VISITOR_URL: "http://localhost:8200",
  ZOVAPEX_STORAGE_FOLDER: "../web/test-results/storage",
};
// Research runs for real, against small local websites with known faults (apps/api/tests/website.py).
const visitor = {
  UV_SYSTEM_CERTS: "1",
  ZOVAPEX_ENVIRONMENT: "test",
  // Off here because it needs a user and kernel settings that test machines often lack. The image
  // check in CI runs with it on.
  ZOVAPEX_VISITOR_SANDBOX: "false",
  ZOVAPEX_VISITOR_TEST_HOSTS: ["flawed.test", "good.test", "blocked.test"]
    .map((host) => `${host}=127.0.0.1:8300`)
    .join(","),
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
    {
      command: "uv run celery -A zovapex.worker.app worker -c 2 -Q celery,research",
      cwd: "../api",
      env: backend,
    },
    { command: "uv run python -m tests.website 8300", cwd: "../api", port: 8300 },
    {
      command: "uv run uvicorn zovapex.visitor.app:app --port 8200",
      cwd: "../api",
      env: visitor,
      url: "http://localhost:8200/health",
    },
    {
      command: "pnpm start",
      env: { PORT: "3100", HOSTNAME: "localhost", API_INTERNAL_URL: "http://localhost:8100" },
      url: WEB,
    },
  ],
});
