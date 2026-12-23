<script setup lang="ts">
import { Check, X } from '@lucide/vue'
import ProgramTrial from './ProgramTrial.vue'
import { computed, onMounted, ref } from 'vue'
import { assemble, blankLabel, programParts } from '../../app/format'
import type { Answer, Blank, Sample } from '../../app/models'
import AppButton from '../../ui/components/AppButton.vue'
import { python } from '../../ui/python'

import { preloadPython } from '../../ui/python/programRunner'

const props = defineProps<{
  code: string
  blanks: Blank[]
  samples?: Sample[]
  ignoreInputPrompts?: boolean
  value?: Answer
  disabled?: boolean
  /** Read-only views can mark each blank right or wrong. */
  checks?: Record<string, boolean>
  labelId?: string
  /** Only the code, as a reference answer: no blank legend, samples or run box. */
  codeOnly?: boolean
}>()
const emit = defineEmits<{ change: [value: Answer] }>()

const filled = computed<Record<string, string>>(() => props.value && typeof props.value === 'object' && !Array.isArray(props.value) ? props.value : {})
const codeArea = ref<HTMLElement>()
function focusBlank(id?: string) {
  const fields = Array.from(codeArea.value?.querySelectorAll<HTMLInputElement>('input.code-blank') ?? [])
  const target = fields.find(field => id ? field.dataset.blank === id : !field.value.trim()) ?? fields[0]
  target?.focus()
  target?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
}
const parts = computed(() => programParts(props.code))
const labels = computed(() => Object.fromEntries(props.blanks.map((blank, index) => [blank.id, blankLabel(blank.label, index)])))
const circled = '①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳'
const numbers = computed(() => Object.fromEntries(props.blanks.map((blank, index) => [blank.id, circled[index] ?? String(index + 1)])))
/** A blank's width in monospace columns: wide (CJK) characters take two. */
function width(text = '') {
  const columns = [...text].reduce((sum, char) => sum + (/[\u1100-\u115f\u2e80-\ua4cf\uac00-\ud7a3\uf900-\ufaff\ufe30-\ufe4f\uff00-\uff60\uffe0-\uffe6]/.test(char) ? 2 : 1), 0)
  return Math.max(text ? 4 : 10, columns + 1) + 'ch'
}
function update(id: string, text: string) {
  emit('change', { ...filled.value, [id]: text })
}

// MicroPython is half a megabyte: fetch it while the student reads the question,
// once the page is idle, so the first run starts at once. Pyodide waits to be chosen.
onMounted(() => {
  if (props.codeOnly || python.preferred !== 'micropython') return
  const idle = window.requestIdleCallback ?? ((job: () => void) => window.setTimeout(job, 600))
  idle(() => preloadPython('micropython'))
})
</script>

<template>
  <div class="program">
    <div v-if="!disabled" class="blank-guide">
      <span>点击代码中带编号的输入框填空，按 Tab 跳到下一空。</span>
      <AppButton variant="tonal" @click="focusBlank()">定位未填的空</AppButton>
    </div>
    <div ref="codeArea" class="program-code" :aria-labelledby="labelId" role="group">
      <pre><code><template v-for="(part, index) in parts" :key="index"><template v-if="'text' in part">{{ part.text }}</template><input
        v-else-if="!disabled" class="code-blank" :value="filled[part.blank] ?? ''" :aria-label="labels[part.blank]"
        :data-blank="part.blank" :placeholder="numbers[part.blank] + ' 填这里'" :style="{ width: width(filled[part.blank]) }"
        spellcheck="false" autocomplete="off" autocapitalize="off" maxlength="2000"
        @input="update(part.blank, ($event.target as HTMLInputElement).value)" /><span
        v-else class="code-blank code-fill" :data-check="checks ? String(Boolean(checks[part.blank])) : undefined"
        :aria-label="labels[part.blank] + '：' + (filled[part.blank] || '未填写')">{{ filled[part.blank] || numbers[part.blank] }}<Check
          v-if="checks?.[part.blank]" class="fill-mark" :size="12" aria-hidden="true" /><X
          v-else-if="checks" class="fill-mark" :size="12" aria-hidden="true" /></span></template></code></pre>
    </div>
    <template v-if="!codeOnly">
    <ol class="program-blanks" aria-label="需要补全的空">
      <li v-for="blank in blanks" :key="blank.id"><button v-if="!disabled" type="button" @click="focusBlank(blank.id)">
        <span class="blank-number">{{ numbers[blank.id] }}</span> {{ labels[blank.id] }} · {{ filled[blank.id]?.trim() ? '已填' : '去填写' }}
      </button><template v-else>{{ numbers[blank.id] }} {{ labels[blank.id] }}</template></li>
    </ol>

    <ProgramTrial :code="assemble(code, filled)" :samples="samples" :ignore-input-prompts="ignoreInputPrompts" :readonly="disabled" />
    </template>
  </div>
</template>

<style scoped>
.program { display: grid; gap: .9rem; min-width: 0; }
.program-code {
  min-width: 0; overflow-x: auto; border-radius: 16px; padding: .9rem 1rem;
  background: color-mix(in srgb, var(--app-on-surface) 6%, var(--app-paper));
  box-shadow: inset 0 0 0 1px var(--app-border);
}
.program pre {
  margin: 0; font: .92rem/1.95 ui-monospace, "SF Mono", "JetBrains Mono", Menlo, Consolas, "Noto Sans Mono CJK SC", monospace;
  white-space: pre; tab-size: 4;
  /* Students must see exactly what they type: no ">=" drawn as "≥". */
  font-variant-ligatures: none; font-feature-settings: "liga" 0, "calt" 0;
}
.program-code code { font: inherit; }
/* A blank sits in the code line as a token of the same font, size and line height. */
.code-blank {
  box-sizing: content-box; display: inline-block; height: 1.45em; margin: 0 .15ch; padding: 0 .45ch;
  border: 0; border-radius: 6px; outline: 0; vertical-align: baseline;
  font: inherit; font-variant-ligatures: none; line-height: 1.45em; color: var(--app-on-surface); text-align: center;
  background: color-mix(in srgb, var(--app-primary) 12%, transparent);
  box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--app-primary) 38%, transparent);
  transition: box-shadow .15s, background-color .15s;
}
.blank-guide { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: .5rem; }
.program-blanks button { color: var(--app-primary); text-decoration: underline; text-underline-offset: .25em; padding: .35rem 0; }
input.code-blank { border: 1px solid var(--app-primary); background-color: var(--app-paper); }
input.code-blank:focus-visible { outline: 2px solid var(--app-primary); outline-offset: 2px; }
.code-blank::placeholder { color: var(--app-primary); opacity: 1; }
.code-blank:hover { background: color-mix(in srgb, var(--app-primary) 16%, transparent); }
.code-blank:focus { background: var(--app-paper); box-shadow: inset 0 0 0 2px var(--app-primary); }
.code-fill { display: inline-flex; align-items: center; gap: 2px; min-width: 2ch; justify-content: center; }
.code-fill[data-check="true"] { background: var(--app-mint); color: var(--app-on-mint); box-shadow: none; }
.code-fill[data-check="false"] { background: var(--app-error-container); color: var(--app-on-error-container); box-shadow: none; }
.fill-mark { flex: none; }
.program-blanks { display: flex; flex-wrap: wrap; gap: .35rem 1rem; margin: -.3rem 0 0; padding: 0; list-style: none; font-size: .86rem; color: var(--app-muted); }
.program-blanks li { display: inline-flex; align-items: center; gap: .3rem; }
.blank-number { color: var(--app-primary); font-weight: 700; }
</style>
