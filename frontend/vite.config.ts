import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import { operatorApi } from "./server/plugin.ts";

export default defineConfig({
  plugins: [react(), operatorApi()],
  server: { port: 5174 },
  test: { environment: "jsdom", include: ["src/**/*.test.{ts,tsx}"], testTimeout: 30000 },
});
