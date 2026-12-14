import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// 前端构建产物输出到 frontend/dist，由 FastAPI (backend/main.py) 统一托管，
// 这样生产环境只需要一个服务、一个端口。
//
// GitHub Pages 部署时由 workflow 注入 VITE_BASE=/<仓库名>/ 与 VITE_STATIC=1：
//   - base 决定静态资源与 public/api 下 JSON 的前缀
//   - VITE_STATIC 让 src/api.js 走静态文件而不是请求后端
const isStatic = process.env.VITE_STATIC === '1'

export default defineConfig({
  // vite 读的是 VITE_ 前缀的环境变量；这里做一次映射
  base: process.env.VITE_BASE || '/',
  // public/ 里只有静态站导出的 api/（约 53 MB）。普通构建不需要它，
  // 带上只会让本地 dist 变大、构建变慢，所以只在静态构建时启用。
  publicDir: isStatic ? 'public' : false,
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
