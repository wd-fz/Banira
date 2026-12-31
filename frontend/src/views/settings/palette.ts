import { hexFromArgb } from '@material/material-color-utilities'
import { computed, reactive, ref, watch, type ComputedRef } from 'vue'
import { colorStyles, isHexColor } from '../../app/interfaceMode'
import type { Accent, Appearance, ColorStyle } from '../../app/models'
import { colorScheme, seedHex } from '../../ui/materialColors'
import { imagePalette } from './imagePalette'

export const presets: [Accent, string][] = [
  ['violet', '鸢尾紫'], ['#a546bd', '兰花紫'], ['#db5392', '蔷薇粉'], ['#c64045', '山茶红'],
  ['#e76b32', '柿子橙'], ['#e29a18', '琥珀黄'], ['#9f9135', '橄榄黄'], ['#829738', '青柠绿'],
  ['#398747', '竹叶绿'], ['teal', '薄荷绿'], ['#148991', '湖水青'], ['#208bc4', '晴空蓝'],
  ['blue', '海盐蓝'], ['#4854b4', '靛青蓝'], ['#627581', '雨雾灰'], ['#865e4f', '可可棕'],
]
export const specs = [{ value: '2021', label: '2021' }, { value: '2025', label: '2025' }] as const

export function usePalette(current: ComputedRef<Appearance>, dark: () => boolean, change: (value: Partial<Appearance>) => void) {
  let ticket = 0
  const seed = computed(() => seedHex(current.value.accent).toLowerCase())
  const selected = computed(() => presets.find(([accent]) => seedHex(accent) === seed.value))
  const hex = ref('')
  const invalid = ref(false)
  const extracting = ref(false)
  const candidates = ref<Accent[]>([])
  const imageError = ref('')
  const styles = computed(() => (Object.keys(colorStyles) as ColorStyle[]).map(style => {
    const scheme = colorScheme(current.value, dark(), style)
    return {
      style, label: colorStyles[style],
      colors: [scheme.primary, scheme.secondaryContainer, scheme.tertiary].map(hexFromArgb),
    }
  }))
  const supportsModern = computed(() => ['tonalSpot', 'neutral', 'vibrant', 'expressive'].includes(current.value.colorStyle))

  watch(seed, () => {
    hex.value = seed.value.toUpperCase()
    invalid.value = false
  }, { immediate: true })

  function choose(accent: Accent) {
    invalid.value = false
    hex.value = seedHex(accent).toUpperCase()
    change({ accent })
  }

  function custom(input: string) {
    const color = (input.startsWith('#') ? input : '#' + input).toLowerCase()
    if (!isHexColor(color)) {
      invalid.value = true
      return
    }
    choose(presets.find(([value]) => seedHex(value) === color)?.[0] ?? color)
  }

  async function extract(event: Event) {
    const input = event.target as HTMLInputElement
    const file = input.files?.[0]
    if (!file || extracting.value) return
    input.value = ''
    const request = ++ticket
    extracting.value = true
    candidates.value = []
    imageError.value = ''
    try {
      const colors = await imagePalette(file)
      if (request === ticket) candidates.value = colors
    } catch (error) {
      if (request !== ticket) return
      imageError.value = error instanceof Error && !(error instanceof DOMException) && error.message
        ? error.message : '无法读取这张图片，请换一张试试。'
    } finally {
      if (request === ticket) extracting.value = false
    }
  }

  function reset() {
    ticket++
    hex.value = seed.value.toUpperCase()
    candidates.value = []
    invalid.value = extracting.value = false
    imageError.value = ''
  }

  function type(event: Event) {
    hex.value = (event.target as HTMLInputElement).value
    invalid.value = false
  }
  return reactive({ seed, selected, hex, invalid, extracting, candidates, imageError, styles, supportsModern,
    type, choose, custom, extract, reset })
}

export type PaletteEditor = ReturnType<typeof usePalette>

export interface AppearanceProps {
  preferred: Appearance
  palette: PaletteEditor
  signedIn: boolean
  pending: boolean
}

export interface AppearanceEvents {
  change: [value: Partial<Appearance>]
  reset: []
  save: []
}
