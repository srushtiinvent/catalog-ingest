import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// In development the Python API runs on :8000; the built site is served by it directly.
export default defineConfig({
  plugins: [react()],
  server: { proxy: { '/api': 'http://127.0.0.1:8000' } },
})
