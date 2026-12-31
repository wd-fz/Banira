<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { useUiController } from '../../app/controller'
import { styledEngines, switchInterface } from '../../app/interfaceMode'
import type { ColorMode, UiEngine } from '../../app/models'
import { useOperation } from '../../app/useOperation'
import { useAppearance } from '../../stores/appearance'
import { useUiEngine } from '../engines'
import AppButton from './AppButton.vue'
import AppDialog from './AppDialog.vue'
import AppNotice from './AppNotice.vue'
import AppSegmented from './AppSegmented.vue'

defineProps<{ open: boolean }>()
const emit = defineEmits<{ close: [] }>()
const theme = useAppearance()
const engine = useUiEngine()
const controller = useUiController()
const route = useRoute()
const { pending, error, run, clear } = useOperation()
const modes = [
  { value: 'system', label: '跟随系统' },
  { value: 'light', label: '浅色' },
  { value: 'dark', label: '深色' },
] as const
const interfaces = styledEngines.map(option => ({ value: option.value, label: option.short }))
const styledEngine = computed(() => theme.active.uiEngine === 'html' ? 'md3e' : theme.active.uiEngine)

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
  <!-- The choice already shows and saving goes on by itself, so closing never has to wait for the server. -->
  <AppDialog :open="open" title="外观" :presentation="engine.applied === 'miuix' ? 'sheet' : 'confirm'" @close="close">
    <fieldset :disabled="pending">
      <legend class="quick-label">界面引擎</legend>
      <AppSegmented :model-value="styledEngine" :options="interfaces" label="界面引擎"
        @update:model-value="select({ uiEngine: $event })" />
    </fieldset>
    <fieldset :disabled="pending">
      <legend class="quick-label">颜色模式</legend>
      <AppSegmented :model-value="theme.active.colorMode" :options="modes" label="颜色模式"
        @update:model-value="select({ colorMode: $event })" />
    </fieldset>
    <AppNotice :error="error" />
    <div :class="engine.applied === 'miuix' ? 'mx-settings' : 'button-row'">
      <AppButton v-if="route.name !== 'settings'" variant="tonal" :disabled="pending" :to="{ name: 'settings' }" @click="close">完整外观设置</AppButton>
      <AppButton variant="text" :disabled="pending" @click="select({ uiEngine: 'html' })">切换到极简 HTML</AppButton>
    </div>
  </AppDialog>
</template>

<style scoped>
fieldset { min-width: 0; }
.mx-settings { display: grid; gap: .55rem; }
.mx-settings .app-button { width: 100%; }
.quick-label { margin-bottom: .4rem; color: var(--app-muted); font-size: .84rem; font-weight: 600; }
</style>
