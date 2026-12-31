<script setup lang="ts">
import { Monitor, Moon, RotateCcw, Sun } from '@lucide/vue'
import { styledEngines } from '../../../app/interfaceMode'
import type { AppearanceEvents, AppearanceProps } from '../../../views/settings/palette'
import AppButton from '../../components/AppButton.vue'
import AppOption from '../../components/AppOption.vue'
import AppSlider from '../../components/AppSlider.vue'
import AppSwitch from '../../components/AppSwitch.vue'
import { useMiuix, useUiEngine } from '..'
import ThemePalette from './ThemePalette.vue'

defineProps<AppearanceProps>()
const emit = defineEmits<AppearanceEvents>()
const engine = useUiEngine()
const { MiuixCard, MiuixSmallTitle, MiuixArrowPreference } = useMiuix()
const modes = [
  { value: 'system', label: '跟随系统', icon: Monitor },
  { value: 'light', label: '浅色', icon: Sun },
  { value: 'dark', label: '深色', icon: Moon },
] as const
</script>

<template>
  <section id="appearance" class="mx-appearance">
    <div class="section-heading">
      <h2>界面外观</h2>
      <AppButton size="xs" variant="text" :disabled="pending" @click="emit('reset')">
        <RotateCcw :size="15" aria-hidden="true" />恢复默认
      </AppButton>
    </div>
    <MiuixCard class="mx-group" role="group" aria-label="界面引擎">
      <AppOption v-for="option in styledEngines" :key="option.value" class="engine-option" :data-engine="option.value"
        :label="option.label" :description="option.description" :selected="preferred.uiEngine === option.value"
        :busy="engine.loading === option.value" :disabled="pending" @click="emit('change', { uiEngine: option.value })" />
      <MiuixArrowPreference title="切换到极简 HTML" :disabled="pending" @click="emit('change', { uiEngine: 'html' })" />
    </MiuixCard>
    <MiuixSmallTitle>颜色模式</MiuixSmallTitle>
    <MiuixCard class="mx-group" role="group" aria-label="颜色模式">
      <AppOption v-for="mode in modes" :key="mode.value" class="mode-option" :label="mode.label"
        :selected="preferred.colorMode === mode.value" @click="emit('change', { colorMode: mode.value })">
        <template #icon><component :is="mode.icon" :size="21" aria-hidden="true" /></template>
      </AppOption>
      <AppSwitch :model-value="preferred.pureBlack" label="深色时使用纯黑背景" @update:model-value="emit('change', { pureBlack: $event })" />
    </MiuixCard>
    <MiuixSmallTitle>个性化</MiuixSmallTitle>
    <MiuixCard class="mx-group">
      <AppSwitch :model-value="preferred.miuixMonet" label="动态配色" @update:model-value="emit('change', { miuixMonet: $event })" />
      <ThemePalette v-if="preferred.miuixMonet" :palette="palette" :value="preferred" @change="emit('change', $event)" />
      <div class="mx-scale">
        <AppSlider label="界面字号" :min="90" :max="125" :step="5" :display="preferred.fontScale + '%'"
          :model-value="preferred.fontScale" @update:model-value="emit('change', { fontScale: $event })" />
      </div>
      <AppSwitch :model-value="preferred.animations" label="显示界面动画" @update:model-value="emit('change', { animations: $event })" />
    </MiuixCard>
    <p class="mx-scope">{{ signedIn ? '实时预览，保存后在其他设备登录也会生效。' : '更改会自动保存在此浏览器，登录后使用账号设置。' }}</p>
    <form v-if="signedIn" class="stack" @submit.prevent="emit('save')">
      <slot />
      <AppButton type="submit" size="md" :loading="pending">保存外观设置</AppButton>
    </form>
  </section>
</template>

<style scoped>
.mx-appearance { display: grid; gap: .5rem; grid-template-columns: minmax(0, 1fr); --m-radius-md: 20px; }
.mx-appearance :deep(.m-small-title) { padding: .65rem 12px 0; }
.mx-group :deep(.m-card > * + *) { position: relative; }
.mx-group :deep(.m-card > * + *::before) { position: absolute; content: ''; inset: 0 20px auto; height: 1px; background: var(--app-border); }
.mx-group .switch-row { padding: 12px 20px; min-height: 56px; }
.mx-scale { padding: 1rem 20px; }
.mx-scope { padding-inline: 12px; color: var(--app-muted); font-size: .86rem; }
.mx-appearance form { margin: .8rem auto 0; width: min(100%, 26rem); }
</style>
