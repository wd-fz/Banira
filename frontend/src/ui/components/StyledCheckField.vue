<script setup lang="ts">
import { MCheckbox, MRadio } from '@m3ui-vue/m3ui-vue'
import { useUiEngine } from '../engines'

defineProps<{ radioGroup?: string; label?: string; description?: string; value?: string; ariaLabel?: string; indeterminate?: boolean; disabled?: boolean }>()
const checked = defineModel<boolean>({ required: true })
const engine = useUiEngine()
</script>

<template>
  <MRadio v-if="engine.applied === 'md3e' && radioGroup" class="md-check"
    :name="radioGroup" :label="label" :value="value" :model-value="checked ? value : undefined"
    :disabled="disabled" :aria-label="ariaLabel" @update:model-value="checked = true" />
  <MCheckbox v-else-if="engine.applied === 'md3e'" v-model="checked" class="md-check" :label="label" :description="description"
    :aria-label="ariaLabel" :value="value" :indeterminate="indeterminate" :disabled="disabled">
    <template v-if="$slots.default" #default><slot /></template>
  </MCheckbox>
  <label v-else-if="engine.miuix" class="mx-check" :class="{ 'mx-indicator': !$slots.default && !label }">
    <!-- The native control owns the entire row and the mixed state. The library paints the indicator. -->
    <input :type="radioGroup ? 'radio' : 'checkbox'" :name="radioGroup" :aria-label="ariaLabel" :value="value"
      :checked="checked" :indeterminate="indeterminate" :disabled="disabled" @change="checked = ($event.target as HTMLInputElement).checked" />
    <span v-if="label || $slots.default"><slot>{{ label }}</slot></span>
    <component :is="radioGroup ? engine.miuix.MiuixRadioButton : engine.miuix.MiuixCheckbox" class="mx-mark"
      :model-value="checked" :indeterminate="indeterminate"
      :disabled="disabled" tabindex="-1" aria-hidden="true" />
  </label>
</template>

<style scoped>
.md-check { min-width: 0; min-height: 44px; overflow-wrap: anywhere; }
.mx-check {
  display: flex; align-items: center; justify-content: space-between; gap: .75rem;
  min-width: 44px; min-height: 48px; padding: .45rem .55rem; position: relative; overflow-wrap: anywhere;
}
.mx-indicator { justify-content: center; }
.mx-check:has(:focus-visible) { outline: 2px solid var(--app-focus-ring); outline-offset: -2px; }
.mx-check:has(:disabled) { color: var(--app-muted); }
.mx-check .mx-mark { pointer-events: none; flex: none; }
.md-check :deep(input), .mx-check input {
  position: absolute; z-index: 1; inset: 0; width: 100%; height: 100%; margin: 0;
  clip-path: none; clip: auto; opacity: 0; cursor: pointer;
}
.md-check :deep(input:disabled), .mx-check input:disabled { cursor: default; }
</style>
