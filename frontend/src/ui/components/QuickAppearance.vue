<script setup lang="ts">
import { Monitor, Moon, Sun } from '@lucide/vue'
import type { ColorMode } from '../../app/models'
import { useOperation } from '../../app/useOperation'
import { useAppearance } from '../../stores/appearance'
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

async function select(colorMode: ColorMode) {
  const appearance = { ...theme.active, colorMode }
  theme.update(appearance, true)
  await run({ type: 'profile:appearance', appearance })
}

function close() {
  clear()
  emit('close')
}
</script>

<template>
  <AppDialog :open="open" title="颜色模式" :busy="pending" @close="close">
    <div class="filter-row" aria-label="颜色模式">
      <button v-for="mode in modes" :key="mode.value" type="button" :aria-pressed="theme.active.colorMode === mode.value"
        :disabled="pending" @click="select(mode.value)">
        <component :is="mode.icon" :size="17" aria-hidden="true" />{{ mode.label }}
      </button>
    </div>
    <AppNotice :error="error" />
  </AppDialog>
</template>

<style scoped>
.filter-row button { display: inline-flex; align-items: center; gap: .4rem; }
</style>
