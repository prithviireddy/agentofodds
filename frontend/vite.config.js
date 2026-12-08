import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { resolve } from "node:path";
import { fileURLToPath, URL } from "node:url";

const __dirname = fileURLToPath(new URL(".", import.meta.url));

// Strips the browser Origin header when it matches the proxied Host, so the
// local backends accept same-origin requests from the dev server.
const stripSameOrigin = {
  changeOrigin: true,
  configure(proxy) {
    proxy.on("proxyReq", (outgoing, incoming) => {
      if (incoming.headers.origin === `http://${incoming.headers.host}`) {
        outgoing.removeHeader("origin");
      }
    });
  },
};

export default defineConfig({
  plugins: [react()],
  build: {
    rollupOptions: {
      input: {
        main: resolve(__dirname, "index.html"),
        v2: resolve(__dirname, "v2/index.html"),
      },
    },
  },
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: {
      "/api/v2": {
        target: "http://127.0.0.1:8770",
        ...stripSameOrigin,
      },
      "/api": {
        target: "http://127.0.0.1:8765",
        ...stripSameOrigin,
      },
    },
  },
});
