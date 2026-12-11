import { defineConfig } from 'vite';

export default defineConfig({
  // Test servers use their own optimizer cache and command lock, even if a developer
  // is already running this project. Normal development retains Vite's default.
  cacheDir: process.env.TRACKER_VITE_CACHE_DIR,
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': {
        target: process.env.TRACKER_DEV_API || 'http://127.0.0.1:8000',
        changeOrigin: false,
        configure(proxy) {
          proxy.on('proxyReq', (outgoing, incoming) => {
            if (incoming.headers.host) outgoing.setHeader('Host', incoming.headers.host);
          });
        },
      },
    },
  },
});
