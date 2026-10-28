import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  server: {
    // The browser reaches Vite through Caddy on localhost:8080, so hot reload connects there too.
    hmr: { clientPort: 8080 },
  },
  test: {
    environment: "jsdom",
  },
});
