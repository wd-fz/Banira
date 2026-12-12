/// <reference lib="webworker" />
import { ExpirationPlugin } from 'workbox-expiration'
import { cleanupOutdatedCaches, precacheAndRoute, PrecacheFallbackPlugin } from 'workbox-precaching'
import { registerRoute } from 'workbox-routing'
import { CacheFirst, NetworkOnly } from 'workbox-strategies'

declare const self: ServiceWorkerGlobalScope & { __WB_MANIFEST: { url: string; revision: string | null }[] }

// Keep the offline fallback independent of all student data and API responses.
cleanupOutdatedCaches()
precacheAndRoute(self.__WB_MANIFEST)
registerRoute(({ request, sameOrigin }) => sameOrigin && request.mode === 'navigate',
  new NetworkOnly({ plugins: [new PrecacheFallbackPlugin({ fallbackURL: 'offline.html' })] }))

const scope = new URL(self.registration.scope).pathname
registerRoute(({ url, sameOrigin }) =>
  sameOrigin && url.pathname.startsWith(scope + 'assets/')
    && /-[A-Za-z0-9_\-]{8,}\.(?:js|mjs|css|woff2?|wasm|webp)$/.test(url.pathname),
new CacheFirst({
  cacheName: 'banira-static:' + scope,
  plugins: [{
    async cacheWillUpdate({ response }) {
      if (response.status !== 200 || response.redirected
        || /no-store|private/i.test(response.headers.get('Cache-Control') ?? '')) return null
      return response
    },
  }, new ExpirationPlugin({ maxEntries: 450, maxAgeSeconds: 31 * 24 * 60 * 60, purgeOnQuotaError: true })],
}))

self.addEventListener('message', event => {
  if (event.data?.type === 'SKIP_WAITING') event.waitUntil(self.skipWaiting())
})
