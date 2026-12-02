import tailwindcss from '@tailwindcss/vite'
import vue from '@vitejs/plugin-vue'
import { fileURLToPath } from 'node:url'
import type { Plugin } from 'postcss'
import { defineConfig } from 'vite'

const scopeMd3eUtilities: Plugin = {
  postcssPlugin: 'banira-md3e-utilities',
  Once(root, { result }) {
    if (!result.opts.from?.replaceAll('\\', '/').endsWith('/ui/engines/md3e/styles.css')) return
    root.walkAtRules('layer', layer => {
      if (layer.params !== 'utilities') return
      layer.walkRules(rule => {
        if (rule.parent !== layer) return
        rule.selectors = rule.selectors.map(selector => `:where([data-ui-engine="md3e"]) ${selector}`)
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
    css: { postcss: { plugins: [scopeMd3eUtilities] } },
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
