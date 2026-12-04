<script setup lang="ts">
import { MCheckbox, MRadio } from '@m3ui-vue/m3ui-vue'
import { computed, useId } from 'vue'
import type { ContentFormat } from '../../app/models'
import { useUiEngine } from '../engines'
import RichContent from './RichContent.vue'

type ChoiceValue = string | boolean
const props = defineProps<{
  options: { value: ChoiceValue; label: string; format?: ContentFormat }[]
  selected: ChoiceValue[]
  multiple?: boolean
  disabled?: boolean
  labelId: string
}>()
const emit = defineEmits<{ select: [value: ChoiceValue, checked: boolean] }>()
const engine = useUiEngine()
const name = useId()
const currentRadio = computed(() => Math.max(0, props.options.findIndex(option => props.selected.includes(option.value))))
const radioSteps: Record<string, number> = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }

// MRadio renders a native input but its API lacks a shared name for arrow-key navigation.
function bindRadio(row: HTMLElement, { value: label }: { value?: string }) {
  const input = row.querySelector('input')
  if (!input) return
  input.name = name
  if (label) input.setAttribute('aria-labelledby', label)
}
const vRadioName = { mounted: bindRadio, updated: bindRadio }

function moveRadio(event: KeyboardEvent) {
  if (engine.applied !== 'miuix' || props.multiple || props.disabled) return
  if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return
  const step = radioSteps[event.key]
  if (!step) return
  const radios = Array.from((event.currentTarget as HTMLElement).querySelectorAll<HTMLElement>('[role="radio"]'))
  const index = radios.indexOf(event.target as HTMLElement)
  if (index < 0) return
  event.preventDefault()
  const next = (index + step + radios.length) % radios.length
  const option = props.options[next]
  if (!option) return
  emit('select', option.value, true)
  radios[next]?.focus()
}

function selectRow(event: MouseEvent, value: ChoiceValue) {
  if (props.disabled) return
  const row = event.currentTarget as HTMLElement
  row.querySelector<HTMLElement>('input, [role]')?.focus({ preventScroll: true })
  emit('select', value, !props.multiple || !props.selected.includes(value))
}
</script>

<template>
  <div class="choice-list" :role="multiple ? undefined : 'radiogroup'" :aria-labelledby="multiple ? undefined : labelId"
    @keydown="moveRadio">
    <template v-for="(option, index) in options" :key="String(option.value)">
      <MCheckbox v-if="engine.applied === 'md3e' && multiple" class="choice"
        :data-checked="selected.includes(option.value)" :model-value="selected.includes(option.value)"
        :label="option.label" :disabled="disabled" @update:model-value="emit('select', option.value, $event)">
        <template v-if="option.format === 'markdown'" #default><RichContent :value="option.label" format="markdown" inline /></template>
      </MCheckbox>
      <div v-else-if="engine.applied === 'md3e' && option.format === 'markdown'" class="choice"
        :data-checked="selected.includes(option.value)" @click="selectRow($event, option.value)">
        <MRadio v-radio-name="`${name}-${index}`" class="choice-control" :model-value="selected.includes(option.value)" :value="true"
          :disabled="disabled" @click.stop @update:model-value="emit('select', option.value, true)" />
        <RichContent :id="`${name}-${index}`" :value="option.label" format="markdown" inline />
      </div>
      <MRadio v-else-if="engine.applied === 'md3e'" v-radio-name class="choice"
        :data-checked="selected.includes(option.value)" :model-value="selected.includes(option.value)" :value="true"
        :label="option.label" :disabled="disabled" @update:model-value="emit('select', option.value, true)" />
      <component :is="multiple ? engine.konsta.KonstaCheckbox : engine.konsta.KonstaRadio"
        v-else-if="engine.applied === 'konsta' && engine.konsta" class="choice"
        :data-checked="selected.includes(option.value)" :checked="selected.includes(option.value)"
        :name="multiple ? undefined : name" :value="String(option.value)" :disabled="disabled"
        @change="emit('select', option.value, ($event.target as HTMLInputElement).checked)">
        <RichContent v-if="option.format === 'markdown'" :value="option.label" format="markdown" inline />
        <span v-else>{{ option.label }}</span>
      </component>
      <div v-else-if="engine.miuix" class="choice" :data-checked="selected.includes(option.value)" @click="selectRow($event, option.value)">
        <span class="choice-control" @click.stop>
          <component :is="multiple ? engine.miuix.MiuixCheckbox : engine.miuix.MiuixRadioButton"
            :model-value="selected.includes(option.value)" :disabled="disabled"
            :aria-labelledby="`${name}-${index}`" :tabindex="disabled || (!multiple && index !== currentRadio) ? -1 : 0"
            @update:model-value="emit('select', option.value, $event)" />
        </span>
        <RichContent v-if="option.format === 'markdown'" :id="`${name}-${index}`" :value="option.label" format="markdown" inline />
        <span v-else :id="`${name}-${index}`">{{ option.label }}</span>
      </div>
    </template>
  </div>
</template>

<style scoped>
.choice-list { display: grid; gap: .7rem; }
.choice-list :deep(.choice) {
  position: relative; display: flex; align-items: center; gap: .78rem; min-height: 55px; padding: .69rem .88rem;
  border: 1px solid var(--app-border); border-radius: 15px; background: var(--app-surface-low);
  cursor: pointer; overflow-wrap: anywhere;
}
.choice-list :deep(.choice[data-checked="true"]) {
  border-color: var(--app-primary); background: var(--app-primary-container); color: var(--app-on-primary-container);
}
.choice-list :deep(.choice:has(:focus-visible)) { outline: 2px solid var(--app-focus-ring); outline-offset: 2px; }
.choice-list :deep(.choice:has(:disabled, [aria-disabled="true"])) { cursor: default; }
.choice-control, .choice-list :deep(.choice > i) { display: inline-flex; flex-shrink: 0; }
/* Give the visually hidden library inputs a native focus target and click area. */
.choice-list :deep(.choice input) {
  display: block; position: absolute; inset: 0; width: 100%; height: 100%; margin: 0;
  clip-path: none; clip: auto; opacity: 0; cursor: inherit; z-index: 1;
}
</style>
