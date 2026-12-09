import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, ".", "");
  const proxyTarget = env.VITE_PROXY_TARGET || "http://localhost:6378";

  return {
    server: {
      port: 6377,
      allowedHosts: [".ts.net"],
      watch: {
        usePolling: env.CHOKIDAR_USEPOLLING === "true",
        interval: 500,
      },
      proxy: {
        "/api": {
          target: proxyTarget,
          changeOrigin: true,
        },
        "/health": {
          target: proxyTarget,
          changeOrigin: true,
        },
      },
    },
    plugins: [
    react(),
    VitePWA({
      registerType: "autoUpdate",
      manifest: {
        name: "로빈스튜디오",
        short_name: "로빈스튜디오",
        lang: "ko",
        start_url: "/",
        display: "standalone",
        background_color: "#fff8f0",
        theme_color: "#ff9eb5",
        icons: [
          { src: "icon.svg", sizes: "any", type: "image/svg+xml", purpose: "any" },
        ],
      },
      workbox: {
        // HTML is never precached: navigations go network-first so devices pick up new builds.
        globPatterns: ["**/*.{js,css,svg,woff2}"],
        navigateFallback: null,
        clientsClaim: true,
        skipWaiting: true,
        runtimeCaching: [
          {
            urlPattern: ({ request }) => request.mode === "navigate",
            handler: "NetworkFirst",
            options: { cacheName: "html", networkTimeoutSeconds: 3 },
          },
        ],
      },
    }),
  ],
  };
});
