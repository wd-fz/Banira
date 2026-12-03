import type { UiController } from './controller'
import type { Appearance, UiEngine } from './models'

export const engines = [
  { value: 'md3e', label: 'Material 3 Expressive', short: 'MD3E', platform: 'Android · 默认', description: '饱满色块、大圆角与表现力弹簧' },
  { value: 'miuix', label: 'Miuix', short: 'Miuix', platform: 'HyperOS', description: '平滑圆角、大标题与克制的蓝色强调' },
  { value: 'konsta', label: 'Konsta UI · iOS', short: 'iOS', platform: 'iOS 26', description: 'Liquid Glass 液态玻璃、分组列表与浮动标签栏' },
  { value: 'html', label: '极简 HTML', short: '极简 HTML', platform: '低性能设备', description: '浏览器原生控件，零 CSS' },
] as const satisfies readonly { value: UiEngine; label: string; short: string; platform: string; description: string }[]

const key = 'banira.device-appearance'
const defaults: Appearance = { uiEngine: 'md3e', material: 'frost', colorMode: 'system', accent: 'violet', animations: true }

export function normalizeAppearance(stored?: Partial<Appearance> | null): Appearance {
  if (!stored) return { ...defaults }
  return {
    uiEngine: engines.find(engine => engine.value === stored.uiEngine)?.value ?? 'md3e',
    material: stored.material === 'liquid' ? 'liquid' : 'frost',
    colorMode: stored.colorMode === 'light' || stored.colorMode === 'dark' ? stored.colorMode : 'system',
    accent: stored.accent === 'teal' || stored.accent === 'blue' ? stored.accent : 'violet',
    animations: stored.animations !== false,
  }
}

export function readDeviceAppearance() {
  try { return normalizeAppearance(JSON.parse(localStorage.getItem(key) ?? 'null')) } catch { return { ...defaults } }
}

export function saveDeviceAppearance(value: Appearance) {
  try { localStorage.setItem(key, JSON.stringify(value)) } catch { /* Browser storage is optional. */ }
}

export function switchInterface(controller: UiController, path: string, to: UiEngine) {
  controller.transferDemo?.()
  const base = import.meta.env.BASE_URL
  const url = to === 'html' ? `${base}lite.html#${path}` : import.meta.env.MODE === 'pages' ? `${base}#${path}` : path
  // Use the current origin even if the route path begins with two slashes.
  location.replace(location.origin + url)
}
