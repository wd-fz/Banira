<script lang="ts">
import { computed, defineAsyncComponent } from 'vue'

// Keep the HTML-only entry free of library styles, even on pages which render many choices.
const StyledCheckField = defineAsyncComponent(() => import('./StyledCheckField.vue'))
</script>

<script setup lang="ts" generic="T extends boolean | string[] | undefined">
const props = defineProps<{
  lite?: boolean
  value?: T extends string[] ? T[number] : string
  radioGroup?: string
  label?: string
  ariaLabel?: string
  disabled?: boolean
  indeterminate?: boolean
}>()
const model = defineModel<T>({ required: true })
const checked = computed({
  get: () => Array.isArray(model.value) ? model.value.includes(props.value!) : !!model.value,
  set(on: boolean) {
    const previous = model.value
    // An array model is an ordered selection, like v-model on native checkbox inputs.
    model.value = (Array.isArray(previous)
      ? on ? [...previous, props.value] : previous.filter(item => item !== props.value)
      : on) as T
  },
})
</script>

<template>
  <label v-if="lite">
    <input :type="radioGroup ? 'radio' : 'checkbox'" :name="radioGroup" :checked="checked" :value="value"
      :disabled="disabled" :indeterminate="indeterminate" :aria-label="ariaLabel"
      @change="checked = ($event.target as HTMLInputElement).checked"> <slot>{{ label }}</slot>
  </label>
  <StyledCheckField v-else v-model="checked" :value="value" :radio-group="radioGroup" :label="label" :disabled="disabled"
    :indeterminate="indeterminate" :aria-label="ariaLabel">
    <template v-if="$slots.default" #default><slot /></template>
  </StyledCheckField>
</template>
