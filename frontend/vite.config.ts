import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig(({ command, mode }) => {
  if (command === 'build') return { plugins: [vue()] }

  // Research intake, authorization and publication are owned by the Java gateway.
  const { DEEPRESEARCH_DEV_PROXY_TARGET } = loadEnv(mode, '.', 'DEEPRESEARCH_DEV_PROXY_TARGET')
  const target = new URL(DEEPRESEARCH_DEV_PROXY_TARGET ?? 'http://127.0.0.1:8080')
  if (!['http:', 'https:'].includes(target.protocol) || target.href !== target.origin + '/') {
    throw new Error('DEEPRESEARCH_DEV_PROXY_TARGET must be an HTTP(S) origin')
  }

  return {
    plugins: [vue(), {
      name: 'check-dev-gateway',
      configResolved({ server }) {
        if (['localhost', '127.0.0.1', '0.0.0.0', '[::1]'].includes(target.hostname)
          && Number(target.port || (target.protocol === 'https:' ? 443 : 80)) === server.port) {
          throw new Error('DEEPRESEARCH_DEV_PROXY_TARGET must use a different port from Vite')
        }
      },
    }],
    server: {
      port: 5173,
      strictPort: true,
      proxy: { '/api': target.origin, '/healthz': target.origin, '/livez': target.origin, '/readyz': target.origin },
    },
  }
})
