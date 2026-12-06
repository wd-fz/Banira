import type { UiController } from './controller'
import type { Appearance, UiEngine } from './models'

export const styledEngines = [
  { value: 'md3e', label: 'Material 3 Expressive', short: 'MD3E', platform: 'Android · 默认', description: '饱满色块、大圆角与表现力弹簧' },
  { value: 'miuix', label: 'Miuix', short: 'Miuix', platform: 'HyperOS 风格', description: '大标题、分组列表与蓝色强调' },
  { value: 'konsta', label: 'Konsta UI · iOS', short: 'iOS', platform: 'iOS 风格', description: '分组列表、圆角按钮与悬浮标签栏' },
] as const

export const engines = [...styledEngines, { value: 'html', label: '极简 HTML' }] as const

const key = 'banira.device-appearance'
const defaults: Appearance = { uiEngine: 'md3e', colorMode: 'system', accent: 'violet', animations: true }

export function normalizeAppearance(stored?: Partial<Appearance> | null): Appearance {
  if (!stored) return { ...defaults }
  return {
    uiEngine: engines.find(engine => engine.value === stored.uiEngine)?.value ?? 'md3e',
    colorMode: stored.colorMode === 'light' || stored.colorMode === 'dark' ? stored.colorMode : 'system',
    accent: stored.accent === 'teal' || stored.accent === 'blue' ? stored.accent : 'violet',
    animations: stored.animations !== false,
  }
}

export function readDeviceAppearance() {
  try { return normalizeAppearance(JSON.parse(localStorage.getItem(key) ?? 'null')) } catch { return { ...defaults } }
}

export function saveDeviceAppearance(value: Appearance) {
  try { localStorage.setItem(key, JSON.stringify(normalizeAppearance(value))) } catch { /* Browser storage is optional. */ }
}

export function switchInterface(controller: UiController, path: string, to: UiEngine) {
  controller.transferDemo?.()
  const base = import.meta.env.BASE_URL
  const url = to === 'html' ? `${base}lite.html#${path}` : import.meta.env.MODE === 'pages' ? `${base}#${path}` : path
  // Use the current origin even if the route path begins with two slashes.
  location.replace(location.origin + url)
}
