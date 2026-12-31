<script setup lang="ts">
import { ImagePlus, Pipette } from '@lucide/vue'
import { ref } from 'vue'
import { colorStyles } from '../../../app/interfaceMode'
import type { Appearance } from '../../../app/models'
import { presets, specs, type PaletteEditor } from '../../../views/settings/palette'
import { seedHex } from '../../materialColors'
import AppButton from '../../components/AppButton.vue'
import AppDialog from '../../components/AppDialog.vue'
import AppOption from '../../components/AppOption.vue'
import AppSegmented from '../../components/AppSegmented.vue'
import AppSlider from '../../components/AppSlider.vue'
import { useMiuix } from '..'

defineProps<{ value: Appearance; palette: PaletteEditor }>()
const emit = defineEmits<{ change: [value: Partial<Appearance>] }>()
const { MiuixArrowPreference } = useMiuix()
const picker = ref<'seed' | 'style'>()
const imageInput = ref<HTMLInputElement>()
</script>

<template>
  <div class="palette-editor mx-palette">
    <MiuixArrowPreference title="主题色" aria-label="主题色" aria-haspopup="dialog"
      :hold-down="picker === 'seed'" @click="picker = 'seed'">
      <template #end>
        <span class="mx-seed" :style="{ background: palette.seed }" />{{ palette.selected?.[1] ?? '自定义' }}
      </template>
    </MiuixArrowPreference>
    <div class="mx-custom">
      <div class="mx-hex">
        <label class="mx-pick" title="自定义颜色">
          <Pipette :size="19" aria-hidden="true" />
          <input type="color" aria-label="自定义颜色" :value="palette.seed" @input="palette.custom(($event.target as HTMLInputElement).value)" />
        </label>
        <input :value="palette.hex" type="text" aria-label="十六进制颜色" autocomplete="off" spellcheck="false" placeholder="#7256B2"
          :aria-invalid="palette.invalid" @input="palette.type" @change="palette.custom(palette.hex)"
          @keydown.enter.prevent="palette.custom(palette.hex)" @keydown.esc="palette.choose(value.accent)" />
      </div>
      <AppButton size="xs" variant="tonal" :loading="palette.extracting" @click="imageInput?.click()">
        <ImagePlus :size="16" aria-hidden="true" />图片取色
      </AppButton>
      <input ref="imageInput" type="file" hidden aria-label="选择取色图片" accept="image/png,image/jpeg,image/webp" @change="palette.extract" />
    </div>
    <div class="mx-hints">
      <p v-if="palette.invalid" role="alert">请输入六位十六进制颜色，例如 #7256B2。当前配色未变。</p>
      <p v-if="palette.imageError" role="alert">{{ palette.imageError }}</p>
      <p v-else role="status">{{ palette.candidates.length ? '选择一种提取色' : '图片仅在本机取色，不会上传。' }}</p>
      <AppOption v-for="color in palette.candidates" :key="color" :label="'使用 ' + color" :selected="palette.seed === color" @click="palette.choose(color)">
        <template #icon><span class="mx-seed" :style="{ background: color }" /></template>
      </AppOption>
    </div>
    <MiuixArrowPreference title="配色风格" aria-label="配色风格" aria-haspopup="dialog" :hold-down="picker === 'style'" @click="picker = 'style'">
      <template #end>{{ colorStyles[value.colorStyle] }}</template>
    </MiuixArrowPreference>
    <div class="mx-spec">
      <span>配色规范</span>
      <AppSegmented v-if="palette.supportsModern" label="配色规范" :model-value="value.colorSpec" :options="specs"
        @update:model-value="emit('change', { colorSpec: $event })" />
      <span v-else class="muted">此风格使用 2021 规范</span>
    </div>
    <AppSlider label="对比度" :min="0" :max="100" :step="5" :display="value.contrast ? '+' + value.contrast + '%' : '标准'"
      :model-value="value.contrast" @update:model-value="emit('change', { contrast: $event })" />

    <AppDialog :open="picker === 'seed'" title="主题色" presentation="sheet" @close="picker = undefined">
      <div class="mx-picker">
        <AppOption v-for="[accent, name] in presets" :key="accent" :label="name" :selected="palette.selected?.[0] === accent"
          @click="palette.choose(accent); picker = undefined">
          <template #icon><span class="mx-seed" :style="{ background: seedHex(accent) }" /></template>
        </AppOption>
      </div>
    </AppDialog>
    <AppDialog :open="picker === 'style'" title="配色风格" presentation="sheet" @close="picker = undefined">
      <div class="mx-picker">
        <AppOption v-for="entry in palette.styles" :key="entry.style" :label="entry.label" :selected="entry.style === value.colorStyle"
          @click="emit('change', { colorStyle: entry.style }); picker = undefined">
          <template #icon>
            <span class="mx-sample" aria-hidden="true"><i v-for="(color, i) in entry.colors" :key="i" :style="{ background: color }" /></span>
          </template>
        </AppOption>
      </div>
    </AppDialog>
  </div>
</template>

<style scoped>
.mx-palette :deep(.m-arrow-preference__end-extra) { color: var(--app-muted); font-size: .9rem; gap: .5rem; }
.mx-seed { display: inline-block; width: 24px; height: 24px; border-radius: 50%; }
.mx-custom, .mx-spec { display: flex; padding-inline: 20px; align-items: center; flex-wrap: wrap; gap: .55rem; }
.mx-hex { display: flex; align-items: center; flex: 1 1 8.5rem; background: var(--app-surface-low); border-radius: 14px; }
.mx-hex:focus-within { outline: 2px solid var(--app-primary); }
.mx-pick { position: relative; flex: none; display: grid; place-items: center; width: 42px; height: 44px; }
.mx-pick input { position: absolute; inset: 0; opacity: 0; width: 100%; height: 100%; cursor: pointer; }
.mx-hex > input { min-width: 0; width: 100%; padding-right: .4rem; outline: none; background: transparent; border: none; }
.mx-hints { padding: .6rem 20px .75rem; font-size: .84rem; color: var(--app-muted); }
.mx-hints p[role="alert"] { color: var(--app-error); }
.mx-spec { justify-content: space-between; padding-block: .5rem; }
.mx-palette .app-slider { padding: 1rem 20px; }
.mx-picker { max-height: min(65dvh, 36rem); overflow-y: auto; overscroll-behavior: contain; }
.mx-picker :deep(.m-basic-component) { border-radius: 15px; }
.mx-picker :deep([aria-pressed=true]) { background: var(--app-primary-container); }
.mx-sample { display: flex; }
.mx-sample i { border-radius: 50%; width: 22px; height: 22px; border: 2px solid var(--app-paper); }
.mx-sample i + i { margin-left: -7px; }
</style>
