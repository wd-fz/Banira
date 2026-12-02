<script setup lang="ts">
import { Toggle } from 'konsta/vue'
import { computed, inject, onMounted, provide, ref } from 'vue'
import { colorModeKey } from '../registry'

defineProps<{ label: string; disabled?: boolean }>()
const model = defineModel<boolean>({ required: true })
const root = ref<HTMLElement>()
const mode = inject(colorModeKey, computed(() => 'light' as const))
// Konsta reads its theme from this context; Banira owns the colour mode, so it's handed down here.
provide('KonstaContext', computed(() => ({ theme: 'ios', dark: mode.value === 'dark', iosHoverHighlight: true, iosTouchHighlight: true })))

// Konsta's input is a plain checkbox; it behaves as a switch, so it's announced as one, as MD3E's is.
onMounted(() => root.value?.querySelector('input')?.setAttribute('role', 'switch'))

function change(event: Event) {
  if (event.target instanceof HTMLInputElement) model.value = event.target.checked
}
</script>

<template>
  <label ref="root" class="app-switch ios-switch" :data-disabled="disabled || undefined">
    <span class="ios-switch-label">{{ label }}</span>
    <Toggle component="span" class="ios-switch-toggle" :colors="{ checkedBgIos: 'bg-ios-on' }" :checked="model" :disabled="disabled" @change="change" />
  </label>
</template>
