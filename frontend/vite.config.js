import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// 前端构建产物输出到 frontend/dist，由 FastAPI (backend/main.py) 统一托管，
// 这样生产环境只需要一个服务、一个端口。
export default defineConfig({
  plugins: [react()],
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    // ECharts 体积较大，拆成独立 chunk，避免首屏主包过大
    rollupOptions: {
      output: {
        manualChunks: {
          echarts: ['echarts'],
          react: ['react', 'react-dom'],
        },
      },
    },
    chunkSizeWarningLimit: 1200,
  },
  server: {
    port: 5173,
    // 本地开发时把 /api 代理到 FastAPI
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
})
