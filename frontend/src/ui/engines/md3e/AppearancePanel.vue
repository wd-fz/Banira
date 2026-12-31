<script setup lang="ts">
import { MCard } from '@m3ui-vue/m3ui-vue'
import { RotateCcw } from '@lucide/vue'
import { styledEngines } from '../../../app/interfaceMode'
import type { AppearanceEvents, AppearanceProps } from '../../../views/settings/palette'
import AppButton from '../../components/AppButton.vue'
import AppOption from '../../components/AppOption.vue'
import AppSegmented from '../../components/AppSegmented.vue'
import AppSlider from '../../components/AppSlider.vue'
import AppSwitch from '../../components/AppSwitch.vue'
import { useUiEngine } from '..'
import ThemePalette from './ThemePalette.vue'

defineProps<AppearanceProps>()
const emit = defineEmits<AppearanceEvents>()
const engine = useUiEngine()
const modes = [
  { value: 'system', label: '跟随系统' },
  { value: 'light', label: '浅色' },
  { value: 'dark', label: '深色' },
] as const
</script>

<template>
  <MCard id="appearance" class="md-appearance stack appearance-panel" shape="extra-large-increased" variant="filled" container-color="surface-container-low">
    <div class="section-heading">
      <h2>界面外观</h2>
      <AppButton size="xs" variant="text" :disabled="pending" @click="emit('reset')">
        <RotateCcw :size="15" aria-hidden="true" />恢复默认
      </AppButton>
    </div>
    <p class="muted theme-scope">{{ signedIn ? '实时预览，保存后在其他设备登录也会生效。' : '更改会自动保存在此浏览器，登录后使用账号设置。' }}</p>
    <div class="appearance-layout">
      <div class="stack">
        <fieldset class="section-stack">
          <legend class="app-field-label">界面引擎</legend>
          <div class="engine-options">
            <AppOption v-for="option in styledEngines" :key="option.value" class="engine-option" :data-engine="option.value"
              :label="option.label" :description="`${option.platform} · ${option.description}`" :selected="preferred.uiEngine === option.value"
              :busy="engine.loading === option.value" :disabled="pending" @click="emit('change', { uiEngine: option.value })">
              <template #icon><span class="engine-preview" aria-hidden="true"><i /><i /><i /></span></template>
            </AppOption>
          </div>
        </fieldset>
        <fieldset class="section-stack mode-options">
          <legend class="app-field-label">颜色模式</legend>
          <AppSegmented :model-value="preferred.colorMode" :options="modes" label="颜色模式"
            @update:model-value="emit('change', { colorMode: $event })" />
        </fieldset>
      </div>
      <div class="stack">
        <AppSwitch :model-value="preferred.pureBlack" label="深色时使用纯黑背景"
          @update:model-value="emit('change', { pureBlack: $event })" />
        <AppSlider label="界面字号" :min="90" :max="125" :step="5" :display="preferred.fontScale + '%'"
          :model-value="preferred.fontScale" @update:model-value="emit('change', { fontScale: $event })" />
        <AppSwitch :model-value="preferred.animations" label="显示界面动画" @update:model-value="emit('change', { animations: $event })" />
      </div>
      <ThemePalette :palette="palette" :value="preferred" @change="emit('change', $event)" />
    </div>
    <div class="appearance-actions">
      <form v-if="signedIn" class="button-row" @submit.prevent="emit('save')">
        <slot />
        <AppButton type="submit" :loading="pending">保存外观设置</AppButton>
      </form>
      <AppButton variant="text" :disabled="pending" @click="emit('change', { uiEngine: 'html' })">切换到极简 HTML</AppButton>
    </div>
  </MCard>
</template>

<style scoped>
.theme-scope { font-size: .84rem; }
.appearance-panel { min-width: 0; container: appearance / inline-size; padding: clamp(16px, 2.3vw, 30px); grid-template-columns: minmax(0, 1fr); }
.appearance-actions { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: .6rem; }
.appearance-layout { display: grid; gap: 1.15rem; grid-template-columns: minmax(0, 1fr); align-items: start; }
@container appearance (min-width: 760px) {
  .appearance-layout { grid-template-columns: minmax(0, 1fr) minmax(0, 1.12fr); gap: 1.5rem 2.25rem; grid-template-rows: auto 1fr; }
  .appearance-layout > .palette-editor { grid-area: 1 / 2 / 3 / 3; }
  .appearance-layout:has(.palette-editor) > .stack:nth-child(2) { grid-area: 2 / 1; }
  .appearance-layout > .stack { gap: 1.4rem; }
  .appearance-actions { padding-top: .8rem; border-top: 1px solid var(--app-border); }
}
.engine-options { display: grid; grid-template-columns: minmax(0, 1fr); gap: .5rem; padding-top: .4rem; }
.engine-option {
  display: flex; align-items: center; gap: .8rem; width: 100%; padding: .6rem .8rem; min-height: 60px; text-align: left;
  border: 1px solid var(--app-border); border-radius: var(--app-radius-row); color: var(--app-on-surface);
}
.md3-option[aria-pressed="true"] { border-color: var(--app-primary); background: var(--app-primary-container); color: var(--app-on-primary-container); }
@container appearance (width < 364px) {
  .engine-option { padding: .6rem; gap: .55rem; }
  .engine-preview { display: none; }
}
/* A thumbnail of each engine's shapes: card, control and navigation. */
.engine-preview {
  position: relative; flex: none; width: 46px; height: 40px; border-radius: 11px; overflow: hidden;
  background: #f2f0f7;
}
.engine-preview i { position: absolute; display: block; }
.engine-preview i:nth-child(1) { inset: 6px 6px auto; height: 13px; border-radius: 5px; background: #fff; }
.engine-preview i:nth-child(2) { left: 6px; bottom: 6px; width: 18px; height: 9px; border-radius: 9px; background: #5c4496; }
.engine-preview i:nth-child(3) { right: 6px; bottom: 6px; width: 12px; height: 9px; border-radius: 9px; background: #e9dfff; }
[data-engine="miuix"] .engine-preview { background: #f7f7f7; }
[data-engine="miuix"] .engine-preview i:nth-child(2) { border-radius: 4px; background: #3482ff; }
[data-engine="miuix"] .engine-preview i:nth-child(3) { border-radius: 4px; background: #ebebeb; }
</style>
