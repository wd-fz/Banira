<script setup lang="ts">
import { Check, ImagePlus, Pipette } from '@lucide/vue'
import { hexFromArgb } from '@material/material-color-utilities'
import { computed, ref, watch } from 'vue'
import { colorStyles, isHexColor } from '../../app/interfaceMode'
import type { Accent, Appearance, ColorStyle } from '../../app/models'
import { colorScheme, seedHex } from '../../ui/materialColors'
import AppButton from '../../ui/components/AppButton.vue'
import AppSegmented from '../../ui/components/AppSegmented.vue'
import AppSlider from '../../ui/components/AppSlider.vue'
import { imagePalette } from './imagePalette'

const props = defineProps<{ value: Appearance; dark: boolean }>()
const emit = defineEmits<{ change: [value: Partial<Appearance>] }>()
const presets: [Accent, string][] = [
  ['violet', '鸢尾紫'], ['#a546bd', '兰花紫'], ['#db5392', '蔷薇粉'], ['#c64045', '山茶红'],
  ['#e76b32', '柿子橙'], ['#e29a18', '琥珀黄'], ['#9f9135', '橄榄黄'], ['#829738', '青柠绿'],
  ['#398747', '竹叶绿'], ['teal', '薄荷绿'], ['#148991', '湖水青'], ['#208bc4', '晴空蓝'],
  ['blue', '海盐蓝'], ['#4854b4', '靛青蓝'], ['#627581', '雨雾灰'], ['#865e4f', '可可棕'],
]
const specs = [{ value: '2021', label: '2021' }, { value: '2025', label: '2025' }] as const
const seed = computed(() => seedHex(props.value.accent).toLowerCase())
const selected = computed(() => presets.find(([accent]) => seedHex(accent) === seed.value))
const hex = ref('')
const invalid = ref(false)
const imageInput = ref<HTMLInputElement>()
const extracting = ref(false)
const candidates = ref<Accent[]>([])
const imageError = ref('')
const styles = computed(() => (Object.keys(colorStyles) as ColorStyle[]).map(style => {
  const scheme = colorScheme(props.value, props.dark, style)
  return {
    style, label: colorStyles[style],
    colors: [scheme.primary, scheme.secondaryContainer, scheme.tertiary].map(hexFromArgb),
  }
}))
const supportsModern = computed(() => ['tonalSpot', 'neutral', 'vibrant', 'expressive'].includes(props.value.colorStyle))

watch(seed, () => {
  hex.value = seed.value.toUpperCase()
  invalid.value = false
}, { immediate: true })

function choose(accent: Accent) {
  invalid.value = false
  hex.value = seedHex(accent).toUpperCase()
  emit('change', { accent })
}

function custom(input: string) {
  const color = (input.startsWith('#') ? input : '#' + input).toLowerCase()
  if (!isHexColor(color)) {
    invalid.value = true
    return
  }
  choose(presets.find(([value]) => seedHex(value) === color)?.[0] ?? color)
}

async function extract() {
  const file = imageInput.value?.files?.[0]
  if (!file || extracting.value) return
  imageInput.value!.value = ''
  extracting.value = true
  candidates.value = []
  imageError.value = ''
  try {
    candidates.value = await imagePalette(file)
  } catch (error) {
    imageError.value = error instanceof Error && !(error instanceof DOMException) && error.message
      ? error.message : '无法读取这张图片，请换一张试试。'
  } finally {
    extracting.value = false
  }
}
</script>

<template>
  <div class="palette-editor">
    <div class="palette-preview" role="img" :aria-label="`配色预览，${selected?.[1] ?? '自定义'}，${colorStyles[value.colorStyle]}`">
      <div>
        <strong>{{ selected?.[1] ?? '自定义' }}</strong>
        <span>{{ colorStyles[value.colorStyle] }} · {{ seed.toUpperCase() }}</span>
      </div>
      <svg viewBox="0 0 172 104" aria-hidden="true" focusable="false">
        <path fill="var(--app-tertiary-container)" d="M75 104a76 76 0 0 1 152 0Z" />
        <circle cx="138" cy="31" r="15" fill="var(--app-tertiary)" />
        <path fill="var(--app-secondary-container)" d="M6 104Q40 44 94 73T172 64V104Z" />
        <path fill="var(--app-secondary)" d="M66 104Q94 56 130 64T172 48V104Z" />
        <path fill="var(--app-primary)" d="M0 104Q28 68 70 84T172 78V104Z" />
        <g transform="rotate(-9 75 54)">
          <rect x="31" y="20" width="86" height="68" rx="13" fill="var(--app-paper)" />
          <circle cx="49" cy="38" r="7" fill="var(--app-primary)" />
          <path stroke="var(--app-on-surface)" stroke-linecap="round" stroke-width="5" d="M64 38H99" />
          <path stroke="var(--app-outline)" stroke-linecap="round" stroke-width="4" d="M44 53H93" />
          <rect x="42" y="64" width="39" height="13" rx="6.5" fill="var(--app-primary)" />
          <path stroke="var(--app-tertiary)" stroke-linejoin="round" stroke-linecap="round" stroke-width="4" fill="none" d="m91 70 4 4 8-9" />
        </g>
      </svg>
    </div>
    <fieldset>
      <legend class="app-field-label">主题色</legend>
      <div class="swatches">
        <button v-for="[accent, name] in presets" :key="accent" type="button" :aria-label="name" :title="name"
          :aria-pressed="selected?.[0] === accent" :style="{ '--seed': seedHex(accent) }" @click="choose(accent)">
          <Check v-if="selected?.[0] === accent" :size="17" aria-hidden="true" />
        </button>
      </div>
      <div class="custom-row">
        <div class="custom-seed">
          <label :style="{ backgroundColor: seed }" title="自定义颜色">
            <Pipette :size="16" aria-hidden="true" />
            <input type="color" aria-label="自定义颜色" :value="seed" @input="custom(($event.target as HTMLInputElement).value)">
          </label>
          <input v-model="hex" type="text" aria-label="十六进制颜色" autocomplete="off" spellcheck="false"
            placeholder="#7256B2" :aria-invalid="invalid" @input="invalid = false" @change="custom(hex)"
            @keydown.enter.prevent="custom(hex)" @keydown.esc="choose(value.accent)">
        </div>
        <AppButton size="xs" variant="outlined" :loading="extracting" @click="imageInput?.click()">
          <ImagePlus :size="17" aria-hidden="true" />图片取色
        </AppButton>
        <input ref="imageInput" hidden type="file" aria-label="选择取色图片" accept="image/png,image/jpeg,image/webp" @change="extract">
      </div>
      <p v-if="invalid" class="color-error" role="alert">请输入六位十六进制颜色，例如 #7256B2。当前配色未变。</p>
      <p v-if="imageError" class="color-error" role="alert">{{ imageError }}</p>
      <p v-else class="color-hint" role="status">{{ candidates.length ? '选择一种提取色' : '图片仅在本机取色，不会上传。' }}</p>
      <div v-if="candidates.length" class="swatches extracted">
        <button v-for="color in candidates" :key="color" type="button" :aria-label="'使用 ' + color" :title="color"
          :aria-pressed="seed === color" :style="{ '--seed': color }" @click="choose(color)">
          <Check v-if="seed === color" :size="17" aria-hidden="true" />
        </button>
      </div>
    </fieldset>
    <fieldset>
      <legend class="app-field-label">配色风格</legend>
      <div class="style-options">
        <button v-for="entry in styles" :key="entry.style" type="button" :aria-pressed="entry.style === value.colorStyle"
          @click="emit('change', { colorStyle: entry.style })">
          <span class="palette-sample" aria-hidden="true">
            <i v-for="(color, i) in entry.colors" :key="i" :style="{ backgroundColor: color }" />
          </span>
          {{ entry.label }}
          <Check v-if="entry.style === value.colorStyle" class="chosen" :size="14" aria-hidden="true" />
        </button>
      </div>
    </fieldset>
    <div class="spec-row">
      <span class="app-field-label">配色规范</span>
      <AppSegmented v-if="supportsModern" label="配色规范" :model-value="value.colorSpec" :options="specs"
        @update:model-value="emit('change', { colorSpec: $event })" />
      <span v-else class="color-hint">此风格使用 2021 规范</span>
    </div>
    <AppSlider label="对比度" :min="0" :max="100" :step="5" :display="value.contrast ? '+' + value.contrast + '%' : '标准'"
      :model-value="value.contrast" @update:model-value="emit('change', { contrast: $event })" />
  </div>
</template>

<style scoped>
.palette-editor {
  container: palette / inline-size;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 1rem;
}
.palette-preview {
  display: flex;
  align-items: center;
  gap: .35rem;
  justify-content: space-between;
  overflow: hidden;
  border-radius: var(--app-radius-card);
  background: var(--app-primary-container);
  color: var(--app-on-primary-container);
}
.palette-preview div { padding: .8rem 0 .8rem 1.1rem; }
.palette-preview strong { display: block; font-size: 1.3rem; font-weight: 700; }
.palette-preview span { font-size: .81rem; font-variant-numeric: tabular-nums; }
.palette-preview svg { align-self: end; width: min(48%, 176px); flex: none; }
.swatches {
  display: grid;
  grid-template-columns: repeat(8, minmax(0, 1fr));
  gap: 3px;
  margin: .45rem 0 .65rem;
}
.swatches button {
  position: relative;
  display: grid;
  place-items: center;
  min-height: 42px;
  border-radius: 50%;
}
.swatches button::before {
  content: '';
  width: min(80%, 34px);
  aspect-ratio: 1;
  border-radius: 50%;
  background: var(--seed);
  box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--app-on-surface) 12%, transparent);
}
.swatches button[aria-pressed="true"]::before { outline: 2px solid var(--app-primary); outline-offset: 2px; }
.swatches svg { position: absolute; color: white; filter: drop-shadow(0 1px 2px #0009); stroke-width: 3; }
.swatches.extracted { grid-template-columns: repeat(5, minmax(0, 46px)); }
.custom-row, .spec-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: .5rem;
}
.custom-seed {
  display: flex;
  align-items: center;
  gap: .5rem;
  min-height: 42px;
  padding-inline: .45rem .65rem;
  border: 1px solid var(--app-outline);
  border-radius: var(--app-radius-row);
  background: var(--app-paper);
}
.custom-seed:focus-within { outline: 2px solid var(--app-primary); outline-offset: 1px; }
.custom-seed:has([aria-invalid="true"]) { border-color: var(--app-error); }
.custom-seed label {
  display: grid;
  place-items: center;
  position: relative;
  width: 30px;
  height: 30px;
  border-radius: 8px;
  color: white;
}
.custom-seed svg { filter: drop-shadow(0 1px 2px #000a); }
.custom-seed input[type=color] { position: absolute; width: 100%; height: 100%; opacity: 0; cursor: pointer; }
.custom-seed input[type=text] {
  width: 7.5ch;
  border: 0;
  background: transparent;
  padding: 0;
  font: 600 .94rem/1.6 ui-monospace, monospace;
  outline: 0;
}
.color-hint, .color-error { font-size: .8rem; color: var(--app-muted); }
.custom-row ~ p { margin-top: .35rem; }
.color-error { color: var(--app-error); }
.style-options {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: .45rem;
  padding-top: .45rem;
}
.style-options button {
  display: flex;
  position: relative;
  align-items: center;
  justify-content: center;
  flex-direction: column;
  gap: .15rem;
  padding: .6rem .15rem .38rem;
  font-size: .83rem;
  font-weight: 600;
  color: var(--app-on-surface);
  background: var(--app-surface-low);
  border: 1px solid var(--app-border);
  border-radius: var(--app-radius-row);
}
.style-options button[aria-pressed=true] {
  color: var(--app-primary);
  background: var(--app-paper);
  border-color: var(--app-primary);
  box-shadow: inset 0 0 0 1px var(--app-primary);
}
.chosen { position: absolute; top: .25rem; right: .25rem; }
.palette-sample { display: flex; }
.spec-row :deep(.m-tab-row) { min-width: 150px; }
.palette-sample i { width: 19px; height: 19px; border: 1px solid var(--app-paper); border-radius: 50%; }
.palette-sample i + i { margin-left: -4px; }
@media (hover: hover) {
  .swatches button:hover::before { outline: 2px solid var(--app-outline); outline-offset: 2px; }
  .style-options button:hover { border-color: var(--app-primary); }
}
@container palette (width < 306px) {
  .swatches:not(.extracted) { grid-template-columns: repeat(4, minmax(0, 1fr)); }
  .palette-preview div { padding-left: .7rem; }
  .palette-preview svg { width: 42%; }
  .style-options { gap: .32rem; }
  .chosen { width: 11px; right: 4px; top: 3px; }
}
</style>
