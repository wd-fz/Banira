<script setup lang="ts">
import { useRoute } from 'vue-router'
import { useUiController } from '../../app/controller'
import { switchInterface } from '../../app/interfaceMode'
import type { ColorMode, UiEngine } from '../../app/models'
import { useOperation } from '../../app/useOperation'
import { useAppearance } from '../../stores/appearance'
import { engines } from '../engines'
import AppDialog from './AppDialog.vue'
import AppNotice from './AppNotice.vue'
import AppSegmented from './AppSegmented.vue'

defineProps<{ open: boolean }>()
const emit = defineEmits<{ close: [] }>()
const theme = useAppearance()
const controller = useUiController()
const route = useRoute()
const { pending, error, run, clear } = useOperation()
const modes = [
  { value: 'system', label: '跟随系统' },
  { value: 'light', label: '浅色' },
  { value: 'dark', label: '深色' },
] as const
const interfaces = engines.map(option => ({ value: option.value, label: option.short }))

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
    <fieldset :disabled="pending">
      <legend class="quick-label">界面引擎</legend>
      <AppSegmented :model-value="theme.active.uiEngine" :options="interfaces" label="界面引擎"
        @update:model-value="select({ uiEngine: $event })" />
    </fieldset>
    <fieldset :disabled="pending">
      <legend class="quick-label">颜色模式</legend>
      <AppSegmented :model-value="theme.active.colorMode" :options="modes" label="颜色模式"
        @update:model-value="select({ colorMode: $event })" />
    </fieldset>
    <AppNotice :error="error" />
  </AppDialog>
</template>

<style scoped>
fieldset { min-width: 0; }
.quick-label { margin-bottom: .4rem; color: var(--app-muted); font-size: .84rem; font-weight: 600; }
</style>
