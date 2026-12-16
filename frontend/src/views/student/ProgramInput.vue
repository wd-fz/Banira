<script setup lang="ts">
import { Check, Play, X } from '@lucide/vue'
import { useTrialOutput } from '../../ui/python/trial'
import { computed, onMounted, ref } from 'vue'
import { assemble, blankLabel, programParts } from '../../app/format'
import type { Answer, Blank, Sample } from '../../app/models'
import AppButton from '../../ui/components/AppButton.vue'
import { engineNames, needsFullPython, python, type PythonEngine } from '../../ui/python'

import { preloadPython, useProgramRunner } from '../../ui/python/programRunner'

const props = defineProps<{
  code: string
  blanks: Blank[]
  samples?: Sample[]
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
const stdin = ref(props.samples?.[0]?.input ?? '')
const { running, result, engine: selected, run: execute } = useProgramRunner()
const expected = computed(() => props.samples?.find(sample => sample.input === stdin.value)?.output)
const { begin, visible } = useTrialOutput(running, [
  () => props.blanks, () => assemble(props.code, filled.value), stdin, () => props.samples,
])
const matches = computed(() => visible.value && result.value?.status === 'ok' && expected.value !== undefined && sameOutput(result.value.stdout, expected.value))
const loadingEngine = computed(() => running.value && python.loading ? engineNames[python.loading] : '')

function sameOutput(actual: string, wanted: string) {
  const lines = (text: string) => {
    const rows = text.replace(/\r\n/g, '\n').split('\n').map(line => line.trimEnd())
    while (rows.length && !rows.at(-1)) rows.pop()
    return rows.join('\n')
  }
  return lines(actual) === lines(wanted)
}

function update(id: string, text: string) {
  emit('change', { ...filled.value, [id]: text })
}

function start(engine?: PythonEngine) {
  begin()
  void run(engine)
}

async function run(engine: PythonEngine = python.preferred) {
  if (running.value) return
  selected.value = engine
  await execute(assemble(props.code, filled.value), stdin.value)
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

    <dl v-if="samples?.length" class="program-samples">
      <div v-for="(sample, index) in samples" :key="index">
        <dt>示例 {{ samples.length > 1 ? index + 1 : '' }}</dt>
        <dd><span>输入</span><pre>{{ sample.input || '（无）' }}</pre></dd>
        <dd><span>输出</span><pre>{{ sample.output }}</pre></dd>
      </div>
    </dl>

    <section class="program-run" aria-label="运行程序">
      <label class="run-input">
        <span>运行时的输入（每行对应一次 input()）</span>
        <textarea v-model="stdin" rows="2" spellcheck="false" />
      </label>
      <div class="run-bar">
        <AppButton variant="tonal" :loading="running" @click="start()"><Play :size="16" aria-hidden="true" /> 运行</AppButton>
        <span class="run-engine">{{ loadingEngine ? `正在加载 ${loadingEngine}…` : engineNames[python.preferred] }}</span>
      </div>
      <div v-if="visible && result" class="run-output" role="status" aria-live="polite" :data-status="result.status">
        <div class="run-head">
          <strong>{{ { ok: '运行完成', error: '运行出错', timeout: '运行超时', unavailable: 'Python 运行环境加载失败' }[result.status] }}</strong>
          <span v-if="result.ms !== undefined" class="muted">{{ result.ms }} ms · {{ engineNames[result.engine] }}</span>
          <span v-if="matches" class="run-match"><Check :size="15" aria-hidden="true" />与示例输出一致</span>
        </div>
        <pre v-if="result.stdout" class="run-stdout">{{ result.stdout }}</pre>
        <pre v-if="result.stderr" class="run-stderr">{{ result.stderr }}</pre>
        <p v-if="result.status === 'ok' && !result.stdout" class="muted">程序没有输出。</p>
        <AppButton v-if="needsFullPython(result) || (result.status === 'unavailable' && result.engine === 'micropython')"
          variant="text" @click="start('pyodide')">改用完整 Python 运行</AppButton>
      </div>
    </section>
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
.program-samples { display: grid; gap: .5rem; margin: 0; }
.program-samples > div { display: grid; grid-template-columns: auto 1fr 1fr; gap: .5rem; align-items: start; }
.program-samples dt { font-size: .84rem; font-weight: 700; color: var(--app-muted); padding-top: .3rem; }
.program-samples dd { margin: 0; min-width: 0; border-radius: 12px; padding: .4rem .65rem; background: var(--app-surface-low); }
.program-samples dd span { display: block; font-size: .76rem; color: var(--app-muted); }
.program-samples pre { overflow-x: auto; font-size: .86rem; line-height: 1.5; }
.program-run { display: grid; gap: .6rem; }
.run-input { display: grid; gap: .3rem; font-size: .86rem; font-weight: 650; color: var(--app-muted); }
.run-input textarea {
  width: 100%; resize: vertical; padding: .55rem .75rem; border-radius: 12px; border: 1px solid var(--app-border);
  background: var(--app-paper); color: var(--app-on-surface); font: .9rem/1.5 ui-monospace, Menlo, Consolas, monospace;
}
.run-bar { display: flex; align-items: center; gap: .75rem; flex-wrap: wrap; }
.run-engine { font-size: .84rem; color: var(--app-muted); }
.run-output { display: grid; gap: .45rem; padding: .75rem .9rem; border-radius: 14px; background: var(--app-surface-low); }
.run-output[data-status="error"], .run-output[data-status="timeout"], .run-output[data-status="unavailable"] { background: var(--app-error-container); color: var(--app-on-error-container); }
.run-head { display: flex; flex-wrap: wrap; align-items: center; gap: .3rem .8rem; font-size: .9rem; }
.run-match { display: inline-flex; align-items: center; gap: .25rem; color: var(--app-on-mint); background: var(--app-mint); padding: .05rem .5rem; border-radius: 999px; font-size: .8rem; font-weight: 650; }
.run-output pre { max-height: 16rem; overflow: auto; font-size: .88rem; line-height: 1.55; white-space: pre-wrap; overflow-wrap: anywhere; }
.run-stderr { color: var(--app-error); }
.run-output[data-status="error"] .run-stderr, .run-output[data-status="timeout"] .run-stderr { color: inherit; }
@media (max-width: 560px) {
  .program-samples > div { grid-template-columns: 1fr 1fr; }
  .program-samples dt { grid-column: 1 / -1; padding: 0; }
}
</style>
