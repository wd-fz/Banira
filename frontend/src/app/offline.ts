import { ref } from 'vue'
import { registerSW } from 'virtual:pwa-register'

export const online = ref(navigator.onLine)
export const updateReady = ref(false)
window.addEventListener('online', () => { online.value = true })
window.addEventListener('offline', () => { online.value = false })

let update: ReturnType<typeof registerSW> | undefined
export function startOfflineShell() {
  if (update || !import.meta.env.PROD || !window.isSecureContext || !('serviceWorker' in navigator)) return
  update = registerSW({
    onNeedRefresh() { updateReady.value = true },
    onRegisterError() { /* Online use is still available. */ },
  })
}

export async function applyAppUpdate() {
  await update?.(true)
}
