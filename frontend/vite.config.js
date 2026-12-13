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

// The v2 app lives at real paths: /, /company/SYM, /agents, /agents/RUN_ID, /new, /portfolio, /report/RUN_ID,
// /usage and /how-it-works. The built app loads its assets from /assets/ at any depth (base "/"). In dev, those
// paths serve the v2 entry page; the v1 entry stays at /index.html.
const V2_PATHS =
  /^\/(company|agents|report)(\/[^/]+)?$|^\/(new|portfolio|usage|how-it-works|portfolios)$|^\/portfolios\/new$/;

function v2PathRoutes() {
  return {
    name: "v2-path-routes",
    configureServer(server) {
      server.middlewares.use((req, _res, next) => {
        const [path = "", query] = (req.url ?? "").split("?");
        if (path === "/" || V2_PATHS.test(path)) {
          req.url = "/v2/index.html" + (query === undefined ? "" : `?${query}`);
        }
        next();
      });
    },
  };
}

export default defineConfig({
  base: "/",
  plugins: [react(), v2PathRoutes()],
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
