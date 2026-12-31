import tailwindcss from '@tailwindcss/vite'
import vue from '@vitejs/plugin-vue'
import { createHash } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import type { Plugin } from 'postcss'
import { defineConfig } from 'vite'
import type { Plugin as VitePlugin } from 'vite'
import { VitePWA } from 'vite-plugin-pwa'

// Both locked modules define a single, unshared wasm32 memory. Lower its
// declared maximum (64 KiB pages) without rewriting any code or offsets.
// An upstream change requires rechecking the memory section and the digest.
function boundedModule(path: string, digest: string, offset: number, descriptor: string, pages: number) {
  const data = readFileSync(new URL('./node_modules/' + path, import.meta.url))
  if (createHash('sha256').update(data).digest('hex') !== digest
    || data.subarray(offset, offset + 9).toString('hex') !== descriptor) {
    throw new Error('Unreviewed WebAssembly memory layout for ' + path)
  }
  // WebAssembly accepts padded unsigned LEB128 within the width of a u32.
  data.set([0x80 | (pages & 127), 0x80 | ((pages >> 7) & 127), 0], offset + 6)
  if (!WebAssembly.validate(data)) throw new Error('Invalid bounded runtime ' + path)
  return data
}

function pythonAssets(): VitePlugin {
  const micro = boundedModule('@micropython/micropython-webassembly-pyscript/micropython.wasm',
    'd5913c9327072e71d3e7a2e9384ea326f7d784bcc2f50a01b602c52bd2bdcafd', 3290, '050701018302808002', 1024)
  const pyodide = boundedModule('pyodide/pyodide.asm.wasm',
    'e14d49ceca9b4a0e274ea918f3a898de2d3880b6e5573a6cfe1a2267ecc70329', 37471, '05070101e003808004', 4096)
  const name = 'assets/micropython-' + createHash('sha256').update(micro).digest('hex').slice(0, 16) + '.wasm'
  const files = new Map([[name, micro], ['pyodide/v1/pyodide.asm.wasm', pyodide]])
  for (const asset of ['pyodide.asm.mjs', 'python_stdlib.zip', 'pyodide-lock.json']) {
    files.set('pyodide/v1/' + asset, readFileSync(new URL('./node_modules/pyodide/' + asset, import.meta.url)))
  }
  let base = '/'
  return {
    name: 'banira-python-assets',
    config: () => ({ define: { __BANIRA_MICRO_WASM__: JSON.stringify(name) } }),
    configResolved(config) { base = config.base },
    configureServer(server) {
      server.middlewares.use((request, response, next) => {
        const file = request.url?.split('?')[0]?.slice(base.length)
        if (!request.url?.startsWith(base) || !file || !files.has(file)) return next()
        response.setHeader('Content-Type', file.endsWith('.wasm') ? 'application/wasm' : file.endsWith('.mjs') ? 'text/javascript' : 'application/octet-stream')
        response.end(files.get(file))
      })
    },
    generateBundle(_options, bundle) {
      // Vite also follows the optional new URL fallback in the upstream worker.
      // Never leave an unbounded spare binary in the published assets.
      for (const asset of Object.values(bundle)) {
        if (asset.type === 'asset' && asset.fileName.endsWith('.wasm')
          && createHash('sha256').update(asset.source).digest('hex') === 'd5913c9327072e71d3e7a2e9384ea326f7d784bcc2f50a01b602c52bd2bdcafd') {
          asset.source = micro
        }
      }
      for (const [fileName, source] of files) this.emitFile({ type: 'asset', fileName, source })
    },
  }
}

const scopeEngineUtilities: Plugin = {
  postcssPlugin: 'banira-engine-utilities',
  Once(root, { result }) {
    const engine = result.opts.from?.replaceAll('\\', '/')
      .match(/\/ui\/engines\/(md3e)\/styles\.css(?:\?.*)?$/)?.[1]
    if (!engine) return
    const scope = `:where([data-ui-engine="${engine}"])`
    root.walkAtRules('layer', layer => {
      if (layer.params !== 'utilities' && layer.params !== 'base') return
      layer.walkRules(rule => {
        if (rule.parent !== layer) return
        rule.selectors = rule.selectors.map(selector => {
          // The library theme also styles the document, text selection and scrollbars.
          // Keep these defaults out of Miuix and the surrounding operations console.
          if (layer.params === 'base') {
            if (selector === 'body' || selector === 'html') return scope
            if (selector === 'html.dark') return scope + '[data-color-mode="dark"]'
            if (selector !== '*' && selector !== '::selection') return selector
          }
          return `${scope} ${selector}`
        })
      })
    })
  },
}

export default defineConfig(({ mode }) => {
  const pages = mode === 'pages'
  const pagesBase = process.env.BANIRA_PAGES_BASE ?? '/Banira/'
  const base = pages ? `${pagesBase.replace(/\/$/, '')}/` : '/'

  return {
    base,
    plugins: [
      vue(), tailwindcss(), pythonAssets(),
      VitePWA({
        injectRegister: null,
        registerType: 'prompt',
        manifest: {
          name: 'Banira 信息技术作业',
          short_name: 'Banira',
          lang: 'zh-CN',
          start_url: base,
          scope: base,
          display: 'standalone',
          background_color: '#f9f5ff',
          theme_color: '#5d4897',
          icons: [192, 512].map(size => ({ src: `icons/banira-${size}.png`, sizes: `${size}x${size}`, type: 'image/png' })),
        },
        strategies: 'injectManifest',
        srcDir: 'src',
        filename: 'sw.ts',
        injectManifest: {
          globPatterns: ['offline.html', 'icons/*.png'],
          minify: true,
        },
      }),
    ],
    worker: { format: 'es' },
    resolve: {
      alias: pages ? [{ find: /^\/src\/main\.ts$/, replacement: fileURLToPath(new URL('./src/demo/main.ts', import.meta.url)) }] : [],
    },
    css: { postcss: { plugins: [scopeEngineUtilities] } },
    server: {
      fs: { allow: [
        fileURLToPath(new URL('.', import.meta.url)),
        fileURLToPath(new URL('../sdk/src/', import.meta.url)),
        ...(pages ? [fileURLToPath(new URL('../examples/', import.meta.url))] : []),
      ] },
      proxy: pages ? undefined : Object.fromEntries(['/api', '/mcp', '/oauth/', '/.well-known/oauth-'].map(path =>
        [path, { target: process.env.BANIRA_API_PROXY ?? 'http://127.0.0.1:5000' }])),
    },
    build: {
      target: 'chrome109',
      assetsInlineLimit: path => /\.woff2?$/i.test(path) ? false : undefined,
      outDir: pages ? 'dist-pages' : 'dist',
      reportCompressedSize: false,
      rolldownOptions: {
        input: {
          main: fileURLToPath(new URL('./index.html', import.meta.url)),
          lite: fileURLToPath(new URL('./lite.html', import.meta.url)),
          python: fileURLToPath(new URL('./python-runner.html', import.meta.url)),
        },
        output: { manualChunks: id => id.includes('/node_modules/zrender/') ? 'chart-renderer' : undefined },
      },
    },
  }
})
