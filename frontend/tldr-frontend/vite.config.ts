import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, '.', 'TLDR_')
  // The launchers set TLDR_BACKEND_PORT; accept any valid unprivileged port and fall back to the default API port.
  const requested = Number(env.TLDR_BACKEND_PORT)
  const port = Number.isInteger(requested) && requested >= 1024 && requested <= 65535 ? String(requested) : '8765'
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
