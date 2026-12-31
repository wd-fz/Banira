<script setup lang="ts">
import { MCheckbox, MRadio } from '@m3ui-vue/m3ui-vue'
import { computed, useId } from 'vue'
import { optionLabel } from '../../app/format'
import type { ContentFormat } from '../../app/models'
import { useUiEngine } from '../engines'
import RichContent from './RichContent.vue'

type ChoiceValue = string | boolean
const props = defineProps<{
  options: { value: ChoiceValue; label: string; format?: ContentFormat }[]
  selected: ChoiceValue[]
  multiple?: boolean
  lettered?: boolean
  disabled?: boolean
  labelId: string
}>()
const emit = defineEmits<{ select: [value: ChoiceValue, checked: boolean] }>()
const engine = useUiEngine()
const name = useId()
const choices = computed(() => props.options.map((option, index) => ({
  ...option, checked: props.selected.includes(option.value), id: `${name}-${index}`,
  letter: props.lettered ? optionLabel(index) : undefined,
})))
</script>

<template>
  <div v-if="engine.applied === 'md3e'" class="choice-list md-choices" :role="multiple ? 'group' : 'radiogroup'" :aria-labelledby="labelId">
    <div v-for="item in choices" :key="item.id" class="choice" :data-checked="item.checked">
      <span :id="item.id" class="md-answer">
        <span v-if="item.letter" class="answer-bubble" aria-hidden="true"
          :data-filled="item.checked || undefined" :data-multiple="multiple || undefined">{{ item.letter }}</span>
        <span v-if="item.letter" class="sr-only">{{ item.letter }}.</span>
        <RichContent class="choice-text" :value="item.label" :format="item.format" inline no-links />
      </span>
      <MCheckbox v-if="multiple" class="md-control" :name="name" :aria-labelledby="item.id"
        :disabled="disabled" :model-value="item.checked" @update:model-value="emit('select', item.value, $event)" />
      <MRadio v-else class="md-control" :name="name" :aria-labelledby="item.id" :value="item.value"
        :disabled="disabled" :model-value="selected[0]" @update:model-value="emit('select', item.value, true)" />
    </div>
  </div>
  <div v-else-if="engine.miuix" class="choice-list mx-choices" :role="multiple ? 'group' : 'radiogroup'" :aria-labelledby="labelId">
    <label v-for="item in choices" :key="item.id" class="choice" :data-checked="item.checked">
      <!-- Miuix's indicators are ARIA controls. A single native input owns the row so radio groups,
           Space, arrow keys and a disabled fieldset work without a second tab stop. -->
      <input :type="multiple ? 'checkbox' : 'radio'" :name="name" :value="String(item.value)"
        :checked="item.checked" :disabled="disabled" @change="emit('select', item.value, ($event.target as HTMLInputElement).checked)" />
      <span v-if="item.letter" class="mx-letter">{{ item.letter }}.</span>
      <RichContent class="choice-text" :value="item.label" :format="item.format" inline no-links />
      <component :is="multiple ? engine.miuix.MiuixCheckbox : engine.miuix.MiuixRadioButton" class="mx-indicator"
        :disabled="disabled" :model-value="item.checked" tabindex="-1" aria-hidden="true" />
    </label>
  </div>
</template>

<style scoped>
.choice { cursor: pointer; }
.choice:has(:focus-visible) { outline: 2px solid var(--app-focus-ring); outline-offset: 2px; }
.choice:has(:disabled) { cursor: default; }
.choice:has(:disabled):not([data-checked="true"]) { color: var(--app-muted); }
.md-choices .choice:hover { border-color: var(--app-outline); }
.md-choices .choice[data-checked="true"] { border-color: var(--app-primary); background: var(--app-primary-container); color: var(--app-on-primary-container); }
.md-answer { display: flex; align-items: center; gap: .8rem; min-width: 0; width: 100%; padding-inline-end: 2.25rem; }
.md-choices .md-control { position: absolute; inset: 0; justify-content: end; padding-inline-end: .25rem; border-radius: inherit; }
.md-control :deep(input), .mx-choices input {
  position: absolute; z-index: 1; inset: 0; width: 100%; height: 100%; margin: 0;
  clip-path: none; clip: auto; opacity: 0; cursor: inherit;
}
.banira[data-motion="full"] .answer-bubble {
  transition: background-color var(--effects-fast-micro) var(--effects-fast), border-color var(--effects-fast-micro) var(--effects-fast), color var(--effects-fast-micro) var(--effects-fast);
}
.mx-choices .choice { min-height: 58px; gap: .55rem; }
.mx-choices .choice:hover { background: var(--app-surface-container); }
.mx-letter { color: var(--app-muted); font-size: .95rem; }
.mx-choices .choice[data-checked="true"] { font-weight: 600; }
.mx-indicator { flex: none; pointer-events: none; }
</style>
