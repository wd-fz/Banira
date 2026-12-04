import tailwindcss from '@tailwindcss/vite'
import vue from '@vitejs/plugin-vue'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import type { Plugin } from 'postcss'
import { defineConfig } from 'vite'
import type { Plugin as VitePlugin } from 'vite'

// Full Python (Pyodide) loads these from <base>pyodide/ at run time, only when
// a student or teacher picks it. They are served in development and copied
// into the build as they are; nothing else in the app imports them.
const pyodideFiles = ['pyodide.asm.mjs', 'pyodide.asm.wasm', 'python_stdlib.zip', 'pyodide-lock.json']
const pyodideRoot = fileURLToPath(new URL('./node_modules/pyodide/', import.meta.url))
function pyodideAssets(): VitePlugin {
  let base = '/'
  return {
    name: 'banira-pyodide-assets',
    configResolved(config) { base = config.base },
    configureServer(server) {
      server.middlewares.use((request, response, next) => {
        const name = request.url?.split('?')[0]?.slice((base + 'pyodide/').length)
        if (!request.url?.startsWith(base + 'pyodide/') || !name || !pyodideFiles.includes(name)) return next()
        response.setHeader('Content-Type', name.endsWith('.wasm') ? 'application/wasm' : name.endsWith('.mjs') ? 'text/javascript' : 'application/octet-stream')
        response.end(readFileSync(pyodideRoot + name))
      })
    },
    generateBundle() {
      for (const name of pyodideFiles) this.emitFile({ type: 'asset', fileName: 'pyodide/' + name, source: readFileSync(pyodideRoot + name) })
    },
  }
}

const scopeEngineUtilities: Plugin = {
  postcssPlugin: 'banira-engine-utilities',
  Once(root, { result }) {
    const engine = result.opts.from?.replaceAll('\\', '/')
      .match(/\/ui\/engines\/(md3e|konsta)\/(?:styles|library)\.css(?:\?.*)?$/)?.[1]
    if (!engine) return
    root.walkAtRules('layer', layer => {
      if (layer.params !== 'utilities') return
      layer.walkRules(rule => {
        if (rule.parent !== layer) return
        rule.selectors = rule.selectors.map(selector => `:where([data-ui-engine="${engine}"]) ${selector}`)
      })
    })
  },
}

export default defineConfig(({ mode }) => {
  const pages = mode === 'pages'
  const pagesBase = process.env.BANIRA_PAGES_BASE ?? '/Banira/'

  return {
    base: pages ? `${pagesBase.replace(/\/$/, '')}/` : '/',
    plugins: [vue(), tailwindcss(), pyodideAssets()],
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
      proxy: pages ? undefined : { '/api': { target: process.env.BANIRA_API_PROXY ?? 'http://127.0.0.1:5000' } },
    },
    build: {
      outDir: pages ? 'dist-pages' : 'dist',
      reportCompressedSize: false,
      rollupOptions: {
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
