import { createServer as createHttpServer } from 'node:http'
import { once } from 'node:events'
import { afterEach, expect, it, vi } from 'vitest'
import { createServer, resolveConfig } from 'vite'

afterEach(() => vi.unstubAllEnvs())

it('uses the Java gateway by default and rejects a proxy back to Vite', async () => {
  vi.stubEnv('DEEPRESEARCH_DEV_PROXY_TARGET', undefined)
  const config = await resolveConfig({}, 'serve')
  expect(config.server.proxy['/api']).toBe('http://127.0.0.1:8080')
  vi.stubEnv('DEEPRESEARCH_DEV_PROXY_TARGET', 'http://localhost:5173')
  await expect(resolveConfig({}, 'serve')).rejects.toThrow('different port from Vite')
})

it('forwards intake requests and workspace identity to the configured gateway', async () => {
  let received
  const gateway = createHttpServer(async (req, res) => {
    let body = ''
    for await (const chunk of req) body += chunk
    received = { method: req.method, path: req.url, workspace: req.headers['x-workspace-id'], body }
    res.writeHead(204).end()
  })
  let vite, app
  try {
    gateway.listen(0, '127.0.0.1')
    await once(gateway, 'listening')
    vi.stubEnv('DEEPRESEARCH_DEV_PROXY_TARGET', `http://127.0.0.1:${gateway.address().port}`)
    vite = await createServer({
      server: { middlewareMode: true, hmr: false, watch: null },
      optimizeDeps: { noDiscovery: true },
    })
    app = createHttpServer(vite.middlewares).listen(0, '127.0.0.1')
    await once(app, 'listening')
    const path = '/api/research/intakes'
    const body = JSON.stringify({ topic: 'paper bridges' })
    const response = await fetch(`http://127.0.0.1:${app.address().port}${path}`, {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Workspace-ID': 'demo' }, body,
    })
    expect(response.status).toBe(204)
    expect(received).toEqual({ method: 'POST', path, workspace: 'demo', body })
  } finally {
    app?.close()
    await vite?.close()
    gateway.close()
  }
})
