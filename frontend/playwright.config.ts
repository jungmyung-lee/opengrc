import { defineConfig } from "@playwright/test";

const baseURL = "http://127.0.0.1:3211";
export default defineConfig({
    testDir: "./e2e",
    timeout: 60_000,
    expect: { timeout: 10_000 },
    use: {
        actionTimeout: 10000,
        baseURL,
        browserName: "chromium",
        reducedMotion: "reduce",
    },
    webServer: {
        command: "npm run start -- --hostname 127.0.0.1 --port 3211",
        url: baseURL,
        reuseExistingServer: false,
        env: { NEXT_TELEMETRY_DISABLED: "1" },
    },
});
