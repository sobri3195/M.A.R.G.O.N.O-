import { defineConfig, loadEnv } from 'vite'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, '.', 'MARGONO_')
  const proxy = { '/api': process.env.MARGONO_API_TARGET ?? env.MARGONO_API_TARGET ?? 'http://127.0.0.1:8765' }
  return { server: { proxy }, preview: { proxy } }
})
