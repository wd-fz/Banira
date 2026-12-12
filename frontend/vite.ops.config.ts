import tailwindcss from '@tailwindcss/vite'
import { fileURLToPath } from 'node:url'
import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vite'
import { VitePWA } from 'vite-plugin-pwa'

export default defineConfig({
  root: fileURLToPath(new URL('./ops', import.meta.url)),
  publicDir: false,
  worker: { format: 'es' },
  plugins: [vue(), tailwindcss(), VitePWA({ disable: true, injectRegister: null, manifest: false })],
  build: {
    outDir: fileURLToPath(new URL('./dist-ops', import.meta.url)),
    emptyOutDir: true,
  },
})
