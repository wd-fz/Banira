<script setup lang="ts">
import { Check } from '@lucide/vue'
import { useId } from 'vue'
import { optionLabel } from '../../app/format'
import type { ContentFormat } from '../../app/models'
import RichContent from './RichContent.vue'

type ChoiceValue = string | boolean
defineProps<{
  options: { value: ChoiceValue; label: string; format?: ContentFormat }[]
  selected: ChoiceValue[]
  multiple?: boolean
  /** Letter the options A, B, C… as a printed paper does. */
  lettered?: boolean
  disabled?: boolean
  labelId: string
}>()
const emit = defineEmits<{ select: [value: ChoiceValue, checked: boolean] }>()
const name = useId()
</script>

<!--
  Each option is one native radio or checkbox stretched over its row, so names, arrow keys, Space and focus work the
  same in every interface style. The bubble beside it is the one on a printed answer card: outlined, then filled in.
-->
<template>
  <div class="choice-list" :role="multiple ? 'group' : 'radiogroup'" :aria-labelledby="labelId">
    <label v-for="(option, index) in options" :key="String(option.value)" class="choice" :data-checked="selected.includes(option.value)">
      <input :type="multiple ? 'checkbox' : 'radio'" :name="name" :value="String(option.value)" :disabled="disabled"
        :checked="selected.includes(option.value)" :aria-labelledby="lettered ? `${name}-${index}-letter ${name}-${index}` : `${name}-${index}`"
        @change="emit('select', option.value, ($event.target as HTMLInputElement).checked)" />
      <span class="answer-bubble" aria-hidden="true" :data-multiple="multiple || undefined"
        :data-filled="selected.includes(option.value) || undefined">{{ lettered ? optionLabel(index) : '' }}</span>
      <span v-if="lettered" :id="`${name}-${index}-letter`" class="sr-only">{{ optionLabel(index) }}.</span>
      <RichContent v-if="option.format === 'markdown'" :id="`${name}-${index}`" class="choice-text" :value="option.label" format="markdown" inline />
      <span v-else :id="`${name}-${index}`" class="choice-text">{{ option.label }}</span>
      <Check class="choice-check" :size="20" :stroke-width="2.6" aria-hidden="true" />
    </label>
  </div>
</template>

<style scoped>
.choice { cursor: pointer; }
.choice:hover { border-color: var(--app-outline); }
.choice[data-checked="true"] { border-color: var(--app-primary); background: var(--app-primary-container); color: var(--app-on-primary-container); }
.choice:has(:focus-visible) { outline: 2px solid var(--app-focus-ring); outline-offset: 2px; }
.choice:has(:disabled) { cursor: default; }
.choice:has(:disabled):not([data-checked="true"]) { border-color: var(--choice-border, var(--app-border)); color: var(--app-muted); }
.choice > input { position: absolute; z-index: 1; inset: 0; width: 100%; height: 100%; margin: 0; opacity: 0; cursor: inherit; }
/* Without a letter the bubble is a plain ring, and its dot is the mark. */
.answer-bubble:empty { min-width: 22px; width: 22px; height: 22px; padding: 0; }
.answer-bubble:empty::after { content: ''; width: 8px; height: 8px; border-radius: 50%; background: currentColor; transform: scale(0); }
.answer-bubble[data-filled]:empty::after { transform: none; }
.choice-check { flex: none; color: var(--app-primary); opacity: 0; transform: scale(.5); }
.choice[data-checked="true"] .choice-check { opacity: 1; transform: none; }
.banira[data-motion="full"] .answer-bubble {
  transition: background-color var(--effects-fast-micro) var(--effects-fast), border-color var(--effects-fast-micro) var(--effects-fast), color var(--effects-fast-micro) var(--effects-fast);
}
.banira[data-motion="full"] :is(.choice-check, .answer-bubble::after) {
  transition: transform var(--spatial-fast-micro) var(--spatial-fast), opacity var(--effects-fast-micro) var(--effects-fast);
}
</style>
