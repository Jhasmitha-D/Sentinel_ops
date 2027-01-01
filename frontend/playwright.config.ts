import { defineConfig } from "@playwright/test";

// The default run uses the mock API. Set E2E_BASE_URL to run against a stack that is already up.
const external = process.env.E2E_BASE_URL;
export default defineConfig({
  testDir: "tests/e2e",
  workers: 1,
  retries: 0,
  use: { baseURL: external || "http://localhost:3000", trace: "retain-on-failure" },
  webServer: external
    ? undefined
    : [
        { command: "npm run mock", url: "http://localhost:8000/health", reuseExistingServer: !process.env.CI },
        { command: "npm run build && npm run start", url: "http://localhost:3000/login", reuseExistingServer: !process.env.CI, timeout: 180_000 },
      ],
});
