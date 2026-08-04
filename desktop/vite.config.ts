import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    // 避开常见的 5173:本机还有其他 vite 项目在跑,固定用独立端口防串台。
    port: 5273,
    strictPort: true,
    // Tailscale Serve terminates TLS and keeps the app private to the tailnet.
    // The browser receives the Vite page and API from the same origin.
    allowedHosts: ['.ts.net'],
    proxy: {
      '/api': {
        target: process.env.VITE_BACKEND_ORIGIN ?? 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
})
