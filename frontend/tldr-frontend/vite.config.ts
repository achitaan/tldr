import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, '.', 'TLDR_')
  const port = env.TLDR_BACKEND_PORT === '8766' ? '8766' : '8765'
  return {
  plugins: [react()],
  optimizeDeps: {
    exclude: ['@tabler/icons-react'],
  },
  server: {
    proxy: {
      '/api': `http://127.0.0.1:${port}`,
      '/media': `http://127.0.0.1:${port}`,
    },
  },
  }
})
