import tailwindcss from '@tailwindcss/vite'
import vue from '@vitejs/plugin-vue'
import { fileURLToPath } from 'node:url'
import type { Plugin } from 'postcss'
import { defineConfig } from 'vite'

// Each engine compiles its own Tailwind utilities. They're scoped to that engine, so classes
// two engines share (bg-primary, say) can't restyle the other engine's controls.
const scopeEngineUtilities: Plugin = {
  postcssPlugin: 'banira-engine-utilities',
  Once(root, { result }) {
    const engine = /\/ui\/engines\/(\w+)\/styles\.css$/.exec(result.opts.from?.replaceAll('\\', '/') ?? '')?.[1]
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
    plugins: [vue(), tailwindcss()],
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
        output: { manualChunks: id => id.includes('/node_modules/zrender/') ? 'chart-renderer' : undefined },
      },
    },
  }
})
