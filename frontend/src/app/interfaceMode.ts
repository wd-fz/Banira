import type { UiController } from './controller'
import type { Appearance, ColorStyle, UiEngine } from './models'

export const styledEngines = [
  { value: 'md3e', label: 'Material 3 Expressive', short: 'MD3E', platform: 'Android · 默认', description: '圆润控件与弹簧动效' },
  { value: 'miuix', label: 'Miuix', short: 'Miuix', platform: 'HyperOS 风格', description: '分组列表与大标题' },
] as const

export const engines = [...styledEngines, { value: 'html', label: '极简 HTML' }] as const

const key = 'banira.device-appearance'
// Keep validation shared with the CSS-free entry without importing the palette generator.
export const colorStyles = {
  tonalSpot: '柔和', neutral: '中性', vibrant: '鲜艳', expressive: '表现力', rainbow: '彩虹',
  fruitSalad: '缤纷', monochrome: '单色', fidelity: '保真', content: '原色',
} satisfies Record<ColorStyle, string>
export const defaultAppearance: Readonly<Appearance> = {
  uiEngine: 'md3e', colorMode: 'system', accent: 'violet', animations: true,
  colorStyle: 'tonalSpot', colorSpec: '2025', contrast: 0, pureBlack: false, miuixMonet: false, fontScale: 100,
}

export function isHexColor(value: unknown): value is `#${string}` {
  return typeof value === 'string' && /^#[0-9a-f]{6}$/i.test(value)
}

export function normalizeAppearance(stored?: Partial<Appearance> | null): Appearance {
  if (!stored) return { ...defaultAppearance }
  return {
    uiEngine: engines.find(engine => engine.value === stored.uiEngine)?.value ?? 'md3e',
    colorMode: stored.colorMode === 'light' || stored.colorMode === 'dark' ? stored.colorMode : 'system',
    accent: stored.accent === 'teal' || stored.accent === 'blue' || isHexColor(stored.accent) ? stored.accent : 'violet',
    colorStyle: typeof stored.colorStyle === 'string' && Object.hasOwn(colorStyles, stored.colorStyle)
      ? stored.colorStyle : defaultAppearance.colorStyle,
    colorSpec: stored.colorSpec === '2021' ? '2021' : '2025',
    contrast: typeof stored.contrast === 'number' && Number.isInteger(stored.contrast)
      && stored.contrast >= 0 && stored.contrast <= 100 ? stored.contrast : 0,
    pureBlack: stored.pureBlack === true,
    miuixMonet: stored.miuixMonet === true,
    fontScale: typeof stored.fontScale === 'number' && stored.fontScale % 5 === 0
      && stored.fontScale >= 90 && stored.fontScale <= 125 ? stored.fontScale : 100,
    animations: stored.animations !== false,
  }
}

export function readDeviceAppearance() {
  try {
    const stored = JSON.parse(localStorage.getItem(key) ?? 'null')
    const normalized = normalizeAppearance(stored)
    if (stored?.uiEngine && stored.uiEngine !== normalized.uiEngine) saveDeviceAppearance(normalized)
    return normalized
  } catch { return { ...defaultAppearance } }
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
