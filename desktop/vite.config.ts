import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    // 避开常见的 5173:本机还有其他 vite 项目在跑,固定用独立端口防串台。
    port: 5273,
    strictPort: true,
  },
})
