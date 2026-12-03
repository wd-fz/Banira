<script setup lang="ts">
import { vSegmented } from '../segmented'
import { Monitor, Moon, Sun } from '@lucide/vue'
import { useRoute } from 'vue-router'
import { useUiController } from '../../app/controller'
import { switchInterface } from '../../app/interfaceMode'
import type { ColorMode, UiEngine } from '../../app/models'
import { useOperation } from '../../app/useOperation'
import { useAppearance } from '../../stores/appearance'
import { engines, useUiEngine } from '../engines'
import AppDialog from './AppDialog.vue'
import AppNotice from './AppNotice.vue'

defineProps<{ open: boolean }>()
const emit = defineEmits<{ close: [] }>()
const theme = useAppearance()
const engine = useUiEngine()
const controller = useUiController()
const route = useRoute()
const { pending, error, run, clear } = useOperation()
const modes = [
  { value: 'system', label: '跟随系统', icon: Monitor },
  { value: 'light', label: '浅色', icon: Sun },
  { value: 'dark', label: '深色', icon: Moon },
] as const

async function select(change: { colorMode?: ColorMode; uiEngine?: UiEngine }) {
  const appearance = { ...theme.active, ...change }
  if (change.uiEngine === 'html') {
    if (await run({ type: 'profile:appearance', appearance })) switchInterface(controller, route.fullPath, 'html')
    return
  }
  theme.update(appearance, true)
  await run({ type: 'profile:appearance', appearance })
}

function close() {
  clear()
  emit('close')
}
</script>

<template>
  <AppDialog :open="open" title="外观" :busy="pending" @close="close">
    <p class="quick-label">界面引擎</p>
    <div v-segmented class="filter-row" aria-label="界面引擎">
      <button v-for="option in engines" :key="option.value" type="button" :aria-pressed="theme.active.uiEngine === option.value"
        :aria-busy="engine.loading === option.value || undefined" :disabled="pending" @click="select({ uiEngine: option.value })">
        {{ option.short }}
      </button>
    </div>
    <p class="quick-label">颜色模式</p>
    <div v-segmented class="filter-row" aria-label="颜色模式">
      <button v-for="mode in modes" :key="mode.value" type="button" :aria-pressed="theme.active.colorMode === mode.value"
        :disabled="pending" @click="select({ colorMode: mode.value })">
        <component :is="mode.icon" :size="17" aria-hidden="true" />{{ mode.label }}
      </button>
    </div>
    <AppNotice :error="error" />
  </AppDialog>
</template>

<style scoped>
.quick-label { margin-bottom: -.5rem; color: var(--app-muted); font-size: .84rem; font-weight: 600; }
.filter-row button { display: inline-flex; align-items: center; gap: .4rem; }
</style>
