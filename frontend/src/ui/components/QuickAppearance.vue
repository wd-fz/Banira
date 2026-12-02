<script setup lang="ts">
import { Monitor, Moon, Sun } from '@lucide/vue'
import type { ColorMode, UiEngine } from '../../app/models'
import { useOperation } from '../../app/useOperation'
import { useAppearance } from '../../stores/appearance'
import { engineOptions } from '../engines/registry'
import AppDialog from './AppDialog.vue'
import AppNotice from './AppNotice.vue'

defineProps<{ open: boolean }>()
const emit = defineEmits<{ close: [] }>()
const theme = useAppearance()
const { pending, error, run, clear } = useOperation()
const modes = [
  { value: 'system', label: '跟随系统', icon: Monitor },
  { value: 'light', label: '浅色', icon: Sun },
  { value: 'dark', label: '深色', icon: Moon },
] as const

async function select(change: { colorMode: ColorMode } | { uiEngine: UiEngine }) {
  const appearance = { ...theme.active, ...change }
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
    <p class="quick-label" id="quick-engine">界面风格</p>
    <div class="filter-row" role="group" aria-labelledby="quick-engine">
      <button v-for="option in engineOptions" :key="option.value" type="button" :aria-pressed="theme.active.uiEngine === option.value"
        :disabled="pending" @click="select({ uiEngine: option.value })">{{ option.label }}</button>
    </div>
    <p class="quick-label" id="quick-mode">颜色模式</p>
    <div class="filter-row" role="group" aria-labelledby="quick-mode">
      <button v-for="mode in modes" :key="mode.value" type="button" :aria-pressed="theme.active.colorMode === mode.value"
        :disabled="pending" @click="select({ colorMode: mode.value })">
        <component :is="mode.icon" :size="17" aria-hidden="true" />{{ mode.label }}
      </button>
    </div>
    <AppNotice :error="error" />
  </AppDialog>
</template>

<style scoped>
.filter-row button { display: inline-flex; align-items: center; gap: .4rem; }
.quick-label { margin-bottom: -.5rem; color: var(--app-muted); font-size: .85rem; font-weight: 650; }
</style>
